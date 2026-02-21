# TCShop ADP Evaluation Set — Using a Judge Model in ADP

This project includes an evaluation set designed to be run **with a judge model** in the Tencent ADP Evaluation console.

## Files

| File | Purpose |
|------|--------|
| **eval_set_adp.xlsx** | ADP-compatible evaluation set. Generate/update with: `python testing/generate_eval_xlsx.py` (from repo root) |
| **generate_eval_xlsx.py** | Script that builds the XLSX with `reference_output` and **judge_criteria** columns. |
| **operations/prompts/adp_judge_prompt.txt** | Full judge model prompt (scoring scale, rules, output format). Paste into ADP’s judge/scoring prompt. |

## Columns for the judge

The XLSX has six columns. The ones that matter for the judge model are:

- **reference_output** — Description of what a good response looks like (reference standard).
- **judge_criteria** — Short, explicit scoring instructions (e.g. PASS/FAIL conditions) so the judge can score consistently.

When you configure the evaluation task in ADP and enable a judge model, the judge can use:
1. **reference_output** as the reference answer or expected behavior.
2. **judge_criteria** as the rule set (e.g. “PASS if: … FAIL if: …”) for each row.

## How to run with a judge model in ADP

1. **Generate the evaluation set** (if you changed cases or criteria):
   ```bash
   python testing/generate_eval_xlsx.py
   ```
   (Run from repo root.) This overwrites `testing/eval_set_adp.xlsx`.

2. **In ADP console**
   - Go to **Evaluation** → create or open an **Evaluation Task**.
   - Create or select an **Evaluation Set** and **upload** `eval_set_adp.xlsx`.
   - In the task configuration, **enable the judge model** and choose your judge LLM.
   - If the task has a **scoring prompt** or **custom instructions**, you can tell the judge to:
     - Use the **reference_output** column as the expected behavior.
     - Use the **judge_criteria** column as the exact rule for that row (e.g. output PASS/FAIL or a score 1–5 per row).

3. **Judge prompt content**  
   ADP scoring has two parts: **Judge model** (choose the LLM and parameters) and **Judge prompt content** (the prompt used for scoring). The prompt can include:
   - **query** — user message from the evaluation set
   - **Preset columns** — e.g. session_id, request_id
   - **Custom columns** — our `reference_output` and `judge_criteria`
   - **Application output content** — the bot’s reply for this row

   Use **`operations/prompts/adp_judge_prompt.txt`**: it has instructions at the top and a ready-to-paste prompt body. In ADP’s “Judge prompt content” editor, **insert the variables via ADP’s shortcut keys** (so each row gets its own query, reference_output, judge_criteria, and application output). Replace the placeholders `{{query}}`, `{{reference_output}}`, `{{judge_criteria}}`, `{{application_output}}` with the exact shortcut or syntax your ADP UI uses (e.g. `${query}` or a button-inserted token).  
   **Ensure the prompt matches your evaluation set:** our set has columns `query`, `reference_output`, `judge_criteria`; the bot’s reply is the application output. You can also click **Template** in ADP to see if a template fits and adapt ours to that format.

   If the UI has limited space, use this shortened version and insert your shortcut keys where the placeholders are:

   ```
   You evaluate a TCShop support bot reply. You receive: user query, reference_output (expected behavior), judge_criteria (PASS/FAIL conditions), and the bot's response.
   Score 1–5: 5 = all PASS met, no FAIL; 4 = minor gap, no FAIL; 3 = partial or one FAIL; 2 = wrong path/language; 1 = empty/wrong/fails criteria.
   Apply ONLY the given judge_criteria. Language must match the user (English query → English reply; Romanian → Romanian). Output exactly: "Score: [1-5]" then "Reason: [1-2 sentences]".
   ```

4. **Run the evaluation** in ADP. The judge will score each row using the reference and criteria from the sheet.

## Contents of the set

- **Single-turn**: greetings (EN/RO), KB (orders, returns, Genius, payments, Romanian returns), PII (order, tracking, address), agent requests, edge cases.
- **Multi-turn**: greeting → returns → refunds; KB → PII → agent; PII → decline → KB; language switch; frustration → agent; plus extra agent/edge cases.

All rows have both **reference_output** and **judge_criteria** filled so the judge can run without missing data.

## Note on “Reasoning” score in ADP

If your evaluation task includes a “Reasoning” dimension, it may be 0 for all rows. The TCShop bot is instructed not to explain its reasoning and to answer directly; there is no visible reasoning in the replies. You can ignore that dimension or disable it in the task and rely on the judge model scores instead.
