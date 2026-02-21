# Operations

Shared scripts and assets for ADP agents: knowledge base upload, prompts, and analytics. Each **agent** has its own README under `agents/` (e.g. [agents/tcshop-support/](../agents/tcshop-support/README.md), [agents/olist-retail/](../agents/olist-retail/README.md)) that references these operations.

## knowledgebase/

- **adp_knowledgebase.py** — Create/update ADP knowledge base and upload documents (HTML, PDF, etc.).
- **retail_kb_diff.py** — Compare ADP KB with local retail images/CSV; optionally upload missing files.
- **tcshop_html/** — **User-populated.** Add your TCShop help content (HTML files) here. The repo does not ship with content; you add the HTML you want in the knowledge base.

Upload TCShop help content to ADP from repo root:

```bash
python operations/knowledgebase/adp_knowledgebase.py upload-dir operations/knowledgebase/tcshop_html
```

## prompts/

Prompt files used by agents (see `agents/<name>/README.md` for which prompt goes with which agent):

| File | Agent | Use |
|------|--------|-----|
| **adp_system_prompt.txt** | TCShop Support | Knowledge QA and intent classifier. Copy into ADP console. |
| **adp_judge_prompt.txt** | (shared) | Evaluation judge. Use in ADP Evaluation → Judge prompt. |
| **olist_agent_with_kb_prompt.txt** | Olist + Retail | Agent prompt: KB (retail images + mapping) + BigQuery (Olist). |

## analytics/

- **classify_conversations.py** — Suggest categories for uncategorized ADP sessions (session IDs in a file).
- **populate_dissatisfied.py** — Run conversations and rate messages to populate Message Rating / Dissatisfied Q&As.
- **adp_categorize.py** — Manage ADP conversation categories via API.

All scripts that need Tencent/ADP credentials load `.env` from the **repo root**.
