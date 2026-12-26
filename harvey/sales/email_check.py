"""Checks on a drafted email that don't need a model."""

import re

STOCK_PHRASES = (
    "hope this finds you", "hope you're doing well", "hope this email", "reaching out",
    "just wanted to", "touch base", "circle back", "quick question", "game changer",
    "game-changer", "cutting-edge", "revolutionize", "seamless", "leverage", "unlock",
    "elevate", "streamline", "take your business", "in today's", "i was impressed", "synergy",
)
MIN_WORDS, MAX_WORDS = 35, 120


def tidy(draft: dict) -> dict:
    """Fix the small things that aren't worth a second model call."""
    subject = re.sub(r"^\s*subject:\s*", "", draft["subject"], flags=re.I).strip().strip('"')
    body = draft["body"].replace("\\n", "\n").strip()
    body = re.sub(r"\s*[—–]\s*", ", ", body)
    body = re.sub(r"\n(?:best|regards|best regards|kind regards|thanks|thank you|sincerely|cheers)"
                  r"[,.]?\s*(?:\n.*)?$", "", body, flags=re.I | re.S).strip()
    # Small models like to hand back one block. Put the greeting on its own line.
    body = re.sub(r"^((?:hi|hello|dear)\b[^,\n]{0,40},)[ \n]+", r"\1\n\n", body, flags=re.I)
    return {"subject": subject, "body": body}


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", text)}


def problems(draft: dict, prospect: dict, allowed: str) -> list[str]:
    """What's wrong with a draft, in words the model can act on."""
    body, subject = draft["body"], draft["subject"]
    low = f"{subject} {body}".lower()
    words = len(body.split())
    found = []
    if words < MIN_WORDS:
        found.append(f"too short ({words} words)")
    if words > MAX_WORDS:
        found.append(f"too long ({words} words, keep it under 90)")
    if not subject or len(subject.split()) > 9:
        found.append("the subject should be 2 to 6 words")
    if re.search(r"\[[^\]]+\]|\{\{?|<[a-z_ ]+>", body, re.I):
        found.append("it has an unfilled placeholder")
    if re.search(r"https?://|www\.", low):
        found.append("it has a link")
    if "!" in body:
        found.append("no exclamation marks")
    if body.count("?") != 1:
        found.append("end with exactly one question")
    used = [p for p in STOCK_PHRASES if p in low]
    if used:
        found.append("remove stock phrases: " + ", ".join(used))
    invented = _numbers(body) - _numbers(allowed)
    if invented:
        found.append("numbers not in the facts: " + ", ".join(sorted(invented)))
    name = prospect["name"].split()[0].lower()
    if name not in low and prospect["contact_name"].split()[:1] \
            and prospect["contact_name"].split()[0].lower() not in low:
        found.append("mention the company or the person by name")
    return found
