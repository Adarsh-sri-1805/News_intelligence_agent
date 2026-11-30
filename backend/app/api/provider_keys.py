import json
import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import SecretStr

from app.core.owner import local_client
from app.llm.providers import GeminiProvider, GroqProvider

router = APIRouter(prefix="/admin/provider-keys", tags=["local admin"], dependencies=[Depends(local_client)])
NAMES = ("gemini", "groq", "tavily", "nvd")


def load_keys(path: Path):
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    return {name: data[name] for name in NAMES if name in data and isinstance(data[name], str) and data[name]}


def write_keys(path: Path, changes):
    keys = load_keys(path) | changes
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".provider-keys-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(keys, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def status(settings):
    return {name: bool(getattr(settings, f"{name}_api_key")) for name in NAMES}


@router.get("")
async def key_status(request: Request):
    return status(request.app.state.settings)


@router.put("")
async def save_provider_keys(request: Request):
    try:
        changes = await request.json()
    except ValueError:
        raise HTTPException(422, "Enter provider keys as text") from None
    if (not isinstance(changes, dict) or not changes or not changes.keys() <= set(NAMES)
            or any(not isinstance(value, str) or not 4 <= len(value) <= 2048
                   or any(char.isspace() or not char.isprintable() for char in value) for value in changes.values())):
        raise HTTPException(422, "Enter a valid key or leave the field blank")
    state = request.app.state
    async with state.provider_key_lock:
        try:
            # Keep the atomic write and runtime update together, even if the browser disconnects.
            write_keys(state.settings.provider_keys_path, changes)
        except (OSError, ValueError, TypeError):
            raise HTTPException(503, "Could not save keys to backend storage") from None
        for name, value in changes.items():
            setattr(state.settings, f"{name}_api_key", SecretStr(value))
            if name in ("gemini", "groq"):
                runtime = state.llm.providers[name]
                adapter = GeminiProvider if name == "gemini" else GroqProvider
                runtime.provider = adapter(value, runtime.model, state.settings.llm_timeout_seconds)
                runtime.cooldown_until = 0
    return status(state.settings)

