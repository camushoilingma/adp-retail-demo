# Prompts

ADP prompt templates. Which file to use depends on the agent:

| Prompt file | Agent | Description |
|-------------|--------|-------------|
| `adp_system_prompt.txt` | [TCShop Support](../../agents/tcshop-support/README.md) | System / KB prompt for workflow chatbot |
| `adp_judge_prompt.txt` | (shared) | Judge for evaluation; use in ADP Evaluation |
| `olist_agent_with_kb_prompt.txt` | [Olist + Retail](../../agents/olist-retail/README.md) | Agent prompt: KB (images + mapping) + BigQuery (Olist) |

Copy the contents into the corresponding ADP application (Agent / Workflow node or Evaluation Judge).
