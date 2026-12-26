"""The eight AI steps. Each one reads from SQLite, asks the local model, checks
the answer and saves it with the id of the inference that produced it.

Page text is quoted to the model as numbered evidence (E1, E2, ...). Claims
have to point at a number, so a made-up quote can't get into the database.
"""

import json
import re

from harvey import db
from harvey.llm import brain, embeddings
from harvey.research import site_signals
from harvey.research.extract import sentences
from harvey.sales import email_check, scoring, signals
from harvey.untrusted import UNTRUSTED_RULE, fence

MAX_EVIDENCE = 14
STR = {"type": "string"}


class NotReady(RuntimeError):
    """An earlier step hasn't been done yet."""


def _texts(low: int, high: int) -> dict:
    return {"type": "array", "items": STR, "minItems": low, "maxItems": high}


def _object(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields)}


# ── Loading what a step needs ──

def _company() -> dict:
    company = db.row("SELECT * FROM company WHERE id = 1")
    if not company:
        raise NotReady("Add your company first.")
    return company


def _get(table: str, row_id: int) -> dict:
    found = db.row(f"SELECT * FROM {table} WHERE id = ?", row_id)
    if not found:
        raise NotReady(f"That {table[:-1]} no longer exists.")
    return found


def _need(kind: str, what: str, product_id=None, prospect_id=None) -> dict:
    result = db.get_result(kind, product_id, prospect_id)
    if not result:
        raise NotReady(f"{what} first.")
    return result


def _product_text(p: dict, pricing: bool = True) -> str:
    lines = [f"Product: {p['name']}", f"What it does: {p['description']}"]
    if p["pricing"] and pricing:
        lines.append(f"Pricing: {p['pricing']}")
    if p["offer"]:
        lines.append(f"Offer for a first email: {p['offer']}")
    if p["notes"]:
        lines.append(f"Notes: {p['notes']}")
    return "\n".join(lines)


def _prospect_text(p: dict) -> str:
    return "\n".join([
        f"Company: {p['name']}", f"Industry: {p['industry'] or 'unknown'}",
        f"Employees: {p['employees'] or 'unknown'}", f"Location: {p['location'] or 'unknown'}",
        f"Contact: {p['contact_name'] or 'unknown'}, {p['contact_role'] or 'role unknown'}"])


def _evidence_text(evidence: list[dict]) -> str:
    return fence("\n".join(f"{e['id']}: {e['text']}" for e in evidence), "saved website pages")


# ── 1. Business profile ──

def business_profile() -> dict:
    company = _company()
    products = db.rows("SELECT * FROM products ORDER BY id")
    schema = _object(
        summary=STR, customers=STR, value_propositions=_texts(2, 5),
        proof_points=_texts(0, 5), differentiators=_texts(1, 4), tone=STR)
    data, call = brain.think(
        "business_profile",
        "You prepare sales teams. Use only what the notes say. If the notes give no "
        "proof (numbers, customers, results), leave proof_points empty.",
        f"Company: {company['name']}\nWebsite: {company['website']}\n\n"
        f"Company notes:\n{company['about']}\n\n"
        + "\n\n".join(_product_text(p) for p in products)
        + "\n\nTask: write the business profile. In the summary, what does the company do? Who "
          "are its customers and why do they buy? What does each product change for them? What "
          "proof do the notes give? What sets the company apart? In a few words, what tone "
          "should its emails have?",
        schema)
    db.save_result("profile", data, inference_id=call)
    return data


# ── 2. Ideal customer profile, one per product ──

