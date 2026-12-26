"""Finds businesses on OpenStreetMap. Free, no account, no key.

Cut down from Harvey's original discovery module, which also had paid search
providers. OpenStreetMap maps premises, so clinics and shops are covered well
and trades that work from a van are not.
"""

import re
import time
from urllib.parse import urlparse

import httpx

from harvey import db

USER_AGENT = "Harvey-local-sales-agent/1.0"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
BUSY = {429, 500, 502, 503, 504}

JUNK_DOMAIN_PATTERNS = tuple(re.compile(p, re.I) for p in (
    # directories & marketplaces
    r"(^|\.)(yelp|yellowpages|superpages|manta|bbb|angi|angieslist|homeadvisor)\.",
    r"(^|\.)(thumbtack|houzz|porch|buildzoom|networx|modernize|nextdoor)\.",
    r"(^|\.)(facebook|instagram|twitter|x|linkedin|youtube|tiktok|pinterest)\.",
    r"(^|\.)(meetup|eventbrite)\.",
    r"(^|\.)(indeed|glassdoor|ziprecruiter|craigslist|zillow|realtor)\.",
    r"(^|\.)(mapquest|foursquare|tripadvisor|trustpilot|birdeye|expertise)\.",
    r"(directory|listings?|find-?a-|top\d+|best-?of)\.",
    # Job boards, directories, and marketplaces.
    r"(^|\.)(naukri|jobrapido|jobsora|empleos|shine|foundit|timesjobs|freelancer|upwork)\.",
    # Indian directories & marketplaces
    r"(^|\.)(indiamart|justdial|tradeindia|exportersindia|sulekha|urbanpro|yet5)\.",
    r"(^|\.)(olx|quikr|flipkart|snapdeal|myntra|shopclues|etsy|ebay|alibaba|aliexpress)\.",
    # hobby communities & model repositories — never a prospect
    r"(^|\.)(boardgamegeek|team-bhp|hackaday|instructables|thingiverse|printables|cults3d|thangs|grabcad)\.",
    # media & reference
    r"(^|\.)(wikipedia|reddit|quora|medium|substack|forbes|inc|entrepreneur)\.",
    r"(news|magazine|journal|gazette|tribune|herald)\.(com|org|net)$",
    # institutional
    r"\.(edu|gov|mil)$",
    r"(hospital|healthsystem|medicalcenter)\.",
    r"health\.org$",
    # startup databases, launch sites and tech press (the YC preset's noise)
    r"(^|\.)(ycombinator|workatastartup|startupschool|yclist|ycdb|seedtable)\.",
    r"(^|\.)(crunchbase|techcrunch|wellfound|angel|tracxn|pitchbook)\.",
    r"(^|\.)(cbinsights|producthunt|f6s|dealroom|growjo|owler|zoominfo)\.",
    r"(^|\.)github\.com$",
    # hosted job boards: the company is whoever's board it is, not the host
    r"(^|\.)(job-)?boards\.(eu\.)?greenhouse\.io$",
    r"(^|\.)jobs\.(eu\.)?lever\.co$",
    r"(^|\.)jobs\.ashbyhq\.com$",
    r"(^|\.)(apply|jobs)\.workable\.com$",
    r"(^|\.)(jobs|careers)\.smartrecruiters\.com$",
    r"(^|\.)jobs\.jobvite\.com$",
    r"(^|\.)ats\.rippling\.com$",
    r"(^|\.)(myworkdayjobs|applytojob)\.com$",
    # a company's board on these lives on a subdomain; the bare domain is
    # the vendor, which may be someone's prospect
    r"\.(icims|bamboohr|recruitee|teamtailor)\.com$",
    r"\.breezy\.hr$",
    r"\.jobs\.personio\.(de|com)$",
    # job sites named for the job: jobs.com, careers.co.uk
    r"^(jobs|careers)\.((co|com|org|net|ac)\.)?[a-z]{2,}$",
    # accelerators' own sites (the accelerator preset's noise)
    r"(^|\.)(techstars|antler|joinef|southparkcommons|aigrant|a16z|pioneer|plugandplaytechcenter|plugandplay)\.",
    r"(^|\.)(500\.co|neo\.com)$",
    # funding news, wires and round trackers (the funding preset's noise)
    r"(^|\.)(prnewswire|businesswire|globenewswire|accesswire|einpresswire|newswire|finsmes|axios)\.",
    r"(^|\.)(venturebeat|siliconangle|eu-startups|sifted|geekwire|thesaasnews|fortune|bloomberg)\.",
    r"(^|\.)(reuters|wsj|cnbc|businessinsider|privco|recentfunding|pulse2|startupfundraising)\.",
    r"(^|\.)(startupintros|openvc|siliconcanals|startupdaily|e27|similarweb|vcbacked|roundos)\.",
    r"(^|\.)(techfundingnews|startups\.gallery)",
    r"(^|\.)tech\.eu$",
    # infrastructure that is never a prospect
    r"(^|\.)(google|bing|yahoo|duckduckgo|amazon|apple|microsoft)\.",
    r"(wordpress|wix|squarespace|shopify|godaddy|weebly|webflow)\.com$",
))

# Names that mean the row is a category page or an aggregator, not a business.
JUNK_NAME_PATTERNS = tuple(re.compile(p, re.I) for p in (
    r"^\s*(top|best|\d+)\s+\d*\s*(best\s+)?\w+.*\b(in|near|of)\b",
    r"\b(directory|listings?|reviews? of|compare|find a)\b",
    # "Ohio HOA Management Company List", "List of Plumbers in Austin"
    r"\b(compan(y|ies)|firms?|contractors?|businesses|providers?)\s+list\b",
    r"\blist of\b",
))


