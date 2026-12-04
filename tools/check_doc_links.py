"""Check relative file and image links in the repository's documentation."""

from html import unescape
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
DOCUMENTS = ("README.md", "README.tr.md", "JOURNAL.md", "FITNESS.md")
DESTINATION = r"(?:<([^>\n]+)>|((?:\\.|[^()\s]|\([^()\s]*\))+))"
INLINE = re.compile(r"\]\([ \t]*" + DESTINATION + r"(?=[ \t)])")
REFERENCE = re.compile(r"^ {0,3}\[[^\]\n]+\]:[ \t]*" + DESTINATION + r"(?=[ \t]|$)")
HTML_LINK = re.compile(r"""<(?:a|img|source)\b[^>]*?\b(?:href|src)\s*=\s*["']([^"']+)["']""", re.I)
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
MARKDOWN_ESCAPE = re.compile(r"""\\([!"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])""")


def destinations(document):
    fence = None
    for number, line in enumerate(document.read_text(encoding="utf-8").splitlines(), start=1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence) and not marker[2].strip():
                fence = None
            continue
        if marker:
            fence = marker[1]
            continue
        for match in INLINE.finditer(line):
            yield number, match[1] or match[2]
        if match := REFERENCE.match(line):
            yield number, match[1] or match[2]
        for match in HTML_LINK.finditer(line):
            yield number, match[1]


def check():
    documents = [ROOT / filename for filename in DOCUMENTS]
    documents.extend(sorted((ROOT / "docs").rglob("*.md")))
    total = pngs = 0
    errors = []
    for doc in documents:
        if not doc.is_file():
            errors.append(f"{doc.relative_to(ROOT)}: document is missing")
            continue
        for line, target in destinations(doc):
            url = urlsplit(unescape(MARKDOWN_ESCAPE.sub(r"\1", target)))
            if url.scheme or url.netloc or not url.path or url.path.startswith("/"):
                continue
            total += 1
            path = (doc.parent / unquote(url.path)).resolve()
            if path.suffix.lower() == ".png":
                pngs += 1
            if not path.is_relative_to(ROOT) or not (path.is_file() or path.is_dir()):
                errors.append(f"{doc.relative_to(ROOT)}:{line}: {target}")
    for error in errors:
        print(error)
    print(f"{len(documents)} Markdown documents, {total} relative links, {pngs} PNG links, {len(errors)} errors")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(check())