def ideal_customer(product_id: int) -> dict:
    product = _get("products", product_id)
    _need("profile", "Generate the business profile")
    priority = {"type": "integer", "minimum": 0, "maximum": 3}
    schema = _object(
        summary=STR, industries=_texts(4, 6),
        min_employees={"type": "integer", "minimum": 1},
        max_employees={"type": "integer", "minimum": 1},
        buyer_roles=_texts(2, 5), pains=_texts(3, 5), disqualifiers=_texts(1, 4),
        signal_priority=_object(**{code: priority for code in signals.CATALOG}))
    data, call = brain.think(
        "ideal_customer",
        "You define ideal customer profiles for one product at a time. Be specific to this "
        "product. A profile that would fit any product is useless.",
        # The company-wide profile stays out of this prompt. With it, the model
        # gave every product the same customers.
        f"{_product_text(product)}\n\n"
        f"Signals:\n{signals.describe()}\n\n"
        f"Task: describe the best customers for {product['name']}.\n"
        "Which kinds of business should buy it, best first? Name them the way a directory would: "
        "\"primary school\" is useful, \"education\" is too broad.\n"
        "How many people do they employ in total? One busy shop or clinic often has 5 to 20, and "
        "one with several locations 50 or more.\n"
        "Whose decision is it? Give job titles.\n"
        "Which problems do they have today that it removes?\n"
        "What makes a business a bad fit?\n"
        "How much does each signal matter for this product, from 0 for irrelevant to 3 for strong?\n"
        "In the summary, say in two sentences who the ideal customer is and why they need it.",
        schema, max_tokens=900)
    if data["max_employees"] < data["min_employees"]:
        data["min_employees"], data["max_employees"] = data["max_employees"], data["min_employees"]
    db.save_result("icp", data, product_id=product_id, inference_id=call)
    return data


# ── 3. Prospect research, from saved pages only ──

def collect_evidence(product: dict, icp: dict, prospect_id: int) -> list[dict]:
    """The sentences from saved pages that matter most for this product."""
    pages = db.rows("SELECT * FROM pages WHERE prospect_id = ? ORDER BY id", prospect_id)
    if not pages:
        raise NotReady("No saved pages for this prospect. Read its website or paste some text first.")
    pool, seen = [], set()
    for page in pages:
        for text in sentences(page["text"]):
            if text.lower() not in seen:
                seen.add(text.lower())
                pool.append({"text": text, "url": page["url"]})
    query = f"{product['description']} {' '.join(icp['pains'])}"
    for item, score in zip(pool, embeddings.similarity(query, [p["text"] for p in pool])):
        # A sentence that already looks like a signal shouldn't lose its place
        # to one that merely uses the product's vocabulary.
        hit = signals.scan([{"id": "", "text": item["text"]}])
        item["rank"] = score + (0.25 if hit else 0)
    keep = {id(p) for p in sorted(pool, key=lambda p: -p["rank"])[:MAX_EVIDENCE]}
    evidence = [{"text": p["text"], "url": p["url"]} for p in pool if id(p) in keep]
    home = next((p for p in pages if p["html"]), None)
    if home:
        evidence += [{"text": fact, "url": home["url"]} for fact in site_signals.read(home["html"])]
    for number, item in enumerate(evidence, 1):
        item["id"] = f"E{number}"
    return evidence


def research(product_id: int, prospect_id: int) -> dict:
    product, prospect = _get("products", product_id), _get("prospects", prospect_id)
    icp = _need("icp", "Generate the ideal customer profile", product_id)
    evidence = collect_evidence(product, icp, prospect_id)
    ids = {"type": "string", "enum": [e["id"] for e in evidence]}
    schema = _object(
        overview=STR, how_they_work_today=STR,
        useful_facts={"type": "array", "minItems": 1, "maxItems": 5,
                      "items": _object(evidence_id=ids, why_it_matters=STR)},
        unknowns=_texts(0, 3))
    data, call = brain.think(
        "research",
        "You research companies for a salesperson. State only what the evidence shows. "
        "When something isn't there, list it under unknowns. " + UNTRUSTED_RULE,
        f"{_product_text(product)}\n\n{_prospect_text(prospect)}\n\n"
        f"Evidence:\n{_evidence_text(evidence)}\n\n"
        "Task: brief the salesperson.\n"
        "What does this company do? Two sentences.\n"
        f"How do they handle today what {product['name']} would do for them?\n"
        "Which facts matter most for this sale? Give the evidence id and why it matters.\n"
        "What is still unknown and worth asking?",
        schema)
    data["evidence"] = evidence
    db.save_result("research", data, product_id, prospect_id, call)
    return data


# ── 4. Buying signals ──

