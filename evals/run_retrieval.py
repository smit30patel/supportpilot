"""Measure help-center search on its own, before any AI writes an answer. Free to run.

    cd backend && uv run python ../evals/run_retrieval.py

Each case is a question as a customer might type it, plus the article(s) that answer it.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

from app.db import SessionLocal  # noqa: E402
from app.services.embeddings import get_embedder  # noqa: E402
from app.services.retrieval import TOP_K, search  # noqa: E402


def main() -> None:
    cases = json.loads((ROOT / "retrieval_cases.json").read_text())
    rows = []
    with SessionLocal() as db:
        for case in cases:
            titles = list(dict.fromkeys(h.article_title for h in search(db, case["q"])))
            rank = next((n for n, t in enumerate(titles, 1) if t in case["want"]), None)
            rows.append({"question": case["q"], "want": case["want"], "rank": rank, "got": titles})
            if rank != 1:
                print(
                    f"{'rank ' + str(rank) if rank else 'MISSED':>7}  {case['q']}\n{'':9}{titles}"
                )
    summary = {
        "model": get_embedder().name,
        "cases": len(rows),
        "right_article_first": round(sum(r["rank"] == 1 for r in rows) / len(rows), 3),
        f"right_article_in_top_{TOP_K}": round(
            sum(r["rank"] is not None for r in rows) / len(rows), 3
        ),
    }
    out = ROOT / "results" / "retrieval.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "cases": rows}, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
