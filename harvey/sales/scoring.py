"""Turns the ICP, the signals and the model's judgement into one number.

    industry 20 + size 10 + contact 10 + signals 35 + model 25 = 100

Every part is stored next to the total, so a rank can always be explained.
"""

from harvey.llm import embeddings
from harvey.sales.signals import LABELS, is_positive

FULL_SIGNAL_POINTS = 18     # e.g. two strong signals (3 x 3) the product cares about
RULE_MAX = 75


def _closeness(value: str, options: list[str]) -> tuple[float, str]:
    """0..1 for how near `value` is to its closest option, by meaning."""
    if not value or not options:
        return 0.0, ""
    scores = embeddings.similarity(value, options)
    best = max(range(len(options)), key=scores.__getitem__)
    # MiniLM puts unrelated phrases around 0.2 and near-synonyms above 0.65.
    return min(1.0, max(0.0, (scores[best] - 0.2) / 0.45)), options[best]


def _size(employees: int | None, low: int, high: int) -> tuple[int, str]:
    if not employees:
        return 4, "size unknown"
    if low <= employees <= high:
        return 10, f"{employees} people, inside {low} to {high}"
    if low * 0.5 <= employees <= high * 1.5:
        return 5, f"{employees} people, just outside {low} to {high}"
    return 0, f"{employees} people, outside {low} to {high}"


def _signals(found: list[dict], priority: dict, industry: float = 1.0) -> tuple[int, str]:
    # Three sentences about the same hire are one signal: keep the strongest.
    best: dict[str, int] = {}
    for s in found:
        best[s["type"]] = max(best.get(s["type"], 0), s["strength"])
    # A shop that is closing is a bad prospect whatever weight the ICP gave it.
    points = sum(strength * priority.get(code, 1) if is_positive(code)
                 else strength * max(2, priority.get(code, 2)) * -1.5
                 for code, strength in best.items())
    scaled = max(-20, min(35, points * 35 / FULL_SIGNAL_POINTS))
    if scaled > 0:
        # A dentist who is hiring isn't a lead for stock software.
        scaled *= 0.4 + 0.6 * industry
    scaled = round(scaled)
    counted = [LABELS[c] for c in best if priority.get(c, 1) or not is_positive(c)]
    return scaled, ", ".join(counted) or "none that matter for this product"


def tier(total: int) -> str:
    return "hot" if total >= 65 else "warm" if total >= 45 else "low"


def combine(icp: dict, prospect: dict, found: list[dict], judgement: dict | None) -> dict:
    industry, match = _closeness(prospect["industry"], icp["industries"])
    role, role_match = _closeness(prospect["contact_role"], icp["buyer_roles"])
    size, size_note = _size(prospect["employees"], icp["min_employees"], icp["max_employees"])
    signal_points, signal_note = _signals(found, icp["signal_priority"], industry)
    parts = [
        {"name": "Industry", "points": round(industry * 20), "max": 20,
         "note": f"closest to \"{match}\"" if match else "industry unknown"},
        {"name": "Company size", "points": size, "max": 10, "note": size_note},
        {"name": "Contact", "points": round(role * 10), "max": 10,
         "note": f"closest to \"{role_match}\"" if role_match else "no contact role"},
        {"name": "Buying signals", "points": signal_points, "max": 35, "note": signal_note},
    ]
    total = sum(p["points"] for p in parts)
    if judgement:
        parts.append({"name": "Model's judgement", "points": round(judgement["fit"] * 2.5),
                      "max": 25, "note": judgement["for_them"]})
        total += parts[-1]["points"]
    else:
        total = round(total * 100 / RULE_MAX)
    total = max(0, min(100, total))
    return {"total": total, "tier": tier(total), "parts": parts, "provisional": not judgement,
            "against": judgement["against"] if judgement else ""}
