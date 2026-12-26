import pytest

from harvey import db, jobs, netguard, samples
from harvey.llm import brain, embeddings


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Each test gets its own empty database and no saved settings."""
    monkeypatch.setenv("HARVEY_HOME", str(tmp_path))
    for name in ("OLLAMA_URL", "HARVEY_MODEL", "HARVEY_OFFLINE"):
        monkeypatch.delenv(name, raising=False)
    db.init()
    jobs._stop.clear()
    yield tmp_path
    netguard.set_offline(False)
    netguard.clear()


@pytest.fixture
def demo():
    samples.load()
    return {"product": db.row("SELECT * FROM products WHERE name = 'FrontDesk'"),
            "prospect": db.row("SELECT * FROM prospects WHERE name LIKE 'Brightsmile%'")}


@pytest.fixture
def no_embeddings(monkeypatch):
    """Word overlap instead of the real model, to keep unit tests quick."""
    def overlap(query, texts):
        words = set(query.lower().split())
        return [len(words & set(t.lower().split())) / max(1, len(t.split())) for t in texts]
    monkeypatch.setattr(embeddings, "similarity", overlap)


@pytest.fixture
def fake_model(monkeypatch):
    """Stands in for brain.think. Queue answers per task; prompts are kept."""
    class Fake:
        def __init__(self):
            self.answers, self.prompts = {}, []

        def think(self, task, system, prompt, schema, **options):
            self.prompts.append((task, prompt))
            answer = self.answers[task]
            return (answer.pop(0) if isinstance(answer, list) else dict(answer)), None
    fake = Fake()
    monkeypatch.setattr(brain, "think", fake.think)
    return fake


ICP = {
    "summary": "Independent clinics", "industries": ["Dental clinic", "Physiotherapy clinic"],
    "min_employees": 5, "max_employees": 50, "buyer_roles": ["Practice owner"],
    "pains": ["phone lines are busy", "missed appointments"], "disqualifiers": ["hospitals"],
    "signal_priority": {"HIRING": 3, "EXPANSION": 3, "MANUAL_WORK": 3, "PAIN": 3,
                        "ALREADY_SOLVED": 3},
}
