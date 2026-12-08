# Brief & Bid

A local workspace for analyzing freelance briefs, drafting proposals, and tracking application outcomes.

[Open the browser demo](https://behradtbr.github.io/brief-and-bid/) · [Demo source](demo/)

The tour shows example outputs. Generating new analyses and proposals in the local app requires Qwen. Submission is manual.

[![Brief & Bid screenshot](demo/screenshots/02-new-brief.png)](https://behradtbr.github.io/brief-and-bid/)

## Get the code

```bash
git clone https://github.com/behradtbr/brief-and-bid.git
cd brief-and-bid
```

A private, local web workspace for freelance job analysis and concise proposals. Paste a brief, inspect source-grounded analysis, choose tone/niche/service, generate and edit a hook → solution → question, and copy/export it. Save reusable winning structures and explicitly record proposal outcomes.

This is the **local single-user MVP**. It uses the designated **Qwen/Qwen3.6-27B**. There is no simulated generator or cloud fallback. Review every draft: structural validation and targeted claim checks cannot prove factual accuracy or conversion effectiveness.

## Start

Python 3.11+ is required. From this directory:

```bash
python -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8130
```

Open **http://127.0.0.1:8130**. Read `.data/access-key` locally and enter it to unlock the workspace. Alternatively export a strong `ACQ_ACCESS_KEY` before starting. Do not commit or share this key.

The model endpoint defaults to `http://127.0.0.1:8120/v1`; override `ACQ_MODEL_BASE_URL` when needed. See [model configuration](docs/model-configuration.md) for independent serving and the unverified vLLM path. The `.env.example` lists configuration; variables must be exported, since no dotenv loader is used.

## Use

1. Paste a title and complete job text; select its source. “Try an example brief” explicitly loads synthetic sample text.
2. Analyze the opportunity. Inspect problem, intent, requirements, budget signals and exact source quotes.
3. Choose tone, niche and service, then generate. Wait for validated output or cancel; partial output is never saved.
4. Edit the three sections and save a revision. Revisions preserve earlier versions. The proposal must contain 35–150 words and exactly one final CTA question.
5. Copy or export the text and submit it yourself. Mark sent, responded and won only when these events happen.
6. Save a reusable structure after a win, or manually confirm one you already know works. Use `{problem}`, `{requirement}`, `{outcome}` and `{question}` variables. Matching uses case-insensitive exact niche/service filters plus lexical ranking. Keep metadata spelling consistent.
7. Inspect the application log, filter outcomes, and return to any proposal. The response rate counts responded/won proposals divided by all sent proposals; it is not a claim of measured conversion uplift.

Saved briefs are immutable so analysis and history retain their source. Start a new brief for changed source text. Desktop: use the `+` beside recent briefs. Mobile: use “Briefs & workspace”.

## Customize prompts

Edit `app/prompts/analysis-v1.txt` and `app/prompts/proposal-v2.txt`. Keep the exact JSON schemas aligned with `app/schemas.py`. The backend passes job text, validated analysis, customization and matched pattern templates as JSON variables, not executable code. Retrieved templates provide structural guidance only. No credentials or portfolio achievements are supplied, so the prompt forbids inventing them. Version filenames and stored provenance when changing prompts; update `app/main.py` and evaluation runner together.

Generation fails visibly if JSON, evidence, structure or targeted quality checks fail. A detected unsupported assertion gets one repair attempt. A model failure never produces a fabricated successful draft. Manual edits remain your responsibility; saving a revision revalidates structure but does not certify its truth.

## Verify

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m evals.run_retrieval
.venv/bin/python -m evals.run_generation
# Optional local judge environment, separate from application dependencies:
python -m venv .venv-eval
.venv-eval/bin/python -m pip install -e '.[eval]'
DEEPEVAL_TELEMETRY_OPT_OUT=YES .venv-eval/bin/python -m evals.judge
```

Generation evaluation requires the actual Qwen endpoint. Judge evaluation requires Ollama at `http://127.0.0.1:11434` with `rag-deepeval-gemma3:4b-q4`. Judge calls are local; do not configure cloud keys. The verified judge run used the existing local Python 3.11 `llm_new` environment with DeepEval 4.3.2. Installing a new judge environment is documented but not claimed verified on another host.

For live browser acceptance, use a **fresh, disposable workspace** (the script records synthetic outcomes):

```bash
ACQ_DATA_DIR=.data-browser .venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8131
# In another terminal:
.venv/bin/python -m playwright install chromium
ACQ_DATA_DIR=.data-browser ACQ_APP_URL=http://127.0.0.1:8131 .venv/bin/python scripts/browser_verify.py
```

A preinstalled Chromium may be selected with `ACQ_BROWSER_EXECUTABLE`. Our evidence used cached Chromium 156 explicitly. Avoid running generation evaluations and live browser generation at the same time: the shared model accepts one request. Evidence scripts overwrite their corresponding reports; archive previous runs first if needed.

See [project status](docs/project-status.md) for limitations.

## Storage and deployment

SQLite and the generated key are inside `ACQ_DATA_DIR` (default `.data`), protected by a private directory. Never expose this directory as static files. One Uvicorn worker is supported. Local binding and allowlisted hosts are intentional. This app has one workspace, not tenant accounts. Do not publish it directly.

Back up without stopping the app using SQLite's consistent backup API:

```bash
.venv/bin/python scripts/backup.py .data/acquisition.sqlite3 backups/acquisition-YYYYMMDD.sqlite3
```

Also preserve the access key privately if existing sessions should remain valid. For restoration, stop the app, move the current database and its `-wal`/`-shm` files aside, restore the backup as `.data/acquisition.sqlite3`, set the private directory permissions, and restart. Rotate `ACQ_ACCESS_KEY` if a key is compromised; this invalidates all signed sessions. Backups and generated drafts contain private client content; filesystem encryption and retention policies remain operator responsibilities.

Production scaling, external identity, PostgreSQL, durable queues, TLS reverse proxy configuration, platform API integrations, and vLLM load testing remain a separate deployment stage. No platform credentials or production target were provided. See [architecture](docs/architecture.md) and [deployment guide](docs/deployment-guide.md).
