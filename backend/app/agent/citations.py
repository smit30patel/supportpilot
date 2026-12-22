"""Check in code that every article the agent cites is one it was really shown."""

import re

_CITATION = re.compile(r"\s?\[([^\[\]\n]+)\](?!\()")


def _key(title: str) -> str:
    return title.replace("\u2019", "'").strip().rstrip(".").lower()


def check_citations(text: str, allowed: list[str]) -> tuple[str, list[str], list[str]]:
    """Keep citations of articles the model was shown, and remove any others from the text.

    Returns the cleaned text, the titles cited, and the titles that were removed.
    """
    titles = {_key(t): t for t in allowed}
    cited: list[str] = []
    rejected: list[str] = []

    def replace(match: re.Match[str]) -> str:
        title = titles.get(_key(match.group(1)))
        if title is None:
            rejected.append(match.group(1))
            return ""
        if title not in cited:
            cited.append(title)
        return f" [{title}]"

    return _CITATION.sub(replace, text).strip(), cited, rejected
