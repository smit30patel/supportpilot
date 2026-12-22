import pytest
from sqlalchemy import func, select

from app.models import KbChunk
from app.services.ingest import ingest
from app.services.retrieval import search


@pytest.fixture
def kb(db):
    ingest(db)
    return db


def test_ingest_covers_every_article_and_skips_when_current(kb):
    titles = select(func.count(func.distinct(KbChunk.article_title)))
    assert kb.scalar(titles) == 40
    assert ingest(kb, only_if_stale=True) == 0
    kb.execute(KbChunk.__table__.update().values(index_version="old"))
    assert ingest(kb, only_if_stale=True) >= 40
    assert kb.scalar(titles) == 40


def test_search_returns_the_best_four_in_order(kb):
    hits = search(kb, "duties and import taxes")
    assert len(hits) == 4
    assert hits[0].article_title == "Duties and import taxes"
    assert [h.score for h in hits] == sorted((h.score for h in hits), reverse=True)