def buying_signals(product_id: int, prospect_id: int) -> dict:
    product, prospect = _get("products", product_id), _get("prospects", prospect_id)
    evidence = _need("research", "Research this prospect", product_id, prospect_id)["evidence"]
    schema = _object(signals={"type": "array", "maxItems": 8, "items": _object(
        evidence_id={"type": "string", "enum": [e["id"] for e in evidence]},
        reason=STR, type={"type": "string", "enum": list(signals.CATALOG)},
        strength={"type": "integer", "minimum": 1, "maximum": 3})})
    data, call = brain.think(
        "buying_signals",
        "You classify buying signals. A signal is something happening now that makes a purchase "
        "more or less likely. An ordinary description of the business is not a signal. "
        "An empty list is a good answer when nothing is happening. " + UNTRUSTED_RULE,
        f"{_product_text(product)}\n\n{_prospect_text(prospect)}\n\n"
        f"Signal types:\n{signals.describe()}\n\nEvidence:\n{_evidence_text(evidence)}\n\n"
        "Task: for each piece of evidence that is a signal, give its id, a one-sentence reason tied to "
        "our product, the type, and a strength: 1 weak hint, 2 clear, 3 clear and urgent. "
        "Use each evidence id at most once.",
        schema)
    texts = {e["id"]: e for e in evidence}
    merged = {}
    for s in data["signals"]:
        merged.setdefault((s["type"], s["evidence_id"]), {**s, "found_by": "model"})
    # Keep a rule's match only where the model said nothing about that sentence.
    read_by_model = {s["evidence_id"] for s in data["signals"]}
    for s in signals.scan(evidence):
        if s["evidence_id"] not in read_by_model:
            merged.setdefault((s["type"], s["evidence_id"]), s)
    result = {"signals": [{**s, "quote": texts[s["evidence_id"]]["text"],
                           "url": texts[s["evidence_id"]]["url"]} for s in merged.values()]}
    db.save_result("signals", result, product_id, prospect_id, call)
    return result


def _signal_lines(found: dict) -> str:
    # The quotes are website text, so they are fenced like the rest of it.
    lines = [f"- {signals.LABELS[s['type']]} (strength {s['strength']}): \"{s['quote']}\""
             for s in found["signals"]]
    return fence("\n".join(lines) or "none found", "signals")


# ── 5. Problem statement ──

def problem_statement(product_id: int, prospect_id: int) -> dict:
    product, prospect = _get("products", product_id), _get("prospects", prospect_id)
    found = _need("research", "Research this prospect", product_id, prospect_id)
    sig = _need("signals", "Classify the buying signals", product_id, prospect_id)
    icp = _need("icp", "Generate the ideal customer profile", product_id)
    schema = _object(
        evidence_ids={"type": "array", "minItems": 1, "maxItems": 4, "items": {
            "type": "string", "enum": [e["id"] for e in found["evidence"]]}},
        problem=STR, consequence=STR, how_we_help=STR,
        confidence={"type": "string", "enum": ["low", "medium", "high"]})
    data, call = brain.think(
        "problem_statement",
        "You write problem statements for sales calls: specific to one company and honest about "
        "how sure you are. Never invent numbers. " + UNTRUSTED_RULE,
        f"{_product_text(product)}\nProblems it solves: {'; '.join(icp['pains'])}\n\n"
        f"{_prospect_text(prospect)}\n\nEvidence:\n{_evidence_text(found['evidence'])}\n\n"
        f"Signals:\n{_signal_lines(sig)}\n\n"
        "Task: write the problem statement, one sentence for each answer.\n"
        "Which evidence points to a problem our product solves?\n"
        f"What problem does {prospect['name']} most likely have?\n"
        "What does that cost them?\n"
        f"How does {product['name']} help? Use only what its description says.\n"
        "How confident are you? High only if they say it themselves. Low if you are guessing or "
        "the product isn't a fit.",
        schema)
    db.save_result("problem", data, product_id, prospect_id, call)
    return data


# ── 6. Score ──

