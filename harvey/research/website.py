"""Downloads a prospect's public pages and stores them for offline use.

Scrapy does the crawl and BeautifulSoup reads the pages. A site that is blank
until its JavaScript runs is opened once in a headless browser instead.
Nothing here calls a model.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from harvey import db, netguard
from harvey.paths import ROOT
from harvey.research.extract import page_text
from harvey.research.public_http import check_public_url

MIN_TEXT = 300      # less than this usually means the page needs JavaScript


class ResearchError(RuntimeError):
    pass


def _crawl(url: str) -> list[dict]:
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder) / "pages.json"
        try:
            done = subprocess.run(
                [sys.executable, "-m", "harvey.research.spider", url, str(out)],
                cwd=ROOT, capture_output=True, text=True, timeout=180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise ResearchError(f"{url} took too long to answer.") from None
        if not out.exists():
            raise ResearchError(f"The crawler stopped early: {done.stderr[-300:]}")
        return json.loads(out.read_text(encoding="utf-8"))


def _render(url: str) -> str:
    """The page after its JavaScript ran, using whichever browser is there."""
    from playwright.sync_api import Error, sync_playwright

    def guard(route):
        try:
            check_public_url(route.request.url)
        except ValueError:
            route.abort()
        else:
            route.continue_()

    with sync_playwright() as p:
        for channel in (None, "msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel)
                break
            except Error:
                continue
        else:
            return ""
        try:
            page = browser.new_page()
            page.route("**/*", guard)
            page.goto(url, wait_until="networkidle", timeout=30_000)
            return page.content()
        except Error:
            return ""
        finally:
            browser.close()


def save_page(prospect_id: int, url: str, html: str, fetched_with: str) -> bool:
    title, text = page_text(html)
    if not text:
        return False
    db.run("INSERT INTO pages (prospect_id, url, title, text, html, fetched_with) "
           "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (prospect_id, url) DO UPDATE SET "
           "title = excluded.title, text = excluded.text, html = excluded.html, "
           "fetched_with = excluded.fetched_with, fetched_at = CURRENT_TIMESTAMP",
           prospect_id, url, title, text, html, fetched_with)
    return True


def fetch(prospect_id: int) -> int:
    """Crawl one prospect's site. Returns how many pages were saved."""
    if netguard.offline():
        raise ResearchError("Offline mode is on. Harvey will use the pages it already has.")
    prospect = db.row("SELECT * FROM prospects WHERE id = ?", prospect_id)
    if not prospect or not prospect["website"]:
        raise ResearchError("This prospect has no website to read.")
    url = prospect["website"]
    if "://" not in url:
        url = "https://" + url
    check_public_url(url)

    pages = _crawl(url)
    if not pages:
        # Either robots.txt said no or the site is down. Don't go round it.
        raise ResearchError("No pages could be read. The site may be down, or its "
                            "robots.txt asks crawlers to stay away.")
    saved = 0
    for page in pages:
        html, how = page["html"], "scrapy"
        if len(page_text(html)[1]) < MIN_TEXT:
            rendered = _render(page["url"])
            if len(rendered) > len(html):
                html, how = rendered, "playwright"
        saved += save_page(prospect_id, page["url"], html, how)
    if not saved:
        raise ResearchError("The site opened but had no readable text.")
    return saved
