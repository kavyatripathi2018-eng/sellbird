import pytest
from fastapi.testclient import TestClient

from harvey import db, jobs, netguard, server
from harvey.llm import brain
from harvey.llm.ollama import OllamaUnavailable
from harvey.research import public_http, website
from tests.conftest import ICP

UP = {"ready": True, "running": True, "model": "m", "installed": [], "problem": ""}
DOWN = {**UP, "ready": False, "running": False, "problem": "Ollama is not reachable"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(jobs, "start", lambda: None)
    monkeypatch.setattr(brain, "status", lambda: DOWN)
    with TestClient(server.app, base_url="http://127.0.0.1:8000") as c:
        c.post("/api/samples")
        yield c


def test_jobs_wait_for_ollama_and_then_run(monkeypatch):
    ran = []
    monkeypatch.setitem(jobs.ACTIONS, "profile", lambda: ran.append(1))
    monkeypatch.setattr(brain, "status", lambda: DOWN)
    jobs.add("profile")
    assert jobs.run_pending() == 0 and db.row("SELECT status FROM jobs")["status"] == "queued"
    monkeypatch.setattr(brain, "status", lambda: UP)
    assert jobs.run_pending() == 1 and ran and db.row("SELECT status FROM jobs")["status"] == "done"


def test_website_jobs_run_without_ollama(monkeypatch):
    ran = []
    monkeypatch.setitem(jobs.ACTIONS, "fetch", lambda prospect_id: ran.append(prospect_id))
    monkeypatch.setattr(brain, "status", lambda: DOWN)
    jobs.add("profile")
    jobs.add("fetch", prospect_id=4)
    jobs.run_pending()
    assert ran == [4]


def test_losing_ollama_mid_job_puts_it_back(monkeypatch):
    def lost():
        raise OllamaUnavailable("gone")
    states = [UP, DOWN]
    monkeypatch.setitem(jobs.ACTIONS, "profile", lost)
    monkeypatch.setattr(brain, "status", lambda: states.pop(0))
    jobs.add("profile")
    jobs.run_pending()
    job = db.row("SELECT * FROM jobs")
    assert job["status"] == "queued" and job["error"] == "gone"


def test_one_bad_job_does_not_stop_the_rest(monkeypatch):
    ran = []
    monkeypatch.setitem(jobs.ACTIONS, "profile", lambda: 1 / 0)
    monkeypatch.setitem(jobs.ACTIONS, "icp", lambda product_id: ran.append(product_id))
    monkeypatch.setattr(brain, "status", lambda: UP)
    jobs.add("profile")
    jobs.add("icp", product_id=1)
    jobs.run_pending()
    assert ran == [1] and "ZeroDivisionError" in db.row("SELECT error FROM jobs WHERE id = 1")["error"]


def test_the_same_job_is_queued_once():
    assert jobs.add("icp", product_id=1) == jobs.add("icp", product_id=1)


def test_other_websites_cannot_use_the_api(client):
    assert client.get("/api/status", headers={"Host": "evil.example"}).status_code == 403
    assert client.post("/api/samples", headers={"Origin": "https://evil.example"}).status_code == 403
    assert client.get("/api/status").status_code == 200


def test_quick_score_and_export_work_without_ollama(client, no_embeddings):
    assert client.post("/api/products/1/quick-score").status_code == 409
    db.save_result("icp", ICP, product_id=1)
    assert client.post("/api/products/1/quick-score").json()["scored"] == 8
    ranked = client.get("/api/prospects?product_id=1").json()
    assert ranked[0]["score"]["provisional"]
    db.run("UPDATE prospects SET name = '=1+1' WHERE id = ?", ranked[0]["id"])
    assert "'=1+1" in client.get("/api/prospects/export?product_id=1").text


def test_company_and_product_can_be_edited(client):
    company = client.get("/api/company").json()["company"]
    company["name"] = "Changed Ltd"
    assert client.put("/api/company", json=company).json()["company"]["name"] == "Changed Ltd"
    new = {"name": "Third", "description": "A third product that does something else."}
    assert client.post("/api/products", json=new).status_code == 200
    assert client.post("/api/products", json=new).status_code == 409
    assert len(client.get("/api/products").json()) == 3


def test_import_reports_what_it_skipped(client):
    csv = "name,website,employees\nAcme Clinic,https://acme.example,12\n,,\nAcme Clinic,https://acme.example,12\n"
    assert client.post("/api/prospects/import", json={"csv": csv}).json() == {"added": 1, "skipped": 2}
    assert client.post("/api/prospects/import", json={"csv": "company\nx"}).status_code == 422


def test_an_opt_out_reply_counts_before_the_model_reads_it(client):
    client.post("/api/replies", json={"body": "stop emailing me", "prospect_id": 1, "product_id": 1})
    assert db.row("SELECT opted_out FROM prospects WHERE id = 1")["opted_out"] == 1


def test_offline_mode_stops_web_research(client):
    client.post("/api/offline", json={"on": True})
    r = client.post("/api/prospects/discover", json={"term": "dentist", "city": "Pune"})
    assert r.status_code == 409
    with pytest.raises(website.ResearchError, match="Offline mode"):
        website.fetch(1)
    client.post("/api/offline", json={"on": False})
    assert not netguard.offline()


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://192.168.0.1/", "http://169.254.169.254/",
                                 "file:///etc/passwd", "http://user:pw@example.com/"])
def test_private_addresses_are_not_crawled(url):
    with pytest.raises(public_http.UnsafeURLError):
        public_http.check_public_url(url)
