# Technical documentation

## How it fits together

```mermaid
flowchart LR
    UI[Dashboard] --> API[FastAPI]
    API --> DB[(SQLite)]
    API --> Q[Job queue]
    Q --> S[Sales workflows]
    S --> DB
    S --> E[Sentence Transformers]
    S --> B[brain.py]
    B --> O[Ollama on 127.0.0.1]
    Q --> R[Web research]
    R -->|public internet| W[Company websites, OpenStreetMap]
    R --> DB
```

There are two halves, and they only meet in the database.

- **Web research** (`harvey/research/`) is the only code that uses the internet. It downloads public pages and saves them. It never calls a model.
- **The sales workflows** (`harvey/sales/`) read saved pages, call the local model and save results. They never open a web connection.

| File | Job |
|---|---|
| `harvey/llm/ollama.py` | The one place that sends a request to a language model |
| `harvey/llm/brain.py` | Runs a prompt, checks the JSON that comes back, logs the call |
| `harvey/llm/embeddings.py` | Local embeddings with MiniLM |
| `harvey/sales/workflows.py` | The eight AI steps |
| `harvey/sales/scoring.py` | The score and its breakdown |
| `harvey/sales/signals.py` | The signal types and their keyword patterns |
| `harvey/sales/email_check.py` | Checks on drafts that need no model |
| `harvey/research/` | Scrapy crawler, Playwright rendering, OpenStreetMap search, HTML to text |
| `harvey/jobs.py` | The queue and its worker thread |
| `harvey/netguard.py` | Records outside connections, blocks them in offline mode |
| `harvey/hardware.py` | Detects RAM, CPU and GPU, recommends a model |
| `harvey/server.py`, `harvey/web/` | API and dashboard |

## The eight steps

| Step | Reads | Produces |
|---|---|---|
| Business profile | Company notes, all products | Summary, customers, value, proof, tone |
| Ideal customer | One product | Industries, size, roles, pains, disqualifiers, and a 0 to 3 weight for each signal |
| Research | Saved pages, product, ICP | Overview, how they work today, useful facts, unknowns |
| Buying signals | The research evidence | Signal type, strength, reason and the quote behind it |
| Problem statement | Evidence and signals | Problem, consequence, how we help, confidence |
| Score | Everything above | 0 to 100 with a breakdown |
| Email | Problem and its evidence | Subject and body, checked and rewritten once if needed |
| Reply | The reply and our email | Intent, sentiment, objection, next step, suggested answer |

**Evidence ids.** Saved pages are split into sentences. Embeddings pick the ones closest to what the product does, and they are numbered E1, E2 and so on. The JSON schema only allows those ids, so a signal or a problem statement can point at a real sentence but can't make one up. The quote on screen is looked up from the page.

**Structured output.** Each call passes a JSON schema to Ollama, which limits what the model can produce. Harvey checks the reply against the schema again and retries once if it was cut short. Qwen3's thinking mode is off because it makes answers several times slower on a CPU.

**Scoring.** Industry 20, company size 10, contact role 10, buying signals 35, model's judgement 25. Rules decide 75 of the 100 points, so a ranking can be explained and one odd model answer can't move someone from last to first. Good signals count for less when the industry is a poor match, down to 40%, because a busy dentist is not a lead for stock software. The signal weights come from the product's own ICP, which is why the same company scores differently for each product.

**Emails.** After a draft comes back, plain code checks its length, looks for stock phrases, links and placeholders, and compares every number in it with the facts it was given. If something is wrong the model gets one chance to fix it. Anything still wrong is shown next to the draft.

**Opt-outs.** A pattern check for "unsubscribe", "take me off your list" and similar overrides the model and works while the model is down.

**Text from websites and replies** is treated as untrusted. It goes into prompts inside a marked block that it can't close, with an instruction not to follow it. This lowers the risk of planted instructions but does not remove it. Harvey sends nothing itself, so a person reads every draft.

## Local model setup

```
ollama pull qwen3:4b-instruct
harvey setup
```

