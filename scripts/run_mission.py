"""Drive root_agent through one mission and print the tool-call trace + answer.

Programmatic stand-in for `adk web` (no browser). Run:
    python scripts/run_mission.py "your question here"
"""
from __future__ import annotations

import asyncio
import sys

from google.adk.runners import InMemoryRunner
from google.genai import types

from person8.agent import root_agent

APP = "person8"
USER = "demo"


async def run(prompt: str, session_id: str, runner: InMemoryRunner) -> None:
    msg = types.Content(role="user", parts=[types.Part(text=prompt)])
    async for event in runner.run_async(user_id=USER, session_id=session_id, new_message=msg):
        for part in (event.content.parts if event.content else []):
            if getattr(part, "function_call", None):
                fc = part.function_call
                args = {k: (str(v)[:60]) for k, v in (fc.args or {}).items()}
                print(f"  ↳ TOOL CALL: {fc.name}({args})")
            elif getattr(part, "function_response", None):
                fr = part.function_response
                resp = fr.response if isinstance(fr.response, dict) else {"r": fr.response}
                status = resp.get("status") or resp.get("coverage") or "ok"
                extra = resp.get("coverage") or resp.get("finding_id") or ""
                print(f"  ↳ TOOL RESULT [{fr.name}]: {status} {extra}".rstrip())
            elif getattr(part, "text", None) and event.is_final_response():
                print("\n=== FINAL ANSWER ===\n" + part.text)


async def main() -> None:
    prompt = sys.argv[1] if len(sys.argv) > 1 else (
        "Summarize where the project stands and tell me what to do next."
    )
    runner = InMemoryRunner(agent=root_agent, app_name=APP)
    session = await runner.session_service.create_session(app_name=APP, user_id=USER)
    print(f">>> MISSION: {prompt}\n")
    await run(prompt, session.id, runner)


if __name__ == "__main__":
    asyncio.run(main())
