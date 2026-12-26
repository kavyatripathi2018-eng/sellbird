"""The buying signals Harvey looks for.

The patterns are a fast first pass that works without a model. The model then
reads the same evidence and usually finds more, with a reason for each.
"""

import re

# code: (label, what it means, positive?, pattern or None)
CATALOG = {
    "HIRING": ("Hiring", "open roles, or recruiting for a team", True,
               r"\b(we(?:'re| are) hiring|now hiring|join our team|vacanc(?:y|ies)|"
               r"looking for an? (?:experienced |full-time |part-time )?\w+ (?:to|who)|apply (?:now|by))\b"),
    "EXPANSION": ("Expansion", "new branch, new market, bigger premises, more volume", True,
                  r"\b(opening (?:a|our|its) (?:new|second|third|fourth)|(?:second|third|fourth|new) "
                  r"(?:branch|location|clinic|store|warehouse|site)|expand(?:ing|ed) (?:to|into))\b"),
    "FUNDING": ("New money", "raised a round, grant or investment", True,
                r"\b(raised|seed round|series [a-d]\b|investment from|secured .{0,20}funding)"),
    "LEADERSHIP": ("New leadership", "a new owner, manager or head of a function", True,
                   r"\b(new (?:ceo|coo|cto|owner|practice manager|head of \w+|operations manager)|"
                   r"appointed|joins? (?:us )?as)\b"),
    "PAIN": ("Problem stated", "they describe a problem, complaint or apology themselves", True,
             r"\b(sorry for|apologi[sz]e|long(?:er)? wait|out of stock|sold out|back ?order|"
             r"struggl\w+|delays?|unable to (?:answer|take))\b"),
    "MANUAL_WORK": ("Manual process", "work done by phone, paper or spreadsheet", True,
                    r"\b(call (?:us )?to (?:book|order|schedule)|by (?:phone|hand)|spreadsheets?|"
                    r"paper forms?|manually|leave a (?:message|voicemail))\b"),
    "TOOL_CHANGE": ("Looking at tools", "choosing, replacing or connecting software", True,
                    r"\b(new (?:system|software|platform)|migrat\w+|replacing our|digital transformation)\b"),
    "DEADLINE": ("Deadline", "a season, event or rule with a date on it", True,
                 r"\b(before (?:the )?(?:peak|holiday|festive|summer|winter)|by (?:january|february|march|"
                 r"april|may|june|july|august|september|october|november|december)|compliance deadline)\b"),
    "AD_SPEND": ("Paying for leads", "running ads, so demand already costs them money", True,
                 r"(google ads conversion tag|meta advertising pixel)"),
    "ALREADY_SOLVED": ("Already solved", "they recently bought or are happy with a rival tool", False,
                       r"\b(recently (?:launched|switched to|rolled out)|powered by|"
                       r"includes an online booking link)\b"),
    "COST_CUTTING": ("Cutting costs", "layoffs, budget freeze or shrinking", False,
                     r"\b(layoffs?|redundanc\w+|hiring freeze|budget freeze|downsiz\w+)\b"),
    "CLOSING": ("Closing down", "shutting, being sold or no longer trading", False,
                r"\b(closing (?:down|our doors)|ceas\w+ trading|permanently closed|retiring after)\b"),
}

LABELS = {code: entry[0] for code, entry in CATALOG.items()}


def is_positive(code: str) -> bool:
    return CATALOG[code][2]


def describe() -> str:
    return "\n".join(f"- {code}: {meaning}" + ("" if positive else " (a reason NOT to buy)")
                     for code, (_, meaning, positive, _) in CATALOG.items())


def scan(evidence: list[dict]) -> list[dict]:
    """Pattern matches over evidence [{id, text}], one per signal and sentence."""
    found = []
    for item in evidence:
        for code, (_, _, _, pattern) in CATALOG.items():
            if pattern and re.search(pattern, item["text"], re.I):
                found.append({"type": code, "evidence_id": item["id"], "strength": 1,
                              "reason": "matched a keyword pattern", "found_by": "rule"})
    return found
