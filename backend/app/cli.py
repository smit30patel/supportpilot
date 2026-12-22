"""Try SupportPilot from the terminal.

python -m app.cli chat                          # a conversation; Ctrl-D or "exit" to leave
python -m app.cli ask "How long do refunds take?"
python -m app.cli search "refund time"          # search only: free, no AI call
"""

import argparse
import sys

from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.llm.base import ChatMessage, LLMClient, LLMError
from app.llm.factory import get_llm_client
from app.services.answers import Answer, answer
from app.services.retrieval import search


def show(a: Answer) -> None:
    print(f"\n{a.text}\n")
    print("  Sources:", "; ".join(a.citations) or "none cited")
    print("  Found:  ", "; ".join(f"{h.article_title} ({h.score:.2f})" for h in a.hits))
    if a.rejected_citations:
        print("  Removed citations that were not retrieved:", "; ".join(a.rejected_citations))
    r = a.llm
    print(
        f"  {r.model}, {r.input_tokens} in / {r.output_tokens} out, "
        f"${r.cost_usd:.5f}, {r.latency_ms / 1000:.1f} s\n"
    )


def chat(db: Session, llm: LLMClient) -> None:
    history: list[ChatMessage] = []
    print('Ask Acme support anything. Type "exit" to leave.\n')
    while True:
        try:
            question = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if question.lower() in {"exit", "quit"}:
            return
        if not question:
            continue
        try:
            result = answer(db, llm, question, history)
        except LLMError as exc:
            print(f"\n  The AI call failed: {exc}\n")
            continue
        show(result)
        history += [ChatMessage("user", question), ChatMessage("assistant", result.text)]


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
            llm = get_llm_client()
            if args.command == "ask":
                show(answer(db, llm, args.question))
            else:
                chat(db, llm)
        except LLMError as exc:
            sys.exit(f"The AI call failed: {exc}")


if __name__ == "__main__":
    main()