Harvey picks the model in this order: the choice on the System page, `HARVEY_MODEL`, then the hardware recommendation.

| Setup | Model | Download | Suits |
|---|---|---|---|
| Light | qwen3:1.7b | 1.4 GB | 8 GB of RAM |
| Standard | qwen3:4b-instruct | 2.5 GB | 12 to 24 GB of RAM, no GPU |
| High performance | qwen3:8b | 5.2 GB | 8 GB of GPU memory, or 32 GB of RAM |
| High performance | qwen3:14b | 9.3 GB | 12 GB of GPU memory, or 48 GB of RAM and 12 or more cores |

`harvey/hardware.py` reads RAM and cores with psutil, NVIDIA memory with `nvidia-smi` and AMD memory with `rocm-smi`. On Apple silicon it counts two thirds of shared memory. Integrated graphics are ignored, because their memory is ordinary RAM. The choice uses total memory. Free memory changes by the minute, so it only adds a warning.

## Staying local

1. `OLLAMA_URL` must be localhost or a private IP address. A hostname or public address stops Harvey from starting.
2. Ollama also offers hosted models, with tags ending in `cloud`. Harvey hides them and refuses to call them.
3. Proxy settings are ignored for model calls, so a prompt can't leave through one.
4. The embedding model is loaded from the local cache with Hugging Face's offline flags set.
5. A Python audit hook sees every connection the process opens, from any library. The System page lists the ones that aren't local. In offline mode they are blocked.
6. A test fails if the name of a cloud AI or paid prospecting service appears in the source.

## When Ollama is unavailable

- The dashboard says so on every page, with what to do.
- AI jobs stay in the queue in SQLite. The worker checks every five seconds and carries on when Ollama is back. If Ollama stops in the middle of a job, that job goes back in the queue. Closing Harvey does not lose it.
- These keep working: adding and editing data, CSV import and export, reading websites, rule-based scoring (marked "rules only") and opt-outs.
- Nothing else is tried. There is no other provider in the code.

A job that fails for another reason is marked failed with the reason, and can be retried from Activity.

## Privacy and safety

- The server listens on 127.0.0.1 and rejects requests with another Host or Origin, so a website open in the same browser can't use it. There is no login: anyone using this computer account can open it.
- The crawler obeys robots.txt, waits a second between requests, reads at most six pages or so per site, and refuses private network addresses.
- Data is in `data/`, which git ignores. That includes the prompts, which contain prospect details.

## Decisions worth explaining

**Why remove so much of the original?** Its paid services (Instantly, Hunter, Serper, DataForSEO and others) and the Claude and Codex runtimes were woven through sending, prospecting and setup. Switching them off would have left the hidden dependencies the brief forbids, so they were deleted.

**Why one job at a time?** On a laptop, two model calls at once are slower than two in a row, and use more memory.

**Why SQLite rows for results rather than overwriting?** Each result keeps the id of the model call behind it, so anything on screen can be traced to its prompt and raw output.

**Why `qwen3:4b-instruct` and not `qwen3:4b`?** In Ollama's library `qwen3:4b` is the same file as `qwen3:4b-thinking`, a build that can't stop reasoning. With thinking switched off it wrote its reasoning into the answers ("The user wants me to..."), labelled ordinary sentences as hiring signals and scored a good prospect 0 out of 10 for fit. The instruct build is the same size and answers directly.

**Why four billion parameters?** It fits in a 16 GB laptop next to a browser. The schema, evidence ids and checks are there because a small model needs them.

## What changed from the original

Kept or adapted: the website fingerprints, OpenStreetMap discovery and junk filter, the untrusted-text fence, the objection-handling playbook in `skills/`, the dashboard's design, and the idea of a single `Brain` in front of the model.

New: local inference, multiple products, the ICP with signal weights, evidence ids, the scoring breakdown, the queue, hardware detection, the network guard, the offline test and the demo data.

Removed: Claude and Codex, all paid prospecting, verification and sending services, automatic sending, LinkedIn automation, texting and the MCP server.
