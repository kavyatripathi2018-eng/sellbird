"""The dashboard's API. Listens on this machine only."""

import csv
import io
import json
import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from harvey import __version__, db, hardware, jobs, netguard, samples
from harvey.config import EMBEDDING_MODEL, load_settings
from harvey.llm import brain, ollama
from harvey.paths import WEB_DIR, data_dir
from harvey.research import discover
from harvey.research.website import save_page
from harvey.sales import signals, workflows

LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}


def set_up_logging() -> None:
    folder = data_dir() / "logs"
    folder.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    for name, file in (("harvey", "harvey.log"), ("harvey.inference", "inference.log")):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        if not logger.handlers:
            handler = RotatingFileHandler(folder / file, maxBytes=2_000_000, backupCount=3,
                                          encoding="utf-8")
            handler.setFormatter(fmt)
            logger.addHandler(handler)


@asynccontextmanager
async def lifespan(app):
    set_up_logging()
    netguard.install()
    db.init()
    netguard.set_offline(load_settings().offline or db.get_setting("offline") == "1")
    jobs.start()
    yield
    jobs.stop()


app = FastAPI(title="Harvey", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    """A website open in the same browser must not be able to use this API."""
    host = urlparse(f"//{request.headers.get('host', '')}").hostname
    origin = request.headers.get("origin")
    if host not in LOCAL_NAMES or (origin and urlparse(origin).netloc != request.headers["host"]):
        return JSONResponse({"detail": "Harvey only answers this computer."}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
    return response


@app.exception_handler(workflows.NotReady)
async def _not_ready(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


def _find(table: str, row_id: int) -> dict:
    found = db.row(f"SELECT * FROM {table} WHERE id = ?", row_id)
    if not found:
        raise HTTPException(404, "Not found")
    return found


# ── Status ──

@app.get("/api/status")
def status():
    outside = netguard.events()
    return {
        "version": __version__, "brain": brain.status(), "offline": netguard.offline(),
        "outside_connections": len(outside),
        "jobs": {r["status"]: r["n"] for r in
                 db.rows("SELECT status, COUNT(*) AS n FROM jobs GROUP BY status")},
        "running": db.row("SELECT label, started_at FROM jobs WHERE status = 'running'"),
    }


@app.get("/api/system")
def system():
    info = hardware.detect()
    return {"hardware": info, "recommended": hardware.recommend(info), "models": hardware.MODELS,
            "brain": brain.status(), "embedding_model": EMBEDDING_MODEL,
            "ollama_url": load_settings().ollama_url, "network": netguard.events()[-50:],
            "offline": netguard.offline()}


class ModelChoice(BaseModel):
    model: str = Field(max_length=100)


@app.post("/api/model")
def choose_model(body: ModelChoice):
    if ollama.is_cloud(body.model):
        raise HTTPException(400, "That model runs on someone else's servers. Pick a local one.")
    db.set_setting("model", body.model)
    return brain.status()


class Offline(BaseModel):
    on: bool


@app.post("/api/offline")
def set_offline(body: Offline):
    if body.on:
        netguard.clear()
    netguard.set_offline(body.on)
    db.set_setting("offline", "1" if body.on else "0")
    return {"offline": netguard.offline()}


@app.get("/api/inferences")
def inferences(limit: int = 50):
    return db.rows("SELECT id, task, model, endpoint, status, error, prompt_tokens, output_tokens, "
                   "seconds, tokens_per_second, offline, created_at FROM inferences "
                   "ORDER BY id DESC LIMIT ?", min(limit, 500))


@app.get("/api/inferences/{call_id}")
def inference(call_id: int):
    return _find("inferences", call_id)


# ── Company and products ──

class Company(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website: str = Field("", max_length=300)
    sender_name: str = Field("", max_length=100)
    sender_role: str = Field("", max_length=100)
    about: str = Field(min_length=40, max_length=8000)


class Product(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=20, max_length=2000)
    pricing: str = Field("", max_length=300)
    offer: str = Field("", max_length=300)
    notes: str = Field("", max_length=2000)


@app.get("/api/company")
def get_company():
    return {"company": db.row("SELECT * FROM company WHERE id = 1"),
            "profile": db.get_result("profile")}


@app.put("/api/company")
def put_company(body: Company):
    db.run("INSERT INTO company (id, name, website, sender_name, sender_role, about) "
           "VALUES (1, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET name = excluded.name, "
           "website = excluded.website, sender_name = excluded.sender_name, "
           "sender_role = excluded.sender_role, about = excluded.about",
           body.name, body.website, body.sender_name, body.sender_role, body.about)
    return get_company()


@app.get("/api/products")
def get_products():
    return [{**p, "icp": db.get_result("icp", p["id"])}
            for p in db.rows("SELECT * FROM products ORDER BY id")]


@app.post("/api/products")
def add_product(body: Product):
    if db.row("SELECT 1 FROM products WHERE name = ?", body.name):
        raise HTTPException(409, "There is already a product with that name.")
    return {"id": db.insert("products", **body.model_dump())}


@app.put("/api/products/{product_id}")
def edit_product(product_id: int, body: Product):
    _find("products", product_id)
    if db.row("SELECT 1 FROM products WHERE name = ? AND id != ?", body.name, product_id):
        raise HTTPException(409, "There is already a product with that name.")
    db.run("UPDATE products SET name = ?, description = ?, pricing = ?, offer = ?, notes = ? "
           "WHERE id = ?", *body.model_dump().values(), product_id)
    return _find("products", product_id)


@app.delete("/api/products/{product_id}")
def delete_product(product_id: int):
    db.run("DELETE FROM products WHERE id = ?", product_id)
    return {"ok": True}


class IcpEdit(BaseModel):
    industries: list[str] = Field(min_length=1, max_length=10)
    buyer_roles: list[str] = Field(min_length=1, max_length=10)
    pains: list[str] = Field(min_length=1, max_length=10)
    disqualifiers: list[str] = Field(max_length=10)
    min_employees: int = Field(ge=1)
    max_employees: int = Field(ge=1)


@app.put("/api/products/{product_id}/icp")
def edit_icp(product_id: int, body: IcpEdit):
    current = db.get_result("icp", product_id)
    if not current:
        raise HTTPException(409, "Generate the ideal customer profile first.")
    if body.max_employees < body.min_employees:
        raise HTTPException(422, "The largest size is smaller than the smallest.")
    meta = current.pop("_meta")
    db.save_result("icp", {**current, **body.model_dump()}, product_id=product_id,
                   inference_id=meta["inference_id"], edited=True)
    return db.get_result("icp", product_id)


# ── Prospects ──

class Prospect(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website: str = Field("", max_length=300)
    industry: str = Field("", max_length=100)
    employees: int | None = Field(None, ge=1)
    location: str = Field("", max_length=100)
    contact_name: str = Field("", max_length=100)
    contact_role: str = Field("", max_length=100)
    contact_email: str = Field("", max_length=200)


class PageText(BaseModel):
    text: str = Field(min_length=40, max_length=50_000)


class Import(BaseModel):
    csv: str = Field(max_length=2_000_000)


class Discover(BaseModel):
    term: str = Field(min_length=2, max_length=50)
    city: str = Field(min_length=2, max_length=100)
    limit: int = Field(10, ge=1, le=30)


def _add_prospect(values: dict, source: str) -> bool:
    if db.row("SELECT 1 FROM prospects WHERE name = ? AND website = ?",
              values["name"], values["website"]):
        return False
    db.insert("prospects", source=source, **values)
    return True


@app.get("/api/prospects")
def get_prospects(product_id: int | None = None):
    out = db.rows("SELECT p.*, (SELECT COUNT(*) FROM pages WHERE prospect_id = p.id) AS pages "
                  "FROM prospects p ORDER BY p.id")
    if product_id:
        for p in out:
            for kind in jobs.STEPS:
                result = db.get_result(kind, product_id, p["id"])
                p[kind] = result if kind == "score" else bool(result)
        out.sort(key=lambda p: -(p["score"]["total"] if p["score"] else -1))
    return out


@app.post("/api/prospects")
def add_prospect(body: Prospect):
    if not _add_prospect(body.model_dump(), "manual"):
        raise HTTPException(409, "That prospect is already in the list.")
    return {"ok": True}


@app.post("/api/prospects/import")
def import_prospects(body: Import):
    reader = csv.DictReader(io.StringIO(body.csv.lstrip("\ufeff")))
    fields = {(f or "").strip().lower(): f for f in reader.fieldnames or []}
    if "name" not in fields:
        raise HTTPException(422, "The first row must be column names and include 'name'.")
    added = skipped = 0
    for line in reader:
        values = {k: (line.get(fields[k]) or "").strip() if k in fields else ""
                  for k in Prospect.model_fields}
        values["employees"] = values["employees"] if values["employees"].isdigit() else None
        try:
            ok = _add_prospect(Prospect(**values).model_dump(), "import")
        except ValueError:
            ok = False
        added, skipped = added + ok, skipped + (not ok)
    return {"added": added, "skipped": skipped}


@app.post("/api/prospects/discover")
def discover_prospects(body: Discover):
    if netguard.offline():
        raise HTTPException(409, "Offline mode is on, and finding new businesses needs the internet.")
    try:
        found = discover.find(body.term, body.city, body.limit)
    except (discover.DiscoveryError, OSError, discover.httpx.HTTPError) as e:
        raise HTTPException(502, str(e) or "Could not reach OpenStreetMap.") from e
    blank = Prospect(name="x").model_dump()
    added = sum(_add_prospect({**blank, **f}, "openstreetmap") for f in found)
    return {"found": len(found), "added": added}


@app.get("/api/prospects/export")
def export_prospects(product_id: int):
    product = _find("products", product_id)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["score", "tier", "company", "website", "contact", "role", "email",
                     "subject", "body"])
    for p in get_prospects(product_id):
        if p["opted_out"] or not p["score"]:
            continue
        mail = db.get_result("email", product_id, p["id"]) or {"subject": "", "body": ""}
        cells = [p["score"]["total"], p["score"]["tier"], p["name"], p["website"],
                 p["contact_name"], p["contact_role"], p["contact_email"], mail["subject"], mail["body"]]
        # A leading = + - @ would run as a formula in Excel.
        writer.writerow([f"'{c}" if isinstance(c, str) and c[:1] in "=+-@" and c else c
                         for c in cells])
    name = "".join(ch if ch.isalnum() else "-" for ch in product["name"].lower())
    return Response("\ufeff" + buffer.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="harvey-{name.encode("ascii", "ignore").decode()}.csv"'})


@app.get("/api/prospects/{prospect_id}")
def get_prospect(prospect_id: int, product_id: int):
    prospect = _find("prospects", prospect_id)
    pages = db.rows("SELECT id, url, title, fetched_with, fetched_at, LENGTH(text) AS size "
                    "FROM pages WHERE prospect_id = ?", prospect_id)
    return {"prospect": prospect, "pages": pages, "signal_labels": signals.LABELS,
            **{kind: db.get_result(kind, product_id, prospect_id) for kind in jobs.STEPS}}


@app.delete("/api/prospects/{prospect_id}")
def delete_prospect(prospect_id: int):
    db.run("DELETE FROM prospects WHERE id = ?", prospect_id)
    return {"ok": True}


@app.post("/api/prospects/{prospect_id}/text")
def add_page_text(prospect_id: int, body: PageText):
    _find("prospects", prospect_id)
    paragraphs = "".join(f"<p>{line}</p>" for line in
                         body.text.replace("&", "&amp;").replace("<", "&lt;").splitlines() if line.strip())
    count = db.row("SELECT COUNT(*) AS n FROM pages WHERE prospect_id = ?", prospect_id)["n"]
    save_page(prospect_id, f"notes-{count + 1}", paragraphs, "pasted")
    # Pasted notes aren't a web page, so the HTML checks must not read them.
    db.run("UPDATE pages SET html = '' WHERE prospect_id = ? AND fetched_with = 'pasted'", prospect_id)
    return {"ok": True}


@app.post("/api/prospects/{prospect_id}/opt-out")
def set_opt_out(prospect_id: int, body: Offline):
    _find("prospects", prospect_id)
    db.run("UPDATE prospects SET opted_out = ? WHERE id = ?", int(body.on), prospect_id)
    return {"ok": True}


class EmailEdit(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


@app.put("/api/prospects/{prospect_id}/email")
def edit_email(prospect_id: int, product_id: int, body: EmailEdit):
    current = db.get_result("email", product_id, prospect_id)
    if not current:
        raise HTTPException(409, "There is no draft to edit yet.")
    db.save_result("email", {**body.model_dump(), "issues": [], "attempts": 0}, product_id,
                   prospect_id, current["_meta"]["inference_id"], edited=True)
    return db.get_result("email", product_id, prospect_id)


@app.post("/api/products/{product_id}/quick-score")
def quick_score(product_id: int):
    """Rules only, for when the model is down. Leaves full scores alone."""
    done, skipped = 0, []
    for p in db.rows("SELECT id, name FROM prospects"):
        current = db.get_result("score", product_id, p["id"])
        if current and not current["provisional"]:
            continue
        try:
            workflows.score(product_id, p["id"], use_model=False)
            done += 1
        except workflows.NotReady as e:
            if not db.get_result("icp", product_id):
                raise
            skipped.append(f"{p['name']}: {e}")
    return {"scored": done, "skipped": skipped}


# ── Jobs ──

class Work(BaseModel):
    kind: str
    product_id: int | None = None
    prospect_id: int | None = None


@app.post("/api/jobs")
def add_work(body: Work):
    """`kind` is one step, or: all_steps (one prospect), pipeline (every prospect)."""
    product, prospect = body.product_id, body.prospect_id
    if body.kind == "profile":
        jobs.add("profile")
    elif body.kind == "icp":
        jobs.add("icp", _find("products", product)["name"], product_id=product)
    elif body.kind == "fetch":
        jobs.add("fetch", _find("prospects", prospect)["name"], prospect_id=prospect)
    elif body.kind == "pipeline":
        _find("products", product)
        if not db.get_result("icp", product):
            raise HTTPException(409, "Generate the ideal customer profile first.")
        ready = db.rows("SELECT * FROM prospects p WHERE opted_out = 0 AND EXISTS "
                        "(SELECT 1 FROM pages WHERE prospect_id = p.id)")
        if not ready:
            raise HTTPException(409, "No prospect has saved pages yet.")
        for p in ready:
            jobs.add_steps(product, p, jobs.STEPS[:-1])
        jobs.add("draft_top", product_id=product)
    elif body.kind == "all_steps" or body.kind in jobs.STEPS:
        _find("products", product)
        steps = jobs.STEPS if body.kind == "all_steps" else [body.kind]
        jobs.add_steps(product, _find("prospects", prospect), steps)
    else:
        raise HTTPException(422, f"Unknown job: {body.kind}")
    return {"ok": True, "waiting_for": brain.status()["problem"]}


@app.get("/api/jobs")
def get_jobs():
    return db.rows("SELECT * FROM jobs ORDER BY CASE status WHEN 'running' THEN 0 "
                   "WHEN 'queued' THEN 1 ELSE 2 END, CASE WHEN status = 'queued' THEN id END, "
                   "id DESC LIMIT 100")


@app.post("/api/jobs/clear")
def clear_queue():
    db.run("UPDATE jobs SET status = 'cancelled', finished_at = CURRENT_TIMESTAMP "
           "WHERE status = 'queued'")
    return {"ok": True}


@app.post("/api/jobs/{job_id}/retry")
def retry(job_id: int):
    job = _find("jobs", job_id)
    if job["status"] not in ("failed", "cancelled"):
        raise HTTPException(409, "That job isn't finished.")
    db.run("UPDATE jobs SET status = 'queued', error = '' WHERE id = ?", job_id)
    return {"ok": True}


# ── Replies ──

class Reply(BaseModel):
    body: str = Field(min_length=2, max_length=10_000)
    product_id: int | None = None
    prospect_id: int | None = None


@app.get("/api/replies")
def get_replies():
    out = db.rows("SELECT r.*, p.name AS prospect, d.name AS product FROM replies r "
                  "LEFT JOIN prospects p ON p.id = r.prospect_id "
                  "LEFT JOIN products d ON d.id = r.product_id ORDER BY r.id DESC")
    for r in out:
        r["result"] = json.loads(r["result"]) if r["result"] else None
    return {"replies": out, "intents": workflows.INTENTS}


@app.post("/api/replies")
def add_reply(body: Reply):
    prospect = _find("prospects", body.prospect_id) if body.prospect_id else None
    if body.product_id:
        _find("products", body.product_id)
    reply_id = db.insert("replies", body=body.body, product_id=body.product_id,
                         prospect_id=body.prospect_id,
                         sender=prospect["contact_name"] if prospect else "")
    if workflows.STOP.search(body.body):
        # Opting out can't wait for the model to come back.
        workflows.opt_out(_find("replies", reply_id))
    jobs.add("reply", prospect["name"] if prospect else "", reply_id=reply_id)
    return {"id": reply_id}


@app.post("/api/replies/classify")
def classify_replies():
    waiting = db.rows("SELECT r.id, p.name FROM replies r LEFT JOIN prospects p "
                      "ON p.id = r.prospect_id WHERE r.result IS NULL ORDER BY r.id")
    for r in waiting:
        jobs.add("reply", r["name"] or "", reply_id=r["id"])
    return {"queued": len(waiting)}


@app.post("/api/samples")
def load_samples():
    return samples.load()


@app.get("/")
def index():
    return FileResponse(WEB_DIR / "index.html")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
