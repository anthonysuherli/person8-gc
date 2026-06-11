"""Interactive demo REPL powered by the Google Antigravity SDK.

Usage:
    python -m person8

Launches the person8 research agent via google-antigravity. Type a query and
press Enter; the agent runs its full mission loop (orient → search → extract →
synthesize) and prints the response. Ctrl-C or Ctrl-D to quit.

The ADK root_agent in agent.py is the Cloud Run / adk web entrypoint — it is
unaffected by running this module.
"""
from __future__ import annotations

import asyncio
import sys

from google.antigravity import Agent

from person8.antigravity_agent import ag_config


async def _chat_loop(agent: Agent) -> None:
    print("person8 (Antigravity SDK) — Ctrl-C or Ctrl-D to quit")
    print("-" * 48)
    while True:
        try:
            prompt = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nbye.")
            break
        if not prompt:
            continue
        response = await agent.chat(prompt)
        text = await response.text()
        print(f"\n{text}")


async def main() -> None:
    async with Agent(ag_config) as agent:
        await _chat_loop(agent)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
