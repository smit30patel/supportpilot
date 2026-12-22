import pytest
from sqlalchemy import func, select

from app.llm.base import ChatMessage
from app.llm.fake_client import FakeClient
from app.models import KbChunk, LLMCall
from app.services.answers import answer, check_citations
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


def test_citations_are_kept_only_for_articles_the_model_saw():
    text, cited, rejected = check_citations(
        "It's 30 days [Return policy]. Refunds are fast [when you’ll get your refund.]. "
        "Free pizza [Pizza policy]. Again [Return policy].",
        ["Return policy", "When you'll get your refund"],
    )
    assert cited == ["Return policy", "When you'll get your refund"]
    assert rejected == ["Pizza policy"]
    assert text == (
        "It's 30 days [Return policy]. Refunds are fast [When you'll get your refund]. "
        "Free pizza. Again [Return policy]."
    )


def test_answer_sends_the_articles_and_logs_the_cost(kb):
    llm = FakeClient(reply="Customers pay them [Duties and import taxes].")
    result = answer(kb, llm, "who pays duties and import taxes?")
    assert result.citations == ["Duties and import taxes"]
    sent = llm.calls[0]["messages"]
    assert '<article title="Duties and import taxes">' in sent[-1].content
    assert kb.scalar(select(func.count()).select_from(LLMCall)) == 1


def test_follow_up_questions_search_with_the_previous_question(kb):
    history = [ChatMessage("user", "duties and import taxes"), ChatMessage("assistant", "Sure.")]
    result = answer(kb, FakeClient(), "and for that?", history)
    assert result.hits[0].article_title == "Duties and import taxes"


def test_only_the_last_12_messages_are_remembered(kb):
    history = []
    for n in range(20):
        history += [ChatMessage("user", f"q{n}"), ChatMessage("assistant", f"a{n}")]
    llm = FakeClient()
    answer(kb, llm, "now", history)
    sent = llm.calls[0]["messages"]
    assert len(sent) == 13
    assert sent[0] == ChatMessage("user", "q14")
