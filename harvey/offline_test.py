"""The offline acceptance test: all eight AI steps with outside connections blocked.

It uses its own empty database, so nothing left over from an earlier run can
make it pass. It also checks whether the internet is really off and says so in
the report, since blocking this process is weaker than pulling the plug.
"""

import json
import os
import socket
import tempfile
import time
from pathlib import Path

from harvey import db, hardware, netguard, samples
from harvey.config import load_settings
from harvey.llm import brain
from harvey.paths import ROOT
from harvey.sales import workflows


def internet_is_up() -> bool:
    """Checked before the block goes on. Sends no data."""
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout=2).close()
            return True
        except OSError:
            continue
    return False


def blocked() -> bool:
    """Prove the guard works by trying to look up a name."""
    try:
        socket.getaddrinfo("example.com", 443)
    except netguard.OfflineError:
        return True
    except OSError:
        return False
    return False


def main(product_name: str = "FrontDesk", out: str = "") -> int:
    folder = Path(out) if out else ROOT / "evidence"
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        os.environ["HARVEY_HOME"] = home
        db.init()
        return _run(product_name, folder)


def _run(product_name: str, folder: Path) -> int:
    online = internet_is_up()
    netguard.install()
    netguard.set_offline(True)
    guard_ok = blocked()
    netguard.clear()

    status = brain.status()
    print(f"Internet: {'connected, blocked for this process' if online else 'disconnected'}")
    print(f"Model:    {status['model']} at {load_settings().ollama_url}")
    if not status["ready"]:
        print(f"Cannot start: {status['problem']}")
        return 1

    samples.load()
    product = db.row("SELECT * FROM products WHERE name = ?", product_name)
    if not product:
        print(f"No sample product called {product_name}")
        return 1
    # One good fit and one bad one, so the ranking has something to get right.
    good_name = "Brightsmile" if product_name == "FrontDesk" else "Kesar"
    good, bad = (db.row("SELECT * FROM prospects WHERE name LIKE ?", f"{n}%")
                 for n in (good_name, "Harbour"))
    pid, steps = product["id"], []

    def step(name, action):
        print(f"  {name} ... ", end="", flush=True)
        started = time.perf_counter()
        try:
            result, error = action(), ""
        except Exception as e:      # report the failure, then try the rest
            result, error = None, f"{type(e).__name__}: {e}"
        seconds = round(time.perf_counter() - started, 1)
        steps.append({"step": name, "ok": not error, "seconds": seconds, "error": error,
                      "output": result})
        print(f"ok, {seconds}s" if not error else f"FAILED: {error}")

    def both(action):
        return {p["name"]: action(pid, p["id"]) for p in (good, bad)}

    def replies():
        rows = db.rows("SELECT * FROM replies ORDER BY id")
        checked = [{"reply": r["body"], "expected": r["expected"],
                    "got": workflows.classify_reply(r["id"])["intent"]} for r in rows]
        return {"correct": sum(c["expected"] == c["got"] for c in checked),
                "of": len(checked), "replies": checked}

    step("1. Business profile", workflows.business_profile)
    step("2. Product-specific ICP", lambda: workflows.ideal_customer(pid))
    step("3. Prospect research from saved pages", lambda: both(workflows.research))
    step("4. Buying-signal classification", lambda: both(workflows.buying_signals))
    step("5. Problem statements", lambda: both(workflows.problem_statement))
    step("6. Personalised email", lambda: workflows.email(pid, good["id"]))
    step("7. Prospect scoring", lambda: both(workflows.score))
    step("8. Reply classification", replies)

    calls = db.rows("SELECT id, task, model, endpoint, status, prompt_tokens, output_tokens, "
                    "seconds, tokens_per_second, offline, created_at FROM inferences ORDER BY id")
    outside = netguard.events()
    passed = all(s["ok"] for s in steps) and guard_ok and not outside
    report = {
        "passed": passed, "ran_at": time.strftime("%Y-%m-%d %H:%M"),
        "internet_at_start": "connected (blocked in process)" if online else "disconnected",
        "block_verified": guard_ok, "outside_connections": outside, "product": product_name,
        "model": status["model"], "hardware": hardware.detect(), "steps": steps,
        "inference_log": calls,
    }
    name = f"offline-test-{product_name.lower()}"
    (folder / f"{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False),
                                         encoding="utf-8")
    print(f"\n{'PASSED' if passed else 'FAILED'}: {sum(s['ok'] for s in steps)} of 8 steps, "
          f"{len(calls)} local model calls, {len(outside)} outside connections")
    scores = next(s["output"] for s in steps if s["step"].startswith("7"))
    if scores:
        print("Scores:   " + ", ".join(f"{n} {s['total']}" for n, s in scores.items()))
    sorted_replies = steps[-1]["output"]
    if sorted_replies:
        print(f"Replies:  {sorted_replies['correct']} of {sorted_replies['of']} match their label")
    print(f"Report:   {folder / (name + '.json')}")
    return 0 if passed else 1
