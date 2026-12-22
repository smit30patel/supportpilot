"""Split help-center articles into overlapping chunks for search."""

import re

_TOKEN = re.compile(r"\w+|[^\w\s]")


def count_tokens(text: str) -> int:
    """Rough count (words plus punctuation marks). Close enough for sizing chunks."""
    return len(_TOKEN.findall(text))


def _split_long(text: str, max_tokens: int) -> list[str]:
    pieces, current = [], ""
    for word in re.findall(r"\S+\s*", text):
        if current and count_tokens(current + word) > max_tokens:
            pieces.append(current.strip())
            current = ""
        current += word
    return [*pieces, current.strip()] if current.strip() else pieces


def _tail(text: str, tokens: int) -> str:
    """The last whole words of text, up to about `tokens` tokens."""
    words = text.split()
    start = len(words)
    while start > 0 and count_tokens(" ".join(words[start - 1 :])) <= tokens:
        start -= 1
    return " ".join(words[start:])


def chunk_text(text: str, max_tokens: int = 400, overlap: int = 50) -> list[str]:
    """Pack whole paragraphs into chunks of up to max_tokens.

    Each chunk after the first starts with the end of the one before, so a fact that sits on a
    boundary is complete in at least one of them.
    """
    room = max_tokens - overlap
    parts: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text.strip()):
        parts += [paragraph] if count_tokens(paragraph) <= room else _split_long(paragraph, room)

    chunks: list[str] = []
    current = ""
    for part in parts:
        joined = f"{current}\n\n{part}" if current else part
        if current and count_tokens(joined) > max_tokens:
            chunks.append(current)
            joined = f"{_tail(current, overlap)}\n\n{part}"
        current = joined
    return [*chunks, current] if current else chunks
