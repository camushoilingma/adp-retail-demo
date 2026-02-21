# Olist + Retail Images Agent

ADP agent that answers from two sources: a **knowledge base** (retail product images + mapping) and **BigQuery** (Olist e-commerce dataset). Use the KB plugin for image/mapping questions and the Olist BigQuery plugin for orders, customers, products, and metrics.

## What it does

- **Retail images & mapping** — “Do we have an image for product X?”, “Which products in class 1000?”, filename ↔ class_id / product_id (via KB Q&A plugin).
- **Olist e-commerce** — Orders, customers, reviews, product catalog, aggregations (via Olist BigQuery plugin).

## How to run

Use the **Olist + retail** application in ADP (separate from TCShop support). Configure the agent with the prompt below and attach:

- **Knowledge base** — shared KB with 100 retail images + `retail_images_mapping.csv` (see [Knowledge base setup](#knowledge-base-setup)).
- **Plugin** — Olist BigQuery (execute-query) for `e-commerce-488012.olist_data.*_dataset` tables.

Chat via the ADP chat UI, or point `web_chat.py` / `chatbot_workflow.py` at this app’s AppKey if you use it as the backend.

## Prompt

Use this prompt in the ADP agent (copy from repo):

**Path:** `operations/prompts/olist_agent_with_kb_prompt.txt`

It defines the two data sources, when to call KB vs BigQuery, and limitations (no invented image URLs, use stated file counts).

## Knowledge base setup

1. **Images** — 100 JPGs in `data/retail_images_flat/` (filenames like `1000-1008.jpg` = class_id–product_id).
2. **Mapping** — `data/retail_images_mapping.csv` (columns: filename, class_id, product_id), 100 rows.

Upload to the **shared** knowledge base (KnowledgeBizId from ADP shareCenter):

```bash
# Upload images
python operations/knowledgebase/adp_knowledgebase.py upload-dir data/retail_images_flat \
  --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID

# Upload mapping (CSV; XLSX may fail ADP validation)
python operations/knowledgebase/adp_knowledgebase.py upload data/retail_images_mapping.csv \
  --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID
```

To **replace** the KB (delete all, then upload 100 images + CSV):

```bash
python operations/knowledgebase/adp_knowledgebase.py delete-all-docs --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID
python operations/knowledgebase/adp_knowledgebase.py upload-dir data/retail_images_flat --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID
python operations/knowledgebase/adp_knowledgebase.py upload data/retail_images_mapping.csv --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID
```

**Sync check / upload missing images:**

```bash
python operations/knowledgebase/retail_kb_diff.py --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID --upload-missing
```

## Data and scripts

| Item | Path / script |
|------|----------------|
| Retail images | `data/retail_images_flat/` (100 .jpg) |
| Mapping | `data/retail_images_mapping.csv` |
| Olist data (BigQuery) | Load via `operations/data/kaggle_to_gcp.py` (see operations/data/README.md) or your own pipeline |
| Flatten retail dataset | `flatten_retail_images.py` (from Hugging Face `blamm/retail_visual_rag_pipeline`) |
| Download retail dataset | `download_retail_dataset.py` |

## Deployment (MCP BigQuery)

**Olist uses MCP BigQuery only** (no separate Terraform for Olist). Terraform in this repo is for **TCShop** (Lighthouse + web app). For the Olist agent you need an MCP BigQuery server:

- **Option A — Same Lighthouse as TCShop:** Put `googlekey.json` in the repo root and run `terraform/deploy.sh`; setup will also deploy the MCP BigQuery container (port 8080) on that server.
- **Option B — Existing server:** Deploy MCP only: `./deploy/deploy_to_tencent.sh ubuntu@<LIGHTHOUSE_IP>`. Requires `googlekey.json` in the repo root.

Then point the Olist ADP app’s MCP plugin at that server. See [Main README — Olist: MCP BigQuery](../../README.md#olist-mcp-bigquery-optional).

## More

- Main repo: [README.md](../../README.md)
- KB upload details: [operations/knowledgebase/](../../operations/knowledgebase/) (e.g. `adp_knowledgebase.py` docstring)
- BigQuery / MCP: [docs/MCP_BIGQUERY_TEST.md](../../docs/MCP_BIGQUERY_TEST.md) (if present)
