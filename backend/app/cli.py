"""Try SupportPilot from the terminal. The server must be running (docker compose up).

python -m app.cli chat                          # a conversation; Ctrl-D or "exit" to leave
python -m app.cli ask "How long do refunds take?"
python -m app.cli search "refund time"          # search only: free, no AI call
"""

import argparse
import json
import sys

from app.agent.agent import Agent, TurnResult
from app.db import SessionLocal
from app.llm.base import LLMError
from app.llm.factory import get_llm_client
from app.models import Trace
from app.services.retrieval import search


def _short(value: object, limit: int = 110) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def describe(step: Trace) -> str:
    out = step.output_json
    if step.type == "guardrail":
        verdict = "pass" if out["passed"] else "BLOCKED"
        return f"check   {step.name}: {verdict} ({out['code']}) {_short(out['message'])}".rstrip()
    if step.type == "retrieval" and "articles" in out:
        found = "; ".join(f"{a['title']} ({a['score']:.2f})" for a in out["articles"])
        return f"search  {_short(step.input_json.get('query', ''))!r} -> {found}"
    if step.type == "llm":
        what = [c["tool"] for c in out["tool_calls"]] if "tool_calls" in out else "reply"
        return f"model   {what}, {step.tokens} tokens, ${step.cost_usd:.5f}, {step.latency_ms} ms"
    return f"tool    {step.name} {_short(step.input_json)} -> {_short(out)}"


def show(result: TurnResult) -> None:
    print(f"\n{result.reply}\n")
    for step in result.steps:
        print(f"  {step.step_index:>3}  {describe(step)}")
    seconds = sum(s.latency_ms for s in result.steps) / 1000
    print(f"       total ${result.cost_usd:.5f}, {seconds:.1f} s\n")


def chat(agent: Agent) -> None:
    conversation_id = None
    print('Ask Acme support anything. Type "exit" to leave.\n')
    while True:
        try:
            message = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if message.lower() in {"exit", "quit"}:
            return
        if not message:
            continue
        try:
            result = agent.reply(message, conversation_id)
        except LLMError as exc:
            print(f"\n  The AI call failed: {exc}\n")
            continue
        conversation_id = result.conversation_id
        show(result)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("chat")
    for name in ("ask", "search"):
        commands.add_parser(name).add_argument("question")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.command == "search":
            for hit in search(db, args.question):
                print(f"{hit.score:.3f}  {hit.article_title}")
            return
        try:
            agent = Agent(db, get_llm_client())
            if args.command == "ask":
                show(agent.reply(args.question))
            else:
                chat(agent)
        except LLMError as exc:
            sys.exit(f"The AI call failed: {exc}")


if __name__ == "__main__":
    main()
