# TCShop Customer Support Agent

Workflow-based customer support chatbot for TCShop on Tencent Cloud ADP. Handles greetings, knowledge-base Q&A (help content), personal data requests (PII), and agent transfer (WeCom).

## What it does

- **Intent classification** — AGENT / PII / BOT / GOODBYE
- **Routing** — BOT → Knowledge QA (RAG over help docs); AGENT → option card; PII → explanation; GOODBYE → farewell
- **Knowledge QA** — RAG over uploaded help content (HTML you add to the KB)
- **Agent transfer** — WeCom plugin for handoff to human agents

## How to run

From repo root:

```bash
# Web UI
python web_chat.py
# → http://localhost:5000

# CLI (WebSocket or async API)
python chatbot_workflow.py ws-chat
python chatbot_workflow.py run "How do I return an order?"
```

Set in `.env`: `TENCENT_SECRET_ID`, `TENCENT_SECRET_KEY`, `ADP_APP_KEY`, `ADP_REGION` (optional, default `ap-jakarta`). Use the **TCShop support** application’s AppKey in ADP.

## Prompts and knowledge base

| Resource | Path |
|----------|------|
| System / KB prompt | `operations/prompts/adp_system_prompt.txt` |
| Judge (evaluation) | `operations/prompts/adp_judge_prompt.txt` |
| Help content (HTML) | `operations/knowledgebase/tcshop_html/` — **you populate this** with your HTML files; the repo does not ship with content. |

Upload your help content to the app’s knowledge base:

```bash
python operations/knowledgebase/adp_knowledgebase.py upload-dir operations/knowledgebase/tcshop_html
```

## Testing

```bash
python testing/test_workflow.py
python testing/test_workflow.py --list
```

See [testing/README.md](../testing/README.md) and [testing/EVAL_SET_JUDGE_README.md](../testing/EVAL_SET_JUDGE_README.md).

## Deployment (Lighthouse + web app)

Use the repo’s **Terraform** to provision **Lighthouse** and deploy the Flask web app for TCShop. No MCP or BigQuery.

1. See [Main README — TCShop: Terraform (Lighthouse + web app)](../../README.md#tcshop-terraform-lighthouse--web-app).
2. `cd terraform && cp terraform.tfvars.example terraform.tfvars` → edit credentials and instance name.
3. Run `./deploy.sh`. Result: chat UI on port 80.
4. Set `ADP_APP_KEY` in `.env` on the server to the **TCShop support** application.

To run **locally** only (no Terraform): [Main README — Quick start](../../README.md#quick-start--local).

## More

- Main repo: [README.md](../../README.md) — architecture, deployment, env vars
- Operations: [operations/README.md](../../operations/README.md) — knowledge base and analytics
- Long-term memory: [docs/LONG_TERM_MEMORY_DEMO.md](../../docs/LONG_TERM_MEMORY_DEMO.md)
