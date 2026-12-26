# Harvey, running locally

Harvey is a sales agent that runs on your own computer. You tell it about your company and what you sell. For each product it works out who the ideal customer is, reads what it has saved about each prospect, looks for buying signals, scores and ranks them, writes a first email, and sorts the replies.

The language model runs in [Ollama](https://ollama.com) on your machine. There are no API keys, no paid services and no cloud fallback. Once it is set up you can pull the network cable and all eight AI steps still work.

This is a fork of [ethanplusai/harvey](https://github.com/ethanplusai/harvey) (now called Sellbird), which ran on Claude or ChatGPT subscriptions. [What changed](docs/TECHNICAL.md#what-changed-from-the-original) lists the differences.

**Demo video:** [Watch the full workflow and offline test](https://youtu.be/ATTj7LrzCxM)

## Set it up

You need Python 3.11 or newer, about 6 GB of disk space and 8 GB of RAM (16 GB is more comfortable). A GPU is optional.

**1. Install Ollama** from [ollama.com/download](https://ollama.com/download) and make sure it is running.

**2. Install Harvey**

Windows (PowerShell):

```powershell
git clone https://github.com/kavyatripathi2018-eng/sellbird harvey
cd harvey
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -e ".[dev]"
```

macOS or Linux:

```bash
git clone https://github.com/kavyatripathi2018-eng/sellbird harvey
cd harvey
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

The separate `torch` line on Windows gets the smaller CPU build. Skip it if you have an NVIDIA GPU.

**3. Download the models**

```
harvey setup
```

This looks at your RAM, CPU and GPU, tells you which model fits, and downloads the small embedding model. Then pull the language model it names, for example:

```
ollama pull qwen3:4b-instruct
```

**4. Start it**

```
harvey run
```

Open http://127.0.0.1:8000 and press **Load the demo data**, or add your own company under Products.

## Using it

1. **Products.** Describe the company and each product. Generate the business profile, then an ideal customer profile for each product. You can edit the profile afterwards.
2. **Prospects.** Add them by hand, import a CSV, or find some on OpenStreetMap. *Read website* saves a prospect's public pages for later. Press **Run the whole workflow** and Harvey researches, classifies, scores and ranks everyone, then writes emails for the top three.
3. **Replies.** Paste a reply to see what it means, what to do next and a suggested answer. Anyone who asks to be left alone is marked, and Harvey won't write to them again.
4. **Activity.** The queue, and every call to the local model with its full prompt, raw output, tokens and time.
5. **System.** Your hardware, the recommended model, offline mode, and a list of any outside connections.

Pick the product you are working on at the top right. Profiles, scores and emails are kept apart for each product.

Harvey writes drafts and does not send them. Copy them or export a CSV.

## Prove it works offline

Turn off Wi-Fi, then:

```
harvey offline-test
```

It runs all eight AI steps in a fresh database with outside connections blocked, prints what happened, and writes the prompts' results and the inference log to `evidence/`.

## Commands

| Command | What it does |
|---|---|
| `harvey setup` | Checks the computer, downloads the embedding model |
| `harvey doctor` | Shows hardware, Ollama and model status |
| `harvey run` | Starts the dashboard (`--port` to change the port) |
| `harvey demo` | Loads the sample data from the command line |
| `harvey offline-test` | The offline acceptance test (`--product StockPilot` for the other product) |
| `pytest` | Unit tests. These use a stand-in for the model; the offline test uses the real one |

Settings are in [.env.example](.env.example). All of them are optional.

## More

- [Technical documentation](docs/TECHNICAL.md)
- [Cost, dependencies and licences](docs/COST_AND_LICENCES.md)
- [Test evidence](docs/TEST_EVIDENCE.md)
- [Known limitations](docs/LIMITATIONS.md)

## Licence

AGPL-3.0, the same as the project it comes from. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