def score(product_id: int, prospect_id: int, use_model: bool = True) -> dict:
    """Rules give up to 75 points and the model's judgement up to 25. Without
    the model the rules are scaled to 100 and the score is marked provisional."""
    product, prospect = _get("products", product_id), _get("prospects", prospect_id)
    icp = _need("icp", "Generate the ideal customer profile", product_id)
    found = db.get_result("research", product_id, prospect_id)
    sig = db.get_result("signals", product_id, prospect_id)
    if not sig:
        evidence = (found or {}).get("evidence") or collect_evidence(product, icp, prospect_id)
        sig = {"signals": signals.scan(evidence)}
    judgement, call = None, None
    if use_model:
        found = found or _need("research", "Research this prospect", product_id, prospect_id)
        problem = _need("problem", "Write the problem statement", product_id, prospect_id)
        judgement, call = brain.think(
            "prospect_score",
            "You decide which prospects are worth a salesperson's time. Be strict: most companies "
            "are not a fit. " + UNTRUSTED_RULE,
            f"{_product_text(product)}\nIdeal customer: {icp['summary']}\n"
            f"Bad fit when: {'; '.join(icp['disqualifiers'])}\n\n{_prospect_text(prospect)}\n"
            f"Evidence:\n{_evidence_text(found['evidence'])}\n"
            f"Likely problem: {problem['problem']} (confidence {problem['confidence']})\n"
            f"Signals:\n{_signal_lines(sig)}\n\n"
            f"Task: judge {prospect['name']} in one short sentence each. What is the best reason "
            "to contact them? What in the evidence speaks against it? "
            "If something isn't stated, say it is unknown instead of assuming it. Then how good is the fit, from 0 "
            "(no use for the product) through 5 (possible) to 10 (ideal and needs it now)?",
            _object(for_them=STR, against=STR,
                    fit={"type": "integer", "minimum": 0, "maximum": 10}), max_tokens=300)
    data = scoring.combine(icp, prospect, sig["signals"], judgement)
    db.save_result("score", data, product_id, prospect_id, call)
    return data


# ── 7. Email ──

def email(product_id: int, prospect_id: int) -> dict:
    product, prospect = _get("products", product_id), _get("prospects", prospect_id)
    if prospect["opted_out"]:
        raise NotReady(f"{prospect['name']} asked not to be contacted, so Harvey won't write to them.")
    company = _company()
    profile = _need("profile", "Generate the business profile")
    found = _need("research", "Research this prospect", product_id, prospect_id)
    problem = _need("problem", "Write the problem statement", product_id, prospect_id)
    texts = {e["id"]: e["text"] for e in found["evidence"]}
    facts = "\n".join(f"- {texts[i]}" for i in dict.fromkeys(problem["evidence_ids"]))
    first_name = (prospect["contact_name"].split() or [""])[0]
    system = (
        "You write short cold emails that sound like one busy person writing to another.\n"
        "Order: greeting, one specific thing you saw on their website, what it probably costs "
        "them, what we do in a few words, then the offer as one yes or no question.\n"
        "50 to 90 words. Plain words. No hype, no flattery, no exclamation marks, no dashes "
        "between words, no links, no placeholders in brackets, no sign-off.\n"
        "Every claim about them comes from the facts. Every claim about us comes from the product "
        "text. Never invent numbers, customers or results. The cost to them is your guess, so word "
        "it as one, once. Name the product.\n"
        "Subject: 2 to 6 words, lowercase, about their situation.\n" + UNTRUSTED_RULE)
    # No price in a first email. Given one, the model passed it off as the
    # prospect's losses.
    about_product = _product_text(product, pricing=False)
    prompt = (
        f"From: {company['sender_name']}, {company['sender_role']} at {company['name']}\n"
        f"Our tone: {profile['tone']}\n{about_product}\n\n{_prospect_text(prospect)}\n\n"
        f"Facts from their website:\n{fence(facts, 'website')}\n"
        f"Likely problem: {problem['problem']}\nWhat it costs them: {problem['consequence']}\n"
        f"How we help: {problem['how_we_help']}\n\n")
    task = f"Task: write the email. Start with \"Hi {first_name or 'there'},\"."
    allowed = " ".join([facts, about_product, _prospect_text(prospect), company["about"]])
    schema = _object(subject=STR, body=STR)
    drafts = []
    ask = prompt + task
    for _ in range(2):
        data, call = brain.think("email", system, ask, schema, temperature=0.5, max_tokens=400)
        data = email_check.tidy(data)
        data["issues"] = email_check.problems(data, prospect, allowed)
        drafts.append((data, call))
        if not data["issues"]:
            break
        ask = (f"{prompt}Your last draft:\nSubject: {data['subject']}\n{data['body']}\n\n{task} "
               "Fix these problems with the last draft: " + "; ".join(data["issues"]))
    data, call = min(drafts, key=lambda d: len(d[0]["issues"]))
    sign_off = company["sender_name"] or company["name"]
    data["body"] = f"{data['body']}\n\n{sign_off}\n{company['name']}"
    data["attempts"] = len(drafts)
    db.save_result("email", data, product_id, prospect_id, call)
    return data