TAG_MAP = {
    "roof": ['craft=roofer', 'shop=roofing'],
    "plumb": ['craft=plumber'],
    "hvac": ['craft=hvac'],
    "electric": ['craft=electrician'],
    "dentist": ['amenity=dentist'],
    "lawyer": ['office=lawyer'],
    "attorney": ['office=lawyer'],
    "contractor": ['craft=builder', 'office=construction_company'],
    "landscap": ['craft=gardener', 'shop=garden_centre'],
    # Spanish terms
    "ferreter": ['shop=hardware', 'shop=doityourself'],
    "supermercado": ['shop=supermarket'],
    "abasto": ['shop=convenience', 'shop=supermarket'],
    "distribuidora": ['shop=wholesale'],
    "al mayor": ['shop=wholesale'],
    "por mayor": ['shop=wholesale'],
    "mayorista": ['shop=wholesale'],
    "contad": ['office=accountant'],
    "contable": ['office=accountant'],
    "farmacia": ['amenity=pharmacy'],
    "repuesto": ['shop=car_parts'],
    "electrodom": ['shop=electronics', 'shop=appliance'],
    "tienda de ropa": ['shop=clothes'],
    "panader": ['shop=bakery'],
    "clinica": ['amenity=clinic'],
    "clínica": ['amenity=clinic'],
    # Food and drink
    "restaurant": ['amenity=restaurant'],
    "cafe": ['amenity=cafe'],
    "coffee": ['amenity=cafe'],
    # Turkish terms
    "restoran": ['amenity=restaurant'],
    "lokanta": ['amenity=restaurant'],
    "meyhane": ['amenity=restaurant', 'amenity=bar'],
    "kafe": ['amenity=cafe'],
}


class DiscoveryError(RuntimeError):
    pass


def normalize_domain(url_or_domain: str) -> str:
    """A bare, lowercase, www-less hostname — used to spot duplicates."""
    if not url_or_domain:
        return ""
    raw = url_or_domain.strip().lower()
    if "://" not in raw:
        raw = "http://" + raw
    host = (urlparse(raw).hostname or "").strip(".")
    return host[4:] if host.startswith("www.") else host


def is_junk(domain: str, name: str = "") -> bool:
    """True when this row would pollute the database rather than fill it."""
    if domain:
        if any(p.search(domain) for p in JUNK_DOMAIN_PATTERNS):
            return True
        # A bare TLD or an IP address is never a business we can profile.
        if "." not in domain or re.fullmatch(r"[\d.]+", domain):
            return True
    if name and any(p.search(name) for p in JUNK_NAME_PATTERNS):
        return True
    return False


def tags_for(term: str) -> list[str]:
    for needle, tags in TAG_MAP.items():
        if needle in term.lower():
            return tags
    raise DiscoveryError(f"OpenStreetMap has no category for {term!r}. Try one of: "
                         + ", ".join(sorted(TAG_MAP)))


def geocode(client: httpx.Client, city: str) -> tuple[float, float]:
    """Each city is looked up once and remembered."""
    key = f"geo:{city.strip().lower()}"
    cached = db.get_setting(key)
    if not cached:
        r = client.get(NOMINATIM, params={"q": city, "format": "json", "limit": 1})
        r.raise_for_status()
        hits = r.json()
        if not hits:
            raise DiscoveryError(f"Could not find a place called {city!r}.")
        cached = f"{hits[0]['lat']},{hits[0]['lon']}"
        db.set_setting(key, cached)
        time.sleep(1)      # their limit is one request a second
    lat, lon = cached.split(",")
    return float(lat), float(lon)


def find(term: str, city: str, limit: int = 20, radius_km: int = 10) -> list[dict]:
    """Businesses of one kind around a city, skipping ones without a website."""
    tags = tags_for(term)
    with httpx.Client(headers={"User-Agent": USER_AGENT},
                      timeout=httpx.Timeout(90, connect=10)) as client:
        lat, lon = geocode(client, city)
        clauses = ""
        for tag in tags:
            key, value = tag.split("=")
            clauses += f'nwr["{key}"="{value}"]["website"](around:{radius_km * 1000},{lat},{lon});'
        query = f"[out:json][timeout:60];({clauses});out center {limit * 2};"
        for endpoint in OVERPASS:
            try:
                r = client.post(endpoint, data={"data": query})
            except httpx.HTTPError:
                continue
            if r.status_code not in BUSY:
                break
        else:
            raise DiscoveryError("OpenStreetMap's free servers are busy. Try again in a few minutes.")
        r.raise_for_status()
        try:
            data = r.json()
        except ValueError:
            raise DiscoveryError("OpenStreetMap sent an error page. Try again later.") from None
        # A refused query comes back as 200 with a remark. It is not an empty result.
        if "error" in str(data.get("remark", "")).lower():
            raise DiscoveryError(f"OpenStreetMap refused the search: {data['remark'][:150]}")

    found, seen = [], set()
    for element in data.get("elements", []):
        info = element.get("tags", {})
        name, website = info.get("name", ""), info.get("website", "")
        domain = normalize_domain(website)
        if not name or domain in seen or is_junk(domain, name):
            continue
        seen.add(domain)
        found.append({"name": name, "website": website, "industry": term,
                      "location": info.get("addr:city") or city})
        if len(found) >= limit:
            break
    return found
