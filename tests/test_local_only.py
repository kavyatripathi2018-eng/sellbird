"""The rules that would fail the whole project if they broke."""

import re
import socket
from pathlib import Path

import pytest

from harvey import db, netguard
from harvey.config import ConfigError, check_local_url
from harvey.llm import brain, ollama

SOURCE = Path(__file__).resolve().parent.parent / "harvey"


@pytest.mark.parametrize("url", ["http://127.0.0.1:11434", "http://localhost:11434",
                                 "http://192.168.1.20:11434", "http://[::1]:11434"])
def test_local_addresses_are_accepted(url):
    assert check_local_url(url) == url


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "https://ollama.com",
                                 "http://8.8.8.8:11434", "http://localhost.example.com",
                                 "http://0.0.0.0:11434", "127.0.0.1:11434"])
def test_other_addresses_are_refused(url):
    with pytest.raises(ConfigError):
        check_local_url(url)


@pytest.mark.parametrize("name", ["qwen3-coder:480b-cloud", "gpt-oss:cloud"])
def test_hosted_ollama_models_are_refused(name):
    with pytest.raises(ollama.ModelError, match="hosted"):
        ollama.generate(name, "", "", {}, 0, 10)


def test_no_cloud_ai_in_the_source():
    banned = re.compile(r"openai|anthropic|generativelanguage|gemini|mistral\.ai|cohere|"
                        r"groq|together\.ai|openrouter|serper|dataforseo|hunter\.io|apollo\.io", re.I)
    hits = [f"{f.name}: {m.group()}" for f in SOURCE.rglob("*.py")
            for m in banned.finditer(f.read_text(encoding="utf-8"))]
    assert hits == []


def test_offline_mode_blocks_and_records_outside_hosts():
    netguard.install()
    netguard.set_offline(True)
    netguard.clear()
    with pytest.raises(netguard.OfflineError):
        socket.getaddrinfo("example.com", 443)
    assert netguard.events()[0]["host"] == "example.com"
    assert netguard.events()[0]["blocked"]


def test_offline_mode_leaves_local_connections_alone():
    netguard.install()
    netguard.set_offline(True)
    server = socket.create_server(("127.0.0.1", 0))
    socket.create_connection(server.getsockname()).close()
    server.close()
    assert netguard.events() == []


def test_a_dead_ollama_is_an_error_not_a_fallback(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("HARVEY_MODEL", "qwen3:4b-instruct")
    assert not brain.status()["ready"]
    assert "not reachable" in brain.status()["problem"]
    with pytest.raises(ollama.OllamaUnavailable):
        brain.think("test", "", "", {"type": "object"})
    logged = db.row("SELECT * FROM inferences")
    assert logged["status"] == "error" and logged["endpoint"].startswith("http://127.0.0.1:9")


def test_calls_are_logged_with_prompt_and_answer(monkeypatch):
    monkeypatch.setattr(ollama, "generate", lambda *a: {
        "message": {"content": '{"a": 1}'}, "eval_count": 20, "eval_duration": 2_000_000_000,
        "prompt_eval_count": 50})
    data, call = brain.think("test", "sys", "ask", {"type": "object", "required": ["a"]})
    row = db.row("SELECT * FROM inferences WHERE id = ?", call)
    assert data == {"a": 1}
    assert row["tokens_per_second"] == 10 and "ask" in row["prompt"] and row["response"] == '{"a": 1}'


def test_a_reply_that_breaks_the_schema_is_retried_once_then_fails(monkeypatch):
    replies = [{"message": {"content": '{"a": '}}, {"message": {"content": '{"b": 1}'}}]
    monkeypatch.setattr(ollama, "generate", lambda *a: replies.pop(0))
    with pytest.raises(ollama.ModelError, match="failed twice"):
        brain.think("test", "", "", {"type": "object", "required": ["a"]})
    assert len(db.rows("SELECT id FROM inferences WHERE status = 'error'")) == 2


def test_proxy_settings_do_not_apply_to_model_calls(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example:3128")
    ollama._client.cache_clear()
    client = ollama._client("http://127.0.0.1:11434")
    assert not client._mounts       # httpx puts proxies here


def test_an_answer_that_repeats_the_question_is_retried(monkeypatch):
    replies = [{"message": {"content": '{"a": ["what does this company do?"]}'}},
               {"message": {"content": '{"a": ["It runs two dental clinics."]}'}}]
    monkeypatch.setattr(ollama, "generate", lambda *a: replies.pop(0))
    data, _ = brain.think("test", "", "Notes.\n\nTask: What does this company do? Be brief.",
                          {"type": "object", "required": ["a"]})
    assert data == {"a": ["It runs two dental clinics."]}


def test_the_model_is_shown_the_shape_it_must_fill(monkeypatch):
    asked = []
    monkeypatch.setattr(ollama, "generate", lambda model, system, prompt, *a:
                        asked.append(prompt) or {"message": {"content": '{"a": 3, "b": "x"}'}})
    brain.think("test", "", "ask", {"type": "object", "properties": {
        "a": {"type": "integer", "minimum": 0, "maximum": 9}, "b": {"enum": ["x", "y"]}}})
    assert asked[0].endswith('{"a": "0 to 9", "b": "x | y"}')
