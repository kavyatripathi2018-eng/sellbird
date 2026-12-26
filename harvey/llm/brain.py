"""Prompts in, checked JSON out, with every call logged."""

import json
import logging
import time

from jsonschema import ValidationError, validate

from harvey import db, hardware, netguard
from harvey.config import load_settings
from harvey.llm import ollama
from harvey.paths import SKILLS_DIR
from harvey.textio import read_user_text

log = logging.getLogger("harvey.inference")


def active_model() -> str:
    """Dashboard choice, then HARVEY_MODEL, then what the hardware suggests."""
    return (db.get_setting("model") or load_settings().model
            or hardware.recommend(hardware.detect())["name"])


def status() -> dict:
    """Can we run the model right now? Never raises."""
    model = active_model()
    try:
        installed = ollama.installed_models()
    except ollama.OllamaUnavailable as e:
        return {"ready": False, "running": False, "model": model, "installed": [],
                "problem": str(e)}
    names = {m["name"] for m in installed}
    ready = model in names or f"{model}:latest" in names
    return {"ready": ready, "running": True, "model": model, "installed": installed,
            "problem": "" if ready else
            f"Ollama is running but {model} is not installed. Run: ollama pull {model}"}


def skill(name: str, *headings: str) -> str:
    """Sections of a playbook in skills/. Small models do better with the two
    paragraphs that matter than with the whole file."""
    text = read_user_text(SKILLS_DIR / f"{name}.md")
    if not headings:
        return text
    parts, keep = [], False
    for line in text.splitlines():
        if line.startswith("#"):
            keep = any(h.lower() in line.lower() for h in headings)
        if keep and line.strip() != "---":
            parts.append(line)
    return "\n".join(parts).strip()


def think(task: str, system: str, prompt: str, schema: dict,
          temperature: float = 0.2, max_tokens: int = 700) -> tuple[dict, int]:
    """Run one task. Returns (data, inference id). A reply that doesn't match
    the schema (usually cut short) gets one more try."""
    model = active_model()
    question = prompt
    prompt = f"{question}\n\nReply with one line of JSON in this shape:\n{_shape(schema)}"
    problem = ""
    for attempt in range(2):
        started = time.perf_counter()
        reply, text, tokens = {}, "", {}
        try:
            reply = ollama.generate(model, system, prompt, schema,
                                    temperature + 0.2 * attempt, max_tokens * (attempt + 1))
            text = reply.get("message", {}).get("content", "")
            data = json.loads(text)
            validate(data, schema)
            if copied := _copied_from_task(data, question):
                raise ValidationError(f'it repeats the instructions: "{copied[:60]}"')
        except (json.JSONDecodeError, ValidationError) as e:
            problem = f"reply did not match the schema: {str(e).splitlines()[0]}"
        except (ollama.OllamaUnavailable, ollama.ModelError) as e:
            _record(task, model, system, prompt, "", {}, started, str(e))
            raise
        else:
            return data, _record(task, model, system, prompt, text, reply, started)
        _record(task, model, system, prompt, text, reply, started, problem)
    raise ollama.ModelError(f"{model} failed twice on '{task}': {problem}")


def _shape(schema: dict) -> str:
    """The schema as an example. Ollama enforces the schema but doesn't show it
    to the model, and a model that can't see it pads with blanks until it runs
    out of tokens."""
    def example(s):
        if "properties" in s:
            return {k: example(v) for k, v in s["properties"].items()}
        if s.get("type") == "array":
            return [example(s["items"])]
        if "enum" in s:
            return " | ".join(s["enum"])
        if "maximum" in s:
            return f"{s['minimum']} to {s['maximum']}"
        return "number" if s.get("type") == "integer" else "..."
    return json.dumps(example(schema))


def _copied_from_task(data, prompt: str) -> str:
    """Small models sometimes hand the question back as the answer. Returns the
    first text that does. Only what follows "Task:" counts, since quoting the
    notes is fine."""
    task = " ".join(prompt.rpartition("Task:")[2].lower().split())
    if isinstance(data, str):
        text = " ".join(data.lower().split())
        return data if len(text.split()) >= 5 and text.rstrip(".?") in task else ""
    items = data.values() if isinstance(data, dict) else data if isinstance(data, list) else []
    return next((hit for item in items if (hit := _copied_from_task(item, prompt))), "")


def _record(task, model, system, prompt, text, reply, started, error="") -> int:
    seconds = round(time.perf_counter() - started, 2)
    out_tokens = reply.get("eval_count")
    eval_seconds = (reply.get("eval_duration") or 0) / 1e9
    speed = round(out_tokens / eval_seconds, 1) if out_tokens and eval_seconds else None
    endpoint = load_settings().ollama_url + "/api/chat"
    row_id = db.insert(
        "inferences", task=task, model=model, endpoint=endpoint,
        status="error" if error else "ok", error=error,
        prompt=f"[system]\n{system}\n\n[user]\n{prompt}", response=text,
        prompt_tokens=reply.get("prompt_eval_count"), output_tokens=out_tokens,
        seconds=seconds, tokens_per_second=speed, offline=int(netguard.offline()))
    log.info("#%s task=%s model=%s endpoint=%s status=%s in=%s out=%s seconds=%s tok/s=%s offline=%s%s",
             row_id, task, model, endpoint, "error" if error else "ok",
             reply.get("prompt_eval_count"), out_tokens, seconds, speed,
             netguard.offline(), f" error={error}" if error else "")
    return row_id
