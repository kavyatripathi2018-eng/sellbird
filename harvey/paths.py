"""Where things live. HARVEY_HOME moves the data folder, mostly for tests."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
SAMPLES_DIR = ROOT / "samples"
WEB_DIR = Path(__file__).resolve().parent / "web"


def data_dir() -> Path:
    path = Path(os.environ.get("HARVEY_HOME") or ROOT / "data")
    path.mkdir(parents=True, exist_ok=True)
    return path
