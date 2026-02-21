# TCShop & ADP Demo Repo

AI agents and tooling on **Tencent Cloud Agent Development Platform (ADP)**. Includes a workflow-based TCShop support chatbot, an Olist + retail images agent (KB + BigQuery), **BigQuery** (Olist e-commerce) data and scripts, and an **MCP BigQuery** server for ADP/Cursor.

## Agents

Each agent has its own README with setup, prompts, and how to run.

| Agent | Description | README |
|-------|-------------|--------|
| **TCShop Support** | Workflow chatbot: intent → KB QA / PII / agent transfer (WeCom) | [agents/tcshop-support/README.md](agents/tcshop-support/README.md) |
| **Olist + Retail** | Dual-source: KB (retail images + mapping) + BigQuery (Olist e-commerce) | [agents/olist-retail/README.md](agents/olist-retail/README.md) |

Shared code: `web_chat.py`, `chatbot_workflow.py` (use the ADP app / AppKey for the agent you want). Operations (knowledge base, prompts, analytics) live under `operations/`.

**Deployment:**
- **TCShop (Lighthouse + web app):** [Terraform](terraform/) provisions a Lighthouse instance and deploys the Flask chat app — see [agents/tcshop-support](agents/tcshop-support/README.md#deployment).
- **Olist (MCP BigQuery):** The Olist agent uses an [MCP BigQuery](agents/olist-retail/README.md#deployment-terraform-lighthouse-mcp-bigquery) server (optional; can run on the same Lighthouse or via a standalone script).

## Architecture (TCShop workflow)

```
User → Web Chat UI (Flask) → WebSocket → ADP Workflow → Response
                                              │
                              ┌───────────────┼───────────────┐
                              ▼               ▼               ▼
                         Intent Classifier   Knowledge QA   Agent Transfer
                         (LLM: AGENT/PII/BOT) (RAG)        (WeCom Plugin)
```

- **TCShop:** Terraform provisions Lighthouse and deploys the web app (chat UI on port 80). No BigQuery.
- **Olist:** The Olist agent uses **MCP BigQuery** (port 8080) to query the Olist dataset; MCP can be deployed on the same Lighthouse or separately.

## Repository structure

```
tcshop-demo/
├── README.md                # This file — overview and index of agents
├── agents/                  # One folder per agent (each with its own README)
│   ├── tcshop-support/      # TCShop workflow chatbot
│   │   └── README.md
│   └── olist-retail/        # Olist + retail images (KB + BigQuery)
│       └── README.md
├── web_chat.py              # Flask web chat UI (local + production)
├── chatbot_workflow.py      # CLI chat client (WebSocket + async API)
├── requirements.txt         # Python dependencies
├── data/                    # Retail images, mapping CSV; Olist CSVs (olist-data/)
├── deploy/                  # Standalone deploy scripts
│   └── deploy_to_tencent.sh    # Deploy MCP BigQuery to Lighthouse (SSH + Docker)
├── docs/                    # Cross-cutting docs (MCP, LTM, etc.)
├── operations/              # Shared: knowledge base, prompts, analytics
│   ├── README.md
│   ├── knowledgebase/       # ADP KB upload, retail_kb_diff; tcshop_html/ = user-populated HTML
│   ├── prompts/             # ADP prompt templates (per-agent prompts linked from agents/)
│   └── analytics/           # Conversation classification & analytics
├── testing/                 # Evaluations and end-to-end tests
│   ├── README.md
│   ├── evaluation.py       # Eval toolkit (generate, run, report)
│   ├── generate_eval_xlsx.py
│   ├── test_workflow.py     # End-to-end workflow scenarios
│   └── ...
└── terraform/               # TCShop: Lighthouse + Flask web app (see agents/tcshop-support)
    ├── main.tf
    ├── variables.tf
    ├── setup.sh
    ├── deploy.sh
    └── terraform.tfvars.example
```

Create `.env` in the repo root (not committed) with `TENCENT_SECRET_ID`, `TENCENT_SECRET_KEY`, `ADP_APP_KEY`, `ADP_REGION`. For Olist MCP, `googlekey.json` (not committed) is used by the deploy script.

## What each script does

| Script | Purpose |
|--------|--------|
| **web_chat.py** | Flask app that serves the chat UI and talks to ADP via WebSocket. Run locally or on Lighthouse (behind nginx). |
| **chatbot_workflow.py** | CLI to chat with the ADP bot: `ws-chat` (WebSocket), `run "question"` (async API). |
| **deploy/deploy_to_tencent.sh** | **Olist (MCP):** Standalone script to deploy MCP BigQuery only. Creates `~/mcp-bq` on the server, uploads `googlekey.json`, runs the `timoschd/mcp-server-bigquery` Docker container on port 8080. Use when you already have a Lighthouse instance. |
| **terraform/deploy.sh** | **TCShop:** Full deploy: Terraform (Lighthouse + firewall), SSH, upload app + `.env`, run `setup.sh`. Optionally, if `googlekey.json` is present, also deploys MCP BigQuery (for Olist) on the same server. |
| **terraform/setup.sh** | Post-provisioning: installs Python, nginx, Docker, creates `/opt/tcshop-chatbot` and `~/mcp-bq`, venv, systemd for Flask app, nginx. |
| **operations/knowledgebase/adp_knowledgebase.py** | Creates/updates ADP knowledge base; uploads a directory of documents (e.g. HTML) to ADP. TCShop help content: put your HTML in `operations/knowledgebase/tcshop_html/` and upload with `upload-dir`. |
| **testing/test_workflow.py** | End-to-end tests: runs multiple chat scenarios (greeting, QA, PII, agent transfer, etc.) against the published ADP app. |
| **testing/evaluation.py** | Evaluation toolkit: `generate` (build eval set), `run` (call bot, collect replies), `report` (scores). |
| **testing/generate_eval_xlsx.py** | Builds an ADP-compatible evaluation XLSX from the eval set. |

## ADP workflow (short)

1. **Intent Classifier** — classifies each message as AGENT / PII / BOT / GOODBYE.
2. **Routing** — AGENT → option card; PII → explanation + option; BOT → Knowledge QA (RAG); GOODBYE → farewell.
3. **Knowledge QA** — RAG over uploaded help documents (HTML or other docs you add to the KB).
4. **Agent Transfer** — WeCom plugin notifies support agents.

## BigQuery and MCP (Olist agent only)

Used only by the [Olist + Retail agent](agents/olist-retail/README.md):

- **Dataset:** Olist e-commerce data (e.g. project `e-commerce-488012`, dataset `olist_data`, location `US`). Load via `operations/data/kaggle_to_gcp.py` (see operations/data/README.md) or your own pipeline.
- **MCP BigQuery server:** Runs in Docker on Lighthouse (port 8080). Terraform vars `bq_project`, `bq_datasets`, `bq_location`, or `deploy/deploy_to_tencent.sh`. Used by the Olist agent (MCP plugin) or Cursor. See **docs/MCP_BIGQUERY_TEST.md**.

## Quick start — local

```bash
git clone <repo-url>
cd tcshop-demo   # or your repo directory
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Create `.env` with `TENCENT_SECRET_ID`, `TENCENT_SECRET_KEY`, `ADP_APP_KEY`, `ADP_REGION`. Then:

```bash
python web_chat.py
```

Open http://localhost:5000.

## Deployment

### TCShop: Terraform (Lighthouse + web app)

Provisions a Lighthouse instance and deploys the Flask chat app for the **TCShop Support** agent. See [agents/tcshop-support/README.md](agents/tcshop-support/README.md#deployment).

1. `cd terraform && cp terraform.tfvars.example terraform.tfvars`
2. Edit `terraform.tfvars` (credentials, instance name).
3. Run `./deploy.sh` (Terraform apply, upload app, run setup.sh).

Result: Chat UI on port 80. Set `ADP_APP_KEY` in `.env` to the **TCShop** application. No `googlekey.json` needed for TCShop-only.

### Olist: MCP BigQuery (optional)

The **Olist + Retail** agent needs an MCP BigQuery server to run BigQuery queries. You can:

- **Same server:** Put `googlekey.json` in the repo root before running `terraform/deploy.sh`; setup will also deploy the MCP BigQuery container on the same Lighthouse (port 8080).
- **Existing server:** Deploy MCP only to an existing Lighthouse:
  ```bash
  ./deploy/deploy_to_tencent.sh ubuntu@<LIGHTHOUSE_IP>
  ```
  Requires `googlekey.json` in the repo root. See [agents/olist-retail/README.md](agents/olist-retail/README.md).

## Environment variables

| Variable | Required | Description |
|----------|----------|-------------|
| `TENCENT_SECRET_ID` | Yes | Tencent Cloud API SecretId |
| `TENCENT_SECRET_KEY` | Yes | Tencent Cloud API SecretKey |
| `ADP_APP_KEY` | Yes | Published ADP application AppKey |
| `ADP_REGION` | No | API region (default: `ap-jakarta`) |
| `GOOGLE_APPLICATION_CREDENTIALS` | Olist agent (BQ/MCP) | Path to GCP service account JSON (e.g. `./googlekey.json`) |

## Testing

```bash
python testing/test_workflow.py          # All scenarios
python testing/test_workflow.py --list   # List scenarios
python testing/evaluation.py generate
python testing/evaluation.py run
python testing/evaluation.py report
```

Publish the workflow in ADP before running tests.

## More details

- **Agents:** [agents/tcshop-support/README.md](agents/tcshop-support/README.md), [agents/olist-retail/README.md](agents/olist-retail/README.md)
- **Knowledge base & operations:** [operations/README.md](operations/README.md), `operations/knowledgebase/`
- **Evaluation / judge:** [testing/EVAL_SET_JUDGE_README.md](testing/EVAL_SET_JUDGE_README.md)
- **MCP BigQuery (Cursor, ADP, curl):** `docs/MCP_BIGQUERY_TEST.md` (if present)
- **Long-term memory demo:** [docs/LONG_TERM_MEMORY_DEMO.md](docs/LONG_TERM_MEMORY_DEMO.md)