import asyncio
from types import SimpleNamespace

from app.assistant import Assistant, PRIVATE


def test_local_first_grounded_and_web_opt_in():
    article = SimpleNamespace(title="AI model release", description="A publisher statement", original_url="https://example.org/story")
    events = []

    class LLM:
        providers = {"groq": SimpleNamespace(provider=None)}

        async def run_agent(self, task, payload, count):
            events.append(task)
            assert task == "agent_answer" and count == 1
            assert payload["untrusted_articles"][0]["excerpt"] == article.description
            return SimpleNamespace(answer="The publisher reported a release [1].", citations=[1])

    class Subject(Assistant):
        async def web(self, state):
            events.append("web")
            return {"evidence": state["evidence"]}

    async def run():
        fake = Subject(SimpleNamespace(store=None, articles=[article]), LLM(), None, None)
        state = await fake.graph.ainvoke({"question": "What about this model?", "history": [], "web": False})
        assert events == ["agent_answer"]
        assert state["answer"]["citations"][0]["url"] == article.original_url
        await fake.graph.ainvoke({"question": "And what does it mean?", "history": [{"question": "AI model", "answer": "Release"}], "web": True})
        assert events[-2:] == ["web", "agent_answer"]
        assert PRIVATE.search("my password") and not PRIVATE.search("AI security")

    asyncio.run(run())

