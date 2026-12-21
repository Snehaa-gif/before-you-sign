"""READ: open a PDF and cut it into cards, one per clause. (Your Lesson 3.)"""
import io
import re

from pypdf import PdfReader

MAX_PAGES = 40
MAX_CARD = 1200  # characters; longer clauses are cut again so the meaning stays sharp

# A new card starts on a line like "8. Notice Period", "8) Notice" or "ANNEXURE A"
CLAUSE_START = r"\n(?=\s*(?:\d{1,2}[.)]\s+\S|(?:CLAUSE|ARTICLE|SCHEDULE|ANNEXURE)\s+\w+))"


class ReadError(Exception):
    """A problem we can explain to the user."""


def read_pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF-"):
        raise ReadError("That file isn't a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ReadError("That PDF is password protected.")
        if len(reader.pages) > MAX_PAGES:
            raise ReadError(f"That PDF is over {MAX_PAGES} pages.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except ReadError:
        raise
    except Exception as error:
        raise ReadError("That PDF couldn't be opened.") from error
    if len(text.strip()) < 80:
        raise ReadError("That PDF looks like a scan. It has no text to read.")
    return text


def make_cards(text: str) -> list[dict]:
    pieces = [p for p in re.split(CLAUSE_START, "\n" + text) if p.strip()]
    if len(pieces) < 3:  # no numbered clauses: fall back to groups of lines
        pieces = _group_lines(text)

    cards = []
    for piece in pieces:
        lines = [line.strip() for line in piece.strip().splitlines() if line.strip()]
        title = ""
        if len(lines) > 1 and len(lines[0]) <= 70:
            title, lines = lines[0], lines[1:]
        for body in _split_long(re.sub(r"\s+", " ", " ".join(lines))):
            cards.append({"title": title, "body": body})
    return cards


def _group_lines(text: str, size: int = 600) -> list[str]:
    groups, current = [], ""
    for line in text.splitlines():
        if current and len(current) + len(line) > size:
            groups.append(current)
            current = ""
        current += line + "\n"
    return groups + [current] if current.strip() else groups


def _split_long(body: str) -> list[str]:
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.;])\s+", body):
        while len(sentence) > MAX_CARD:  # one endless sentence
            sentence, rest = sentence[:MAX_CARD], sentence[MAX_CARD:]
            if current:
                parts.append(current)
            parts.append(sentence)
            current, sentence = "", rest
        if current and len(current) + len(sentence) > MAX_CARD:
            parts.append(current)
            current = ""
        current = f"{current} {sentence}".strip()
    return parts + [current] if current else parts
