# Testing & Evaluation

End-to-end workflow tests and evaluation toolkit for the TCShop ADP chatbot.

## End-to-end tests

- **test_workflow.py** — 15 scenarios (greeting, KB, PII, agent transfer, language, goodbye, etc.).

Run from repo root:

```bash
python testing/test_workflow.py
python testing/test_workflow.py --scenario 5
python testing/test_workflow.py --list
```

## Evaluation

- **evaluation.py** — Generate eval set, run against live bot, report results.
- **generate_eval_xlsx.py** — Build ADP-compatible evaluation XLSX with `reference_output` and `judge_criteria`.
- **EVAL_SET_JUDGE_README.md** — How to run evaluations with a judge model in the ADP console.

Run from repo root:

```bash
python testing/evaluation.py generate
python testing/evaluation.py run
python testing/evaluation.py report
python testing/generate_eval_xlsx.py   # → testing/eval_set_adp.xlsx
```

Outputs: `eval_set.json`, `eval_results.json`, `eval_results.csv`, `eval_set_adp.xlsx` (all in this directory).

## templates/

ADP evaluation set XLSX templates (e.g. for column format reference).
