# Test evidence

Everything here was recorded on 26 December 2026 on a Windows 11 laptop: Intel i7-13700H, 15.7 GB of RAM, no dedicated GPU, running `qwen3:4b-instruct` in Ollama 0.40.26. The files are in [`evidence/`](../evidence).

## Offline acceptance test

`harvey offline-test` runs all eight AI steps in an empty database with outside connections blocked.

| | FrontDesk, Wi-Fi off | FrontDesk | StockPilot |
|---|---|---|---|
| Internet | **disconnected** | connected, blocked | connected, blocked |
| Steps passed | 8 of 8 | 8 of 8 | 8 of 8 |
| Local model calls | 23 | 23 | 23 |
| Outside connections | 0 | 0 | 0 |
| Good-fit prospect | Brightsmile Dental Studio, 91 | Brightsmile Dental Studio, 91 | Kesar & Co. Home Textiles, 89 |
| Poor-fit prospect | Harbour Legal Associates, 21 | Harbour Legal Associates, 16 | Harbour Legal Associates, 22 |
| Replies matching their label | 10 of 12 | 10 of 12 | 10 of 12 |
| Total time | 7 min 24 s | 7 min 38 s | 7 min 35 s |
| Full report | [JSON](../evidence/wifi-off/offline-test-frontdesk.json) | [JSON](../evidence/offline-test-frontdesk.json) | [JSON](../evidence/offline-test-stockpilot.json) |

The first run is the real test, and the one in the demo video: the laptop's Wi-Fi was off, and the report records that under `internet_at_start`. In the other two the laptop was connected and Harvey blocked its own process. Scores move by a few points between runs because the model's answers vary.

The two replies it got wrong are the same every time: "This sounds useful... How does the two week test work?" and "Interesting, but I need to check with the owner first. Could you send something short I can forward?" The labels say interested. The model says question.

## Full workflow

All eight prospects for both products, in the app. The first pass took 29 minutes and 88 model calls. It exposed problems in scoring and emails (below), so those two steps were run again after the fixes. The table shows the final scores.

| Prospect | FrontDesk | StockPilot |
|---|---|---|
| Brightsmile Dental Studio | **91** | 41 |
| Glow & Co. Salon | **79** | 38 |
| Oakleaf Physiotherapy | **69** | 21 |
| Kesar & Co. Home Textiles | 38 | **85** |
| Tiny Trunk Toys | 38 | **78** |
| Sunrise Multispeciality Hospital | 33 | 14 |
| Harbour Legal Associates | 20 | 21 |
| Greenbasket Organics | 10 | 24 |

An email written for Tiny Trunk Toys, unedited:

> **Lost sales on six items**
>
> Hi Joseph,
>
> Six items are on back order this month because demand was higher than planned.
> That costs you lost sales on six items.
> We help shops predict what will run out and when by reading sales history from Shopify.
> Would you like a free forecast of the 20 items most likely to run out in the next month from your own sales data?
>
> Riya
> Northlane Software

[`inference-log.txt`](../evidence/inference-log.txt) has every model call from this run, with its address, tokens and time. It includes two failed email calls, which came from the third problem below.

## What the real model got wrong, and what changed

The unit tests passed before any of these showed up.

| Problem | Fix |
|---|---|
| `qwen3:4b` wrote its reasoning into the answers | Changed to `qwen3:4b-instruct` |
| Some replies were nothing but blank space until the token limit | The prompt now shows the JSON shape as well as enforcing it |
| A check for copied instructions rejected a good email rewrite | The old draft is no longer counted as part of the instructions |
| Both products got much the same ideal customer | The company-wide profile is kept out of that prompt |
| An email presented our own price as the prospect's losses | The price is no longer given to the email writer |
| A dental clinic was rated warm for stock software | Good signals count for less when the industry is a poor match |

## When Ollama is unavailable

[`ollama-down.txt`](../evidence/ollama-down.txt) and screenshots 11 and 12 come from a separate copy pointed at a closed port. Six AI jobs waited in the queue, and rule-based scoring still ranked all eight prospects.

Recovery was seen for real during setup: three jobs were queued before Ollama had finished installing, and ran by themselves once it was up.

## Web research

Checked by hand against quotes.toscrape.com, a public site made for scraping practice. Scrapy saved the normal page, and the browser fallback saved the version that needs JavaScript. The OpenStreetMap search for dentists in Pune returned five results. The names are not kept here because they are real businesses.

## Unit tests

72 passed. [Output](../evidence/unit-tests.txt).

## Screenshots

| | |
|---|---|
| [Overview](../evidence/screenshots/01-overview-frontdesk.png) | [Products and ideal customer](../evidence/screenshots/02-products-frontdesk.png) |
| [Ranking for FrontDesk](../evidence/screenshots/03-ranking-frontdesk.png) | [Ranking for StockPilot](../evidence/screenshots/05-ranking-stockpilot.png) |
| [Brightsmile, FrontDesk](../evidence/screenshots/04-prospect-brightsmile.png) | [Kesar, StockPilot](../evidence/screenshots/06-prospect-kesar.png) |
| [Replies](../evidence/screenshots/07-replies.png) | [Local model calls](../evidence/screenshots/08-activity-local-calls.png) |
| [One call, with prompt and output](../evidence/screenshots/09-one-model-call.png) | [System page](../evidence/screenshots/10-system.png) |
| [Queue with Ollama down](../evidence/screenshots/11-ollama-down-queue.png) | [Rules-only scores](../evidence/screenshots/12-ollama-down-rules-only.png) |