# ── 8. Replies ──

INTENTS = {
    "interested": "wants to know more or says yes to the offer",
    "meeting_request": "asks for or proposes a call or a time",
    "question": "asks something before deciding",
    "objection": "pushes back (price, trust, already has something) but keeps talking",
    "not_now": "might be open later",
    "referral": "points to another person",
    "not_interested": "a clear no",
    "unsubscribe": "asks not to be contacted again",
    "out_of_office": "an automatic away message",
}
STOP = re.compile(r"\b(unsubscribe|remove (?:me|us)|take (?:me|us) off|stop (?:emailing|contacting|"
                  r"sending|writing)|do ?n[o']?t (?:email|contact|write to) (?:me|us)|"
                  r"no more emails?|opt(?:ing)? out)\b", re.I)


def classify_reply(reply_id: int) -> dict:
    reply = _get("replies", reply_id)
    product = _get("products", reply["product_id"]) if reply["product_id"] else None
    sent = (db.get_result("email", reply["product_id"], reply["prospect_id"])
            if reply["prospect_id"] else None)
    schema = _object(
        summary=STR, intent={"type": "string", "enum": list(INTENTS)},
        sentiment={"type": "string", "enum": ["positive", "neutral", "negative"]},
        objection={"type": "string", "enum": ["none", "price", "timing", "authority",
                                              "has_solution", "trust", "other"]},
        next_step=STR, suggested_reply=STR)
    intents = "\n".join(f"- {name}: {meaning}" for name, meaning in INTENTS.items())
    data, call = brain.think(
        "reply_classification",
        "You sort replies to sales emails and draft answers. Pick the intent that decides what "
        "happens next. " + UNTRUSTED_RULE + "\n\n" + brain.skill("objection_handling", "Core Framework"),
        (_product_text(product) + "\n\n" if product else "")
        + (f"Our email:\n{sent['body']}\n\n" if sent else "")
        + f"Their reply:\n{fence(reply['body'], 'reply')}\n\nIntents:\n{intents}\n\n"
        "Task: sort this reply. What are they saying, in one sentence? Which intent fits best? "
        "What should the salesperson do next? Suggest an answer under 60 words that takes its "
        "facts only from the product text. Leave the answer empty for unsubscribe, "
        "not_interested and out_of_office.",
        schema)
    data["decided_by"] = "model"
    if STOP.search(reply["body"]) and data["intent"] != "unsubscribe":
        # Missing an opt-out is the one mistake that isn't acceptable here.
        data.update(intent="unsubscribe", decided_by="opt-out rule", model_said=data["intent"])
    if data["intent"] in ("unsubscribe", "not_interested", "out_of_office"):
        data["suggested_reply"] = ""
    if data["intent"] == "unsubscribe":
        data["next_step"] = "Don't contact them again."
    db.run("UPDATE replies SET result = ?, inference_id = ? WHERE id = ?",
           json.dumps(data, ensure_ascii=False), call, reply_id)
    if data["intent"] == "unsubscribe":
        opt_out(reply)
    return data


def opt_out(reply: dict) -> bool:
    if not reply["prospect_id"]:
        return False
    db.run("UPDATE prospects SET opted_out = 1 WHERE id = ?", reply["prospect_id"])
    return True
