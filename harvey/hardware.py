"""Looks at the machine and picks a model size that will fit."""

import functools
import platform
import shutil
import subprocess

import psutil

# Memory figures are for the Q4 builds Ollama ships plus a 4k context and some
# headroom. All of these Qwen3 sizes are Apache-2.0.
# Plain "qwen3:4b" is the thinking-only build: it reasons out loud inside the
# answer even with thinking turned off. The instruct build doesn't.
MODELS = [
    {"name": "qwen3:1.7b", "tier": "light", "needs_gb": 2.5, "download_gb": 1.4,
     "for": "8 GB laptops, or when you want speed over quality"},
    {"name": "qwen3:4b-instruct", "tier": "standard", "needs_gb": 4.0, "download_gb": 2.5,
     "for": "ordinary laptops with 12 to 24 GB of RAM, no GPU needed"},
    {"name": "qwen3:8b", "tier": "performance", "needs_gb": 7.0, "download_gb": 5.2,
     "for": "8 GB+ of GPU memory, or 32 GB of RAM"},
    {"name": "qwen3:14b", "tier": "performance", "needs_gb": 11.5, "download_gb": 9.3,
     "for": "12 GB+ of GPU memory, or 48 GB of RAM"},
]
GB = 1024 ** 3


def _run(cmd: list[str]) -> str:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                              creationflags=flags).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _cpu_name() -> str:
    system = platform.system()
    if system == "Windows":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    elif system == "Darwin":
        return _run(["sysctl", "-n", "machdep.cpu.brand_string"])
    elif system == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or "unknown"


def _gpus(total_ram_gb: float) -> list[dict]:
    """GPUs Ollama can use. Integrated graphics are left out on purpose."""
    found = []
    if shutil.which("nvidia-smi"):
        out = _run(["nvidia-smi", "--query-gpu=name,memory.total",
                    "--format=csv,noheader,nounits"])
        for line in out.splitlines():
            name, _, mem = line.rpartition(",")
            if mem.strip().isdigit():
                found.append({"name": name.strip(), "memory_gb": round(int(mem) / 1024, 1)})
    if platform.system() == "Linux" and shutil.which("rocm-smi"):
        for line in _run(["rocm-smi", "--showmeminfo", "vram", "--csv"]).splitlines()[1:]:
            parts = line.split(",")
            if len(parts) > 1 and parts[1].strip().isdigit():
                found.append({"name": f"AMD {parts[0]}",
                              "memory_gb": round(int(parts[1]) / GB, 1)})
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        # Apple silicon shares memory; Metal can use roughly two thirds of it.
        found.append({"name": "Apple GPU (shared memory)",
                      "memory_gb": round(total_ram_gb * 0.66, 1)})
    return found


@functools.lru_cache(maxsize=1)
def _fixed() -> dict:
    ram = round(psutil.virtual_memory().total / GB, 1)
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu": _cpu_name(),
        "cores": psutil.cpu_count(logical=False) or 1,
        "threads": psutil.cpu_count() or 1,
        "ram_gb": ram,
        "gpus": _gpus(ram),
    }


def detect() -> dict:
    return {**_fixed(),
            "ram_free_gb": round(psutil.virtual_memory().available / GB, 1)}


def recommend(info: dict) -> dict:
    """Pick a model from total memory. Free memory only adds a warning,
    because it changes every minute and the choice of model shouldn't."""
    vram = max((g["memory_gb"] for g in info["gpus"]), default=0)
    ram = info["ram_gb"]
    if vram >= 12 or ram >= 47:
        name = "qwen3:14b" if vram >= 12 else "qwen3:8b"
        if ram >= 47 and info["cores"] >= 12:
            name = "qwen3:14b"
    elif vram >= 7.5 or ram >= 31:
        name = "qwen3:8b"
    elif vram >= 5 or ram >= 11:
        name = "qwen3:4b-instruct"
    else:
        name = "qwen3:1.7b"
    model = next(m for m in MODELS if m["name"] == name)

    if vram >= model["needs_gb"]:
        reason = f"fits in {vram} GB of GPU memory"
    elif vram:
        reason = f"splits between {vram} GB of GPU memory and {ram} GB of RAM"
    else:
        reason = f"no dedicated GPU, so it runs on the CPU with {ram} GB of RAM"
    warning = ""
    if vram < model["needs_gb"] and info.get("ram_free_gb", ram) < model["needs_gb"]:
        warning = (f"Only {info['ram_free_gb']} GB of RAM is free and {name} wants about "
                   f"{model['needs_gb']} GB. Close some apps, or use qwen3:1.7b.")
    return {**model, "reason": reason, "warning": warning}
