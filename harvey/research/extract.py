"""HTML to readable text."""

import re

from bs4 import BeautifulSoup, Comment

DROP = ["script", "style", "noscript", "template", "svg", "iframe", "form", "title"]
BLOCKS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "th", "dt", "dd", "div",
          "section", "article", "header", "footer", "main", "aside", "nav", "blockquote",
          "figcaption", "body", "ul", "ol", "table", "tr"}


def page_text(html: str) -> tuple[str, str]:
    """(title, text) with one line per block, in reading order."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    for tag in soup(DROP):
        tag.decompose()
    chunks, current = [], None
    for node in soup.find_all(string=True):
        if isinstance(node, Comment):
            continue
        block = next((p for p in node.parents if p.name in BLOCKS), soup)
        if block is not current:
            chunks.append("")
            current = block
        chunks[-1] += str(node)
    lines = dict.fromkeys(re.sub(r"\s+", " ", c).strip() for c in chunks)
    return title, "\n".join(line for line in lines if len(line) > 2)


def sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        for part in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", line.strip()):
            if 25 <= len(part) <= 400:
                out.append(part)
    return out
