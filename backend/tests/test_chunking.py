from app.services.chunking import chunk_text, count_tokens


def test_short_text_is_one_chunk():
    assert chunk_text("One.\n\nTwo.") == ["One.\n\nTwo."]
    assert chunk_text("  \n\n ") == []


def test_long_text_is_split_with_overlap_and_nothing_lost():
    paragraphs = [" ".join(f"p{p}w{w}" for w in range(60)) for p in range(10)]
    chunks = chunk_text("\n\n".join(paragraphs), max_tokens=200, overlap=30)
    assert len(chunks) > 3
    assert all(count_tokens(c) <= 200 for c in chunks)
    for word in " ".join(paragraphs).split():
        assert any(word in c.split() for c in chunks)
    for before, after in zip(chunks, chunks[1:], strict=False):
        assert after.split()[:30] == before.split()[-30:]


def test_one_huge_paragraph_is_still_split():
    chunks = chunk_text(" ".join(f"w{n}" for n in range(1000)), max_tokens=100, overlap=10)
    assert all(count_tokens(c) <= 100 for c in chunks)
    assert chunks[-1].endswith("w999")
