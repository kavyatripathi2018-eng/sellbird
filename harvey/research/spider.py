"""The Scrapy crawler. Run as its own process:

    python -m harvey.research.spider https://example.com out.json

It stays on one site, obeys robots.txt, waits between requests and stops
after a handful of pages.
"""

import json
import sys
from urllib.parse import urlparse

import scrapy
from scrapy.crawler import CrawlerProcess
from scrapy.exceptions import IgnoreRequest

from harvey.research.discover import USER_AGENT
from harvey.research.public_http import UnsafeURLError, check_public_url

MAX_PAGES = 6
USEFUL = ("about", "team", "career", "job", "news", "blog", "press", "service",
          "product", "pricing", "location", "contact", "join")


class PublicOnly:
    """Checks each request, redirects included."""

    def process_request(self, request, spider=None):
        try:
            check_public_url(request.url)
        except UnsafeURLError as e:
            raise IgnoreRequest(str(e)) from e


class CompanySpider(scrapy.Spider):
    name = "company"

    def __init__(self, start_url, pages, **kwargs):
        super().__init__(**kwargs)
        self.start_urls = [start_url]
        self.pages = pages
        self.host = urlparse(start_url).hostname.removeprefix("www.")

    def parse(self, response):
        host = urlparse(response.url).hostname.removeprefix("www.")
        if host != self.host or not hasattr(response, "text"):
            return
        self.pages.append({"url": response.url, "html": response.text[:600_000]})
        if response.meta.get("depth", 0):
            return
        links = {response.urljoin(h).split("#")[0]
                 for h in response.css("a::attr(href)").getall()
                 if not h.startswith(("mailto:", "tel:", "javascript:"))}
        wanted = [u for u in sorted(links)
                  if (urlparse(u).hostname or "").removeprefix("www.") == self.host
                  and any(word in urlparse(u).path.lower() for word in USEFUL)]
        for url in wanted[:MAX_PAGES - 1]:
            yield response.follow(url, self.parse)


def main() -> None:
    url, out = sys.argv[1], sys.argv[2]
    pages: list[dict] = []
    process = CrawlerProcess({
        "USER_AGENT": USER_AGENT, "ROBOTSTXT_OBEY": True, "DOWNLOAD_DELAY": 1.0,
        "CONCURRENT_REQUESTS": 1, "DEPTH_LIMIT": 1, "DOWNLOAD_TIMEOUT": 20,
        "CLOSESPIDER_PAGECOUNT": MAX_PAGES + 2, "RETRY_TIMES": 1, "LOG_LEVEL": "WARNING",
        "TELNETCONSOLE_ENABLED": False, "COOKIES_ENABLED": False,
        # Above the redirect middleware's 600, so redirect targets pass through too.
        "DOWNLOADER_MIDDLEWARES": {PublicOnly: 50},
    })
    process.crawl(CompanySpider, start_url=url, pages=pages)
    process.start()
    with open(out, "w", encoding="utf-8") as f:
        json.dump(pages, f)


if __name__ == "__main__":
    main()
