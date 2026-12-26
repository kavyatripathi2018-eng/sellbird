"""Loads the demo company, prospects, saved pages and sample replies.

Only inputs are loaded. Profiles, scores and emails are never shipped,
they have to be generated on this machine.
"""

import json

from harvey import db
from harvey.paths import SAMPLES_DIR
from harvey.research.website import save_page


def load() -> dict:
    demo = json.loads((SAMPLES_DIR / "demo.json").read_text(encoding="utf-8"))
    c = demo["company"]
    db.run("INSERT INTO company (id, name, website, sender_name, sender_role, about) "
           "VALUES (1, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING",
           c["name"], c["website"], c["sender_name"], c["sender_role"], c["about"])
    for p in demo["products"]:
        db.run("INSERT OR IGNORE INTO products (name, description, pricing, offer, notes) "
               "VALUES (?, ?, ?, ?, ?)",
               p["name"], p["description"], p["pricing"], p["offer"], p["notes"])
    products = {p["name"]: p["id"] for p in db.rows("SELECT id, name FROM products")}
    ids = {}
    for p in demo["prospects"]:
        db.run("INSERT OR IGNORE INTO prospects (name, website, industry, employees, location, "
               "contact_name, contact_role, contact_email, source) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'sample')",
               p["name"], p["website"], p["industry"], p["employees"], p["location"],
               p["contact_name"], p["contact_role"], f"contact@{p['slug']}.example")
        ids[p["slug"]] = db.row("SELECT id FROM prospects WHERE name = ? AND website = ?",
                                p["name"], p["website"])["id"]
        for page in p["pages"]:
            html = (SAMPLES_DIR / "sites" / p["slug"] / f"{page}.html").read_text(encoding="utf-8")
            save_page(ids[p["slug"]], f"{p['website']}/{'' if page == 'index' else page}",
                      html, "sample")
    if not db.row("SELECT 1 FROM replies WHERE source = 'sample'"):
        names = {r["id"]: r["contact_name"] for r in db.rows("SELECT id, contact_name FROM prospects")}
        for r in demo["replies"]:
            prospect = ids[r["prospect"]]
            db.insert("replies", product_id=products[r["product"]], prospect_id=prospect,
                      sender=names[prospect], body=r["body"], expected=r["expected"],
                      source="sample")
    return {"products": len(demo["products"]), "prospects": len(ids),
            "replies": len(demo["replies"])}
