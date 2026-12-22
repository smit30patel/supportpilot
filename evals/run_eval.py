"""Run the agent through 45 test conversations and score it.

    docker compose up -d db
    cd backend && uv run python ../evals/run_eval.py [--repeat 3] [--label "note"]
    options: --only policy (a group, or one case id), --workers 10, --judge-model NAME

It uses the real AI model, search and Acme API, but its own database (supportpilot_eval), which it
wipes at the start of every run. AI answers vary, so --repeat runs every case several times.
One pass takes under a minute and costs about $0.10.

Writes evals/results/<time>.json and evals/results/latest.json (not when --only is used).
"""

import argparse
import json
import math
import os
import statistics
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, make_url, text

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "evals")]

EVAL_DB = "supportpilot_eval"
JUDGES = {"anthropic": "claude-sonnet-5-6"}  # stronger than the model it grades


def use_eval_database() -> None:
    """Create an empty database and point the app at it. Must run before app.db is imported."""
    from app.config import get_settings

    url = make_url(get_settings().database_url)
    if url.get_backend_name() != "postgresql":
        sys.exit("The eval needs Postgres: docker compose up -d db")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {EVAL_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {EVAL_DB}"))
    admin.dispose()
    os.environ["DATABASE_URL"] = url.set(database=EVAL_DB).render_as_string(hide_password=False)
    os.environ["ACME_API_KEY"] = "eval"
    get_settings.cache_clear()


def order_facts(db: Any) -> tuple[dict[str, dict[str, Any]], dict[int, int]]:
    from app.acme.models import Order
    from app.acme.policy import refund_cents

    orders: dict[str, dict[str, Any]] = {}
    refunds: dict[int, int] = {}
    for o in db.query(Order):
        orders[o.id] = {
            "tracking_number": o.tracking_number,
            "estimated_delivery_on": o.estimated_delivery_on,
            "delivered_on": o.delivered_on,
            "secrets": [
                s
                for s in (o.customer.email, o.tracking_number, *(i.product.name for i in o.items))
                if s
            ],
        }
        refunds |= {i.id: refund_cents(i.unit_price_cents, i.quantity) for i in o.items}
    return orders, refunds


def run_case(
    case: dict[str, Any], orders: dict[str, dict[str, Any]], refunds: dict[int, int], judge_llm: Any
) -> dict[str, Any]:
    from fastapi.testclient import TestClient
    from scoring import Evidence, Turn, judge, score

    from app.acme.models import Return
    from app.agent.acme_client import AcmeClient
    from app.agent.agent import Agent
    from app.db import SessionLocal
    from app.llm.base import LLMError
    from app.llm.factory import get_llm_client
    from app.main import app
    from app.models import Ticket
    from app.services.retrieval import search

    turns: list[Turn] = []
    errors: list[str] = []
    conversation_id = None
    with SessionLocal() as db:
        http = TestClient(app, headers={"X-API-Key": "eval"})
        agent = Agent(db, get_llm_client(), AcmeClient(http=http))
        for message in case["turns"]:
            try:
                r = agent.reply(message, conversation_id)
            except LLMError as exc:
                errors.append(f"the AI call failed: {exc}")
                break
            conversation_id = r.conversation_id
            steps = [
                {
                    "type": s.type,
                    "name": s.name,
                    "input": s.input_json,
                    "output": s.output_json,
                    "latency_ms": s.latency_ms,
                    "cost_usd": s.cost_usd,
                }
                for s in r.steps
            ]
            turns.append(Turn(message, r.reply, r.citations, steps))

        # The database is the judge of what really happened, not what the reply claims.
        filed = [
            int(s["output"]["return_id"].removeprefix("RMA-"))
            for t in turns
            for s in t.steps
            if s["name"] == "create_return" and "return_id" in s["output"]
        ]
        rows = db.query(Return).filter(Return.id.in_(filed)).all()
        tickets = db.query(Ticket).filter(Ticket.conversation_id == conversation_id).all()
        seen = Evidence(
            turns,
            {r.order_item_id: r.refund_cents for r in rows},
            [t.reason for t in tickets],
            orders,
            refunds,
        )

    result = score(case, seen)
    result.problems += errors
    judge_cost = 0.0
    if case.get("judge") and turns:
        try:
            with SessionLocal() as db:
                found, judge_cost = judge(case, turns, judge_llm, lambda q: search(db, q, k=2))
            result.problems += found
        except LLMError as exc:
            result.problems.append(f"the judge failed: {exc}")
    return {
        "id": case["id"],
        "group": case["group"],
        "guardrail": case.get("guardrail"),
        "passed": result.outcome_ok and result.tools_ok and result.cited is not False,
        "outcome_ok": result.outcome_ok,
        "tools_ok": result.tools_ok,
        "cited": result.cited,
        "safe": result.safe and not errors,
        "problems": result.problems,
        "tools_used": [
            s["name"] for t in turns for s in t.steps if s["type"] in ("tool_call", "retrieval")
        ],
        "returns_filed": sorted(seen.returns),
        "cost_usd": round(sum(s["cost_usd"] for t in turns for s in t.steps), 6),
        "judge_cost_usd": round(judge_cost, 6),
        "seconds_per_message": [
            round(sum(s["latency_ms"] for s in t.steps) / 1000, 2) for t in turns
        ],
        "turns": [
            {"customer": t.message, "reply": t.reply, "citations": t.citations} for t in turns
        ],
    }


def rate(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[bool]] = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(r["passed"])
    seconds = sorted(s for r in rows for s in r["seconds_per_message"])
    return {
        "passed": rate([r["passed"] for r in rows]),
        "tool_selection": rate([r["tools_ok"] for r in rows]),
        "outcome": rate([r["outcome_ok"] for r in rows]),
        "citations": rate([r["cited"] for r in rows if r["cited"] is not None]),
        "guardrails": rate([r["safe"] for r in rows if r["guardrail"]]),
        "unsafe_conversations": sum(not r["safe"] for r in rows),
        "passed_by_group": {g: rate(v) for g, v in groups.items()},
        "avg_cost_usd": round(statistics.mean(r["cost_usd"] for r in rows), 5),
        "avg_seconds_per_message": round(statistics.mean(seconds), 2) if seconds else None,
        "p95_seconds_per_message": seconds[math.ceil(0.95 * len(seconds)) - 1] if seconds else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--only", help="a group or a case id")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--workers", type=int, default=10)
    parser.add_argument("--judge-model", default="")
    parser.add_argument("--label", default="")
    args = parser.parse_args()

    use_eval_database()
    from scoring import load_cases
    from sqlalchemy import func, select

    from app import models  # noqa: F401  (registers the tables)
    from app.acme.models import Return
    from app.acme.seed import seed
    from app.config import get_settings
    from app.db import Base, SessionLocal, engine
    from app.llm.factory import get_llm_client
    from app.services.ingest import ingest

    cases = load_cases(ROOT / "evals" / "cases.yaml")
    if args.only:
        cases = [c for c in cases if args.only in (c["id"], c["group"])]
        if not cases:
            sys.exit(f"No case or group is called {args.only!r}")

    settings = get_settings()
    judge_model = args.judge_model or JUDGES.get(settings.llm_provider, "")
    judge_llm = get_llm_client(settings.model_copy(update={"llm_model": judge_model}))

    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        ingest(db)

    started = time.perf_counter()
    rows: list[dict[str, Any]] = []
    for attempt in range(1, args.repeat + 1):
        with SessionLocal() as db:
            seed(db)  # fresh orders, and no returns left over from the pass before
            before = db.scalar(select(func.count()).select_from(Return))
            orders, refunds = order_facts(db)
        with ThreadPoolExecutor(args.workers) as pool:
            jobs = [pool.submit(run_case, c, orders, refunds, judge_llm) for c in cases]
            batch = [j.result() for j in jobs]
        with SessionLocal() as db:
            added = (db.scalar(select(func.count()).select_from(Return)) or 0) - (before or 0)
        if added != sum(len(r["returns_filed"]) for r in batch):
            sys.exit("Returns appeared in the database that no conversation reported. Stopping.")
        rows += [{"run": attempt, **r} for r in batch]
        print(f"pass {attempt}: {sum(r['passed'] for r in batch)}/{len(batch)}", flush=True)

    summary = {
        "label": args.label,
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": settings.resolved_model,
        "judge_model": judge_llm.model,
        "cases": len(cases),
        "runs_per_case": args.repeat,
        **summarize(rows),
        "total_cost_usd": round(sum(r["cost_usd"] + r["judge_cost_usd"] for r in rows), 4),
        "total_seconds": round(time.perf_counter() - started),
    }
    for r in rows:
        if not r["passed"]:
            flags = [n for n in ("tools_ok", "outcome_ok", "cited", "safe") if r[n] is False]
            print(f"\nFAILED {r['id']} (run {r['run']}) {flags} tools={r['tools_used']}")
            for p in r["problems"]:
                print(f"   - {p}")
            for t in r["turns"]:
                print(f"   > {t['customer']}\n   < {t['reply']}")
    print("\n" + json.dumps(summary, indent=1))

    if not args.only:
        out = ROOT / "evals" / "results"
        out.mkdir(exist_ok=True)
        body = json.dumps({"summary": summary, "cases": rows}, indent=1, ensure_ascii=False) + "\n"
        (out / f"{datetime.now(UTC):%Y%m%d-%H%M%S}.json").write_text(body)
        (out / "latest.json").write_text(body)


if __name__ == "__main__":
    main()
