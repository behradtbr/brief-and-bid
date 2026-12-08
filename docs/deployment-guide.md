# Deployment and recovery

The verified target is one private workstation using a shared local Qwen service. Follow the exact commands in README.md. The application factory creates schema version 1 automatically and generates a private access key if one is not configured. Run exactly one worker. No external accounts or platform credentials are needed for manual ingestion.

Configuration:

| Variable | Default | Purpose |
|---|---|---|
| ACQ_DATA_DIR | .data | Isolated SQLite/key directory |
| ACQ_MODEL_BASE_URL | http://127.0.0.1:8120/v1 | OpenAI-compatible local generation API |
| ACQ_MODEL_ID | Qwen/Qwen3.6-27B | Exact designated generation model |
| ACQ_MODEL_TIMEOUT | 180 seconds | Total and socket generation deadline |
| ACQ_MODEL_API_KEY | empty | Optional trusted model endpoint bearer token |
| ACQ_ACCESS_KEY | generated file | Workspace credential, at least 16 characters |
| ACQ_SECURE_COOKIE | false | Set 1 only behind correctly configured TLS |
| ACQ_JUDGE_URL | http://127.0.0.1:11434 | Local evaluation adapter endpoint |

Environment variables are read by the process, not from .env automatically. Changing the base URL does not authorize sending client content to external providers. Keep all inference local.

Health recovery: unlock the workspace and use “Check connection”. If unavailable, confirm the designated service reports Qwen/Qwen3.6-27B at `/v1/models`, then retry. A busy model returns a recoverable error; do not start another GPU model copy. Shorten the brief on context/truncation failures. Cancel from the UI to close the model stream; no partial proposal is saved. Saved analysis remains available if later generation fails.

Database recovery: use `scripts/backup.py` for a consistent SQLite snapshot and its integrity check. Stop the app before restoration. Preserve the current database, WAL and SHM files together as a recovery bundle, restore a checked snapshot into the private directory, and restart. Back up the key separately. Rotate the key if compromised; all existing signed cookies become invalid.

Testing isolation: `.data-browser` and original `.data` used during verification contain synthetic jobs and automated “won” outcomes. These are test events, not evidence of actual clients or business results. Final delivery starts the user-facing app against a fresh private workspace; verification databases remain excluded from source control. Never import those outcomes as real business metrics.

Scale stage, not deployed: schedule vLLM-compatible GPU resources, verify model/quantization kernels, move state to PostgreSQL with migration tooling, externalize authentication and sessions, add per-owner row isolation, implement distributed admission/queueing, configure an authenticated TLS proxy with allowed host settings, and rerun evaluations and sustained load tests. Do not increase Uvicorn workers with the current per-process inference lock. Platform integrations require approved credentials, explicit permissions and API terms review; automated submission is not part of this product.
