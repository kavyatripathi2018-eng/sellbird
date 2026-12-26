"""Commands: setup, run, doctor, demo, offline-test."""

import argparse
import sys

from harvey import db, hardware, netguard, samples
from harvey.config import EMBEDDING_MODEL, ConfigError, load_settings
from harvey.llm import brain, embeddings
from harvey.textio import utf8_stdio


def show_hardware() -> dict:
    info = hardware.detect()
    choice = hardware.recommend(info)
    gpus = ", ".join(f"{g['name']} ({g['memory_gb']} GB)" for g in info["gpus"]) or "none"
    print(f"Processor    {info['cpu']} ({info['cores']} cores)")
    print(f"Memory       {info['ram_gb']} GB, {info['ram_free_gb']} GB free")
    print(f"GPU          {gpus}")
    print(f"Recommended  {choice['name']} ({choice['tier']}): {choice['reason']}")
    if choice["warning"]:
        print(f"Note         {choice['warning']}")
    return choice


def setup(args) -> int:
    db.init()
    show_hardware()
    print(f"\nEmbedding model: {EMBEDDING_MODEL} (about 90 MB, first time only)")
    embeddings.download()
    status = brain.status()
    if status["ready"]:
        print(f"Language model:  {status['model']} is installed. Start with: harvey run")
        return 0
    print(f"\n{status['problem']}")
    if not status["running"]:
        print(f"Install Ollama from https://ollama.com, then run: ollama pull {status['model']}")
    return 1


def doctor(args) -> int:
    db.init()
    show_hardware()
    status = brain.status()
    print(f"Ollama       {load_settings().ollama_url}: "
          + ("ready with " + status["model"] if status["ready"] else status["problem"]))
    print("Embeddings   checking (the first time can take a minute or two)")
    try:
        embeddings.embed(["ready"])
        print("Embeddings   ready")
        ok = status["ready"]
    except RuntimeError as e:
        print(f"Embeddings   {e}")
        ok = False
    return 0 if ok else 1


def run(args) -> int:
    import uvicorn

    from harvey.server import app
    load_settings()
    print(f"Harvey is at http://127.0.0.1:{args.port} (Ctrl+C to stop)")
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def demo(args) -> int:
    db.init()
    counts = samples.load()
    print("Loaded " + ", ".join(f"{n} {name}" for name, n in counts.items()) + " (all invented).")
    return 0


def offline(args) -> int:
    from harvey.offline_test import main as run_test
    return run_test(args.product, args.out)


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)     # show progress as it happens
    utf8_stdio()
    parser = argparse.ArgumentParser(prog="harvey", description="A local AI sales agent.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="check this computer and download the embedding model").set_defaults(go=setup)
    commands.add_parser("doctor", help="show hardware, Ollama and model status").set_defaults(go=doctor)
    serve = commands.add_parser("run", help="start the dashboard")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(go=run)
    commands.add_parser("demo", help="load the sample company and prospects").set_defaults(go=demo)
    test = commands.add_parser("offline-test", help="run all eight AI steps with the network blocked")
    test.add_argument("--product", default="FrontDesk")
    test.add_argument("--out", default="", help="folder for the report")
    test.set_defaults(go=offline)
    args = parser.parse_args()
    netguard.install()
    try:
        sys.exit(args.go(args))
    except ConfigError as e:
        sys.exit(str(e))
