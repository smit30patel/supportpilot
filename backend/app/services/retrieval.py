"""Find the help-center chunks closest in meaning to a question."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import KbChunk
from app.services.embeddings import Embedder, get_embedder

TOP_K = 4


@dataclass(frozen=True)
class Hit:
    article_title: str
    text: str
    score: float  # cosine similarity; higher is closer


def search(db: Session, query: str, k: int = TOP_K, embedder: Embedder | None = None) -> list[Hit]:
    vector = (embedder or get_embedder()).query(query)
    if db.get_bind().dialect.name == "postgresql":
        distance = KbChunk.embedding.cosine_distance(vector)
        rows = db.execute(select(KbChunk, distance).order_by(distance).limit(k)).all()
        return [Hit(c.article_title, c.text, round(1 - d, 4)) for c, d in rows]

    # SQLite (tests) has no vector type. Vectors have length 1, so a dot product is the cosine.
    hits = [
        Hit(
            c.article_title,
            c.text,
            round(sum(a * b for a, b in zip(c.embedding, vector, strict=True)), 4),
        )
        for c in db.scalars(select(KbChunk))
    ]
    return sorted(hits, key=lambda h: h.score, reverse=True)[:k]
