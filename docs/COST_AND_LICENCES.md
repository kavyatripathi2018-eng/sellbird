# Cost, dependencies and licences

## What it costs

Nothing per use. Every model request goes to Ollama on this computer, so there are no tokens to pay for, no accounts and no API keys. The real costs are disk space, electricity and time.

| Claim | How to check it |
|---|---|
| No outside model calls | `harvey/llm/ollama.py` is the only file that calls a language model, and `config.py` refuses any address that isn't local |
| No paid or cloud AI services | `pytest tests/test_local_only.py` |
| No fallback | Quit Ollama and press any Generate button. The job waits |
| Every request is local | Activity page, or `data/logs/inference.log`. Each line has the endpoint, model, tokens and time |
| Works offline | `harvey offline-test` with Wi-Fi off |

## What uses the internet

| When | Where it connects | Cost |
|---|---|---|
| Installing | PyPI, ollama.com, Hugging Face | Free |
| *Find on OpenStreetMap* | nominatim.openstreetmap.org, overpass-api.de, overpass.kumi.systems | Free, shared community servers |
| *Read website* | The prospect's own public website | Free |

The last two run only when you press the button, and are refused in offline mode.

## Models

| Model | Used for | Licence |
|---|---|---|
| Qwen3 1.7B, 4B Instruct 2507, 8B, 14B | All text generation | Apache-2.0 |
| all-MiniLM-L6-v2 | Embeddings | Apache-2.0 |

Checked on each model's Hugging Face page in December 2026. Not every open-weight model is this permissive, so check the licence before switching to a different family.

## Software

Versions are the ones tested. Licences are from each package's own metadata.

| Package | Version | Licence |
|---|---|---|
| Ollama | 0.40.26 | MIT |
| FastAPI | 0.168.5 | MIT |
| Uvicorn | 0.58.0 | BSD-3-Clause |
| Pydantic | 2.14.4 | MIT |
| HTTPX | 0.29.0 | BSD-3-Clause |
| python-dotenv | 1.2.5 | BSD-3-Clause |
| jsonschema | 4.26.0 | MIT |
| psutil | 7.2.2 | BSD-3-Clause |
| NumPy | 2.5.5 | BSD-3-Clause, with parts under 0BSD, MIT, Zlib and CC0 |
| Beautiful Soup | 4.15.0 | MIT |
| Scrapy | 2.20.0 | BSD-3-Clause |
| Playwright | 1.66.1 | Apache-2.0 |
| Sentence Transformers | 5.7.0 | Apache-2.0 |
| Transformers | 5.27.1 | Apache-2.0 |
| PyTorch (CPU) | 2.16.0 | BSD-3-Clause, with parts under Apache-2.0, MIT, BSL-1.0, ISC and Zlib |
| pytest (tests only) | 8.4.2 | MIT |
| SQLite | bundled with Python | Public domain |
| Geist fonts | bundled | OFL-1.1 |

OpenStreetMap data is under the ODbL and must be credited to OpenStreetMap contributors.

## This project's own licence

The original project is **AGPL-3.0**, so this fork is too. That is an open-source licence but not a permissive one like the MIT, BSD and Apache licences the brief prefers. It came with the required starting repository. In practice: if you change Harvey and let other people use it over a network, you have to offer them your source code.
