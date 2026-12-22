"""Checks that need real Postgres with pgvector. Skipped unless TEST_POSTGRES_URL is set (CI sets
it). Everything happens in a temporary schema that is dropped afterwards."""

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.acme import service
from app.acme.seed import load_file, seed
from app.db import Base
from app.services.ingest import ingest
from app.services.retrieval import search

URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_POSTGRES_URL is not set")


@pytest.fixture
def pg():
    admin = create_engine(URL)
    with admin.begin() as c:
        c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        c.execute(text("DROP SCHEMA IF EXISTS supportpilot_test CASCADE"))
        c.execute(text("CREATE SCHEMA supportpilot_test"))
    engine = create_engine(URL, connect_args={"options": "-csearch_path=supportpilot_test,public"})
    Base.metadata.create_all(engine, checkfirst=False)
    with Session(engine) as session:
        yield session
    engine.dispose()
    with admin.begin() as c:
        c.execute(text("DROP SCHEMA supportpilot_test CASCADE"))
    admin.dispose()


def test_vector_search(pg):
    ingest(pg)
    hits = search(pg, "duties and import taxes")
    assert len(hits) == 4
    assert hits[0].article_title == "Duties and import taxes"
    assert hits[0].score > hits[-1].score


def test_new_return_ids_continue_after_the_loaded_ones(pg):
    seed(pg)
    jordan = load_file("demo_customers")[1]
    row = service.create_return(pg, jordan["order_id"], 3, "Too small", jordan["email"])
    assert row.id == 31
