"""Load the help center into the search index (the kb_chunks table).

python -m app.services.ingest              # always rebuild
python -m app.services.ingest --if-stale   # rebuild only if articles or model changed
"""

import argparse
import hashlib
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import KbChunk
from app.services.chunking import chunk_text
from app.services.embeddings import Embedder, get_embedder


def read_articles() -> list[tuple[str, str]]:
    """(title, body) for every article. The first line of each file is '# Title'."""
    articles = []
    for path in sorted((Path(get_settings().samples_dir) / "help_center").glob("*.md")):
        first, _, body = path.read_text(encoding="utf-8").partition("\n")
        articles.append((first.removeprefix("# ").strip(), body.strip()))
    return articles


def index_version(chunks: list[tuple[str, str]], embedder_name: str) -> str:
    """Changes whenever the text, the chunking or the embedding model changes."""
    return hashlib.sha256(repr((embedder_name, chunks)).encode()).hexdigest()[:16]


def ingest(db: Session, embedder: Embedder | None = None, only_if_stale: bool = False) -> int:
    """Rebuild the index in one transaction. Returns the number of chunks written."""
    embedder = embedder or get_embedder()
    chunks = [(title, text) for title, body in read_articles() for text in chunk_text(body)]
    if not chunks:
        raise RuntimeError("No help-center articles found. Check SAMPLES_DIR.")
    version = index_version(chunks, embedder.name)
    if only_if_stale and set(db.scalars(select(KbChunk.index_version).distinct())) == {version}:
        return 0

    # The title is embedded with the text, since it often says best what a chunk is about.
    vectors = embedder.passages([f"{title}\n\n{text}" for title, text in chunks])
    db.execute(delete(KbChunk))
    db.add_all(
        KbChunk(article_title=title, text=text, embedding=vector, index_version=version)
        for (title, text), vector in zip(chunks, vectors, strict=True)
    )
    db.commit()
    return len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--if-stale", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        written = ingest(db, only_if_stale=args.if_stale)
    print(f"Indexed {written} chunks." if written else "The search index is already up to date.")


if __name__ == "__main__":
    main()
