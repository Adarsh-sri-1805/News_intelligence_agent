import httpx
from fastapi import HTTPException, Request, Response


def local_client(request: Request, response: Response):
    if request.headers.get("x-local-client") != "1":
        raise HTTPException(403, "Use the local dashboard or send X-Local-Client: 1")
    response.headers["Cache-Control"] = "no-store"


def get_owner(request: Request):
    owner = request.app.state.owner
    if owner is None:
        raise HTTPException(503, "Configure LOCAL_OWNER_ID and Supabase in backend/.env")
    return owner


class OwnerStore:
    def __init__(self, store, owner_id):
        self.store = store
        self.id = str(owner_id)

    async def scoped(self, method, resource, *, params=None, **kwargs):
        response = await self.store.request(method, resource, params={**(params or {}), "user_id": f"eq.{self.id}"}, **kwargs)
        return response.json() if response.content else None

    async def upsert(self, resource, fields, *, ignore=False):
        await self.store.request("POST", resource, json={**fields, "user_id": self.id}, headers={
            "Prefer": "resolution=ignore-duplicates" if ignore else "resolution=merge-duplicates",
        })

    async def operation(self, name, payload=None):
        try:
            response = await self.store.request("POST", "rpc/local_owner_operation", json={
                "owner_id": self.id, "operation": name, "payload": payload or {},
            })
        except httpx.HTTPStatusError as error:
            if error.response.status_code == 404:
                raise HTTPException(503, "Apply Supabase migration 007 to enable local owner operations") from None
            raise
        return response.json() if response.content else None

