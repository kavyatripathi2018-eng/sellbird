"""The work queue.

One worker thread runs jobs in order, because a laptop can only run one model
at a time. Jobs are rows in SQLite, so they survive a restart. When Ollama is
down, jobs that need it stay queued and the ones that don't still run.
"""

import json
import logging
import threading

from harvey import db, netguard
from harvey.llm import brain
from harvey.llm.ollama import OllamaUnavailable
from harvey.research import website
from harvey.sales import workflows

log = logging.getLogger("harvey.jobs")
CHECK_SECONDS = 5

STEPS = ("research", "signals", "problem", "score", "email")
LABELS = {
    "profile": "Business profile", "icp": "Ideal customer profile", "research": "Research",
    "signals": "Buying signals", "problem": "Problem statement", "score": "Score",
    "email": "Email", "reply": "Classify reply", "fetch": "Read website",
    "draft_top": "Write emails for the best prospects",
}


def draft_top(product_id: int, limit: int = 3) -> None:
    """Queue emails for the best-scored prospects that aren't a poor fit."""
    ranked = []
    for p in db.rows("SELECT id, name FROM prospects WHERE opted_out = 0"):
        result = db.get_result("score", product_id, p["id"])
        if result and result["tier"] != "low":
            ranked.append((result["total"], p))
    for _, p in sorted(ranked, key=lambda r: -r[0])[:limit]:
        add("email", p["name"], product_id=product_id, prospect_id=p["id"])


ACTIONS = {
    "profile": workflows.business_profile, "icp": workflows.ideal_customer,
    "research": workflows.research, "signals": workflows.buying_signals,
    "problem": workflows.problem_statement, "score": workflows.score,
    "email": workflows.email, "reply": workflows.classify_reply,
    "fetch": website.fetch, "draft_top": draft_top,
}
NO_MODEL = ("fetch", "draft_top")


def add(kind: str, about: str = "", **args) -> int:
    """Queue a job, or return the one already waiting to do the same thing."""
    packed = json.dumps(args, sort_keys=True)
    same = db.row("SELECT id FROM jobs WHERE kind = ? AND args = ? AND status = 'queued'",
                  kind, packed)
    if same:
        return same["id"]
    label = LABELS[kind] + (f": {about}" if about else "")
    job = db.insert("jobs", kind=kind, args=packed, label=label)
    _wake.set()
    return job


def add_steps(product_id: int, prospect: dict, steps=STEPS) -> None:
    for step in steps:
        add(step, prospect["name"], product_id=product_id, prospect_id=prospect["id"])


def _next(model_ready: bool) -> dict | None:
    if model_ready:
        return db.row("SELECT * FROM jobs WHERE status = 'queued' ORDER BY id LIMIT 1")
    marks = ", ".join("?" for _ in NO_MODEL)
    # draft_top depends on scores that may still be waiting for the model.
    return db.row(f"SELECT * FROM jobs j WHERE status = 'queued' AND kind IN ({marks}) "
                  "AND (kind != 'draft_top' OR NOT EXISTS (SELECT 1 FROM jobs e "
                  "WHERE e.status = 'queued' AND e.id < j.id)) ORDER BY id LIMIT 1", *NO_MODEL)


def _run(job: dict) -> None:
    db.run("UPDATE jobs SET status = 'running', started_at = CURRENT_TIMESTAMP, error = '' "
           "WHERE id = ?", job["id"])
    status, error = "done", ""
    try:
        ACTIONS[job["kind"]](**json.loads(job["args"]))
    except OllamaUnavailable as e:
        log.warning("job %s goes back in the queue: %s", job["id"], e)
        db.run("UPDATE jobs SET status = 'queued', started_at = NULL, error = ? WHERE id = ?",
               str(e), job["id"])
        return
    except (workflows.NotReady, website.ResearchError, netguard.OfflineError,
            RuntimeError, ValueError) as e:
        status, error = "failed", str(e)
    except Exception as e:      # a bug in one job must not stop the queue
        log.exception("job %s crashed", job["id"])
        status, error = "failed", f"{type(e).__name__}: {e}"
    if error:
        log.warning("job %s (%s) failed: %s", job["id"], job["label"], error)
    db.run("UPDATE jobs SET status = ?, error = ?, finished_at = CURRENT_TIMESTAMP WHERE id = ?",
           status, error, job["id"])


def run_pending() -> int:
    """Run whatever can run now. Returns how many jobs were attempted."""
    count = 0
    while not _stop.is_set():
        if not db.row("SELECT 1 FROM jobs WHERE status = 'queued'"):
            break
        job = _next(brain.status()["ready"])
        if not job:
            break
        _run(job)
        count += 1
    return count


_wake, _stop = threading.Event(), threading.Event()
_thread: threading.Thread | None = None


def _loop() -> None:
    while not _stop.is_set():
        try:
            run_pending()
        except Exception:
            log.exception("the worker hit an error and will try again")
        _wake.wait(CHECK_SECONDS)
        _wake.clear()


def start() -> None:
    global _thread
    db.run("UPDATE jobs SET status = 'queued' WHERE status = 'running'")
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="harvey-worker", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
    _wake.set()
