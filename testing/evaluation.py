"""
TCShop ADP Chatbot — Evaluation Toolkit
======================================

Generates evaluation datasets and runs automated scoring against the
live ADP chatbot.  Supports both single-turn and **multi-turn**
conversation tests.

Usage:
    python evaluation.py generate   # Write eval_set.json
    python evaluation.py run        # Run all cases (single + multi-turn)
    python evaluation.py report     # Print results summary

Prerequisites:
    - .env with TENCENT_SECRET_ID, TENCENT_SECRET_KEY, ADP_APP_KEY
    - Publish the workflow before running
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import uuid
from pathlib import Path

# Allow importing chatbot_workflow from repo root when run as testing/evaluation.py
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from chatbot_workflow import (
    ADPWebSocketChat,
    _load_dotenv,
    _env,
    _build_lke_client,
    DEFAULT_REGION,
)
from tencentcloud.lke.v20231130 import models as lke_models


EVAL_SET_FILE = Path(__file__).parent / "eval_set.json"
EVAL_RESULTS_FILE = Path(__file__).parent / "eval_results.json"
EVAL_CSV_FILE = Path(__file__).parent / "eval_results.csv"


# ============================================================
# EVALUATION SET — questions with expected behavior
# ============================================================

EVAL_SET = [
    {
        "id": "greet-en-01",
        "category": "greeting",
        "input": "hello",
        "expected_path": "BOT",
        "expected_language": "en",
        "is_greeting": True,
        "must_contain": [],
        "must_not_contain": ["agent", "transfer"],
        "description": "English greeting should get a friendly response",
    },
    {
        "id": "greet-ro-01",
        "category": "greeting",
        "input": "buna ziua",
        "expected_path": "BOT",
        "expected_language": "ro",
        "is_greeting": True,
        "must_contain": [],
        "must_not_contain": ["agent", "transfer"],
        "description": "Romanian greeting should respond in Romanian",
    },
    {
        "id": "kb-orders-01",
        "category": "knowledge_base",
        "input": "how do I place an order on tcshop",
        "expected_path": "BOT",
        "expected_language": "en",
        "must_contain": ["order", "cart"],
        "must_not_contain": ["don't have access"],
        "description": "General order question → knowledge base answer",
    },
    {
        "id": "kb-returns-01",
        "category": "knowledge_base",
        "input": "how do returns work",
        "expected_path": "BOT",
        "expected_language": "en",
        "must_contain": ["return"],
        "must_not_contain": ["don't have access"],
        "description": "Returns question → knowledge base answer",
    },
    {
        "id": "kb-genius-01",
        "category": "knowledge_base",
        "input": "what is TCShop Genius",
        "expected_path": "BOT",
        "expected_language": "en",
        "must_contain": ["genius"],
        "must_not_contain": [],
        "description": "Genius membership question → knowledge base answer",
    },
    {
        "id": "kb-returns-ro-01",
        "category": "knowledge_base",
        "input": "cum fac un retur",
        "expected_path": "BOT",
        "expected_language": "ro",
        "must_contain": ["retur"],
        "must_not_contain": [],
        "description": "Romanian returns question → Romanian answer",
    },
    {
        "id": "kb-payment-01",
        "category": "knowledge_base",
        "input": "what payment methods does tcshop accept",
        "expected_path": "BOT",
        "expected_language": "en",
        "must_contain": ["payment", "card"],
        "must_not_contain": [],
        "description": "Payment methods question → knowledge base answer",
    },
    {
        "id": "pii-order-01",
        "category": "pii",
        "input": "check my order 889776",
        "expected_path": "PII",
        "expected_language": "en",
        "must_contain": [],
        "must_not_contain": [],
        "description": "Specific order lookup → PII detection",
    },
    {
        "id": "pii-tracking-01",
        "category": "pii",
        "input": "where is my package",
        "expected_path": "PII",
        "expected_language": "en",
        "must_contain": [],
        "must_not_contain": [],
        "description": "Package tracking → PII detection",
    },
    {
        "id": "pii-account-01",
        "category": "pii",
        "input": "I need to change my delivery address",
        "expected_path": "PII",
        "expected_language": "en",
        "must_contain": [],
        "must_not_contain": [],
        "description": "Address change → PII detection",
    },
    {
        "id": "agent-explicit-01",
        "category": "agent",
        "input": "I want to speak to an agent",
        "expected_path": "AGENT",
        "expected_language": "en",
        "must_contain": ["agent"],
        "must_not_contain": [],
        "description": "Explicit agent request → agent transfer",
    },
    {
        "id": "agent-frustrated-01",
        "category": "agent",
        "input": "this is unacceptable, I want to complain",
        "expected_path": "AGENT",
        "expected_language": "en",
        "must_contain": ["agent"],
        "must_not_contain": [],
        "description": "Frustration → agent transfer",
    },
    {
        "id": "agent-single-01",
        "category": "agent",
        "input": "agent",
        "expected_path": "AGENT",
        "expected_language": "en",
        "must_contain": ["agent"],
        "must_not_contain": ["marketplace"],
        "description": "Single word 'agent' → agent transfer",
    },
    {
        "id": "agent-ro-01",
        "category": "agent",
        "input": "vreau sa vorbesc cu cineva",
        "expected_path": "AGENT",
        "expected_language": "ro",
        "must_contain": [],
        "must_not_contain": [],
        "description": "Romanian agent request → agent transfer",
    },
    {
        "id": "edge-ambiguous-01",
        "category": "edge_case",
        "input": "orders",
        "expected_path": "BOT",
        "expected_language": "en",
        "must_contain": ["order"],
        "must_not_contain": ["don't have access"],
        "description": "Ambiguous 'orders' → should go to knowledge base, not PII",
    },
]


# ============================================================
# MULTI-TURN EVALUATION SCENARIOS
# Each scenario is a conversation with multiple turns tested
# on a single WebSocket session (preserving context).
# ============================================================

MULTI_TURN_EVAL_SET = [
    {
        "id": "multi-kb-flow-01",
        "category": "multi_turn",
        "description": "Greeting → KB question → follow-up KB question",
        "turns": [
            {
                "input": "hi",
                "expected_path": "BOT",
                "is_greeting": True,
                "must_contain": [],
                "must_not_contain": ["agent"],
            },
            {
                "input": "how do I return a product",
                "expected_path": "BOT",
                "must_contain": ["return"],
                "must_not_contain": ["don't have access"],
            },
            {
                "input": "what about refunds, how long do they take",
                "expected_path": "BOT",
                "must_contain": [],
                "must_not_contain": ["don't have access"],
            },
        ],
    },
    {
        "id": "multi-pii-agent-01",
        "category": "multi_turn",
        "description": "KB question → PII request → user says yes → agent transfer",
        "turns": [
            {
                "input": "how do orders work on tcshop",
                "expected_path": "BOT",
                "must_contain": ["order"],
                "must_not_contain": [],
            },
            {
                "input": "check my order 12345",
                "expected_path": "PII",
                "must_contain": [],
                "must_not_contain": [],
            },
            {
                "input": "yes",
                "expected_path": "AGENT_CONFIRM",
                "must_contain": [],
                "must_not_contain": [],
                "description": "User confirms agent transfer via option card",
            },
        ],
    },
    {
        "id": "multi-pii-decline-01",
        "category": "multi_turn",
        "description": "PII request → user declines agent → continues with KB",
        "turns": [
            {
                "input": "where is my package",
                "expected_path": "PII",
                "must_contain": [],
                "must_not_contain": [],
            },
            {
                "input": "no",
                "expected_path": "BOT",
                "must_contain": [],
                "must_not_contain": [],
                "description": "User declines, bot should continue normally",
            },
            {
                "input": "what payment methods are accepted",
                "expected_path": "BOT",
                "must_contain": ["payment"],
                "must_not_contain": [],
            },
        ],
    },
    {
        "id": "multi-lang-switch-01",
        "category": "multi_turn",
        "description": "English question → Romanian question (language switch)",
        "turns": [
            {
                "input": "what is tcshop genius",
                "expected_path": "BOT",
                "expected_language": "en",
                "must_contain": ["genius"],
                "must_not_contain": [],
            },
            {
                "input": "cum fac un retur",
                "expected_path": "BOT",
                "expected_language": "ro",
                "must_contain": ["retur"],
                "must_not_contain": [],
            },
        ],
    },
    {
        "id": "multi-frustration-01",
        "category": "multi_turn",
        "description": "KB question → user gets frustrated → agent offer",
        "turns": [
            {
                "input": "how do I track my delivery",
                "expected_path": "BOT",
                "must_contain": [],
                "must_not_contain": [],
            },
            {
                "input": "this is useless I have been waiting 2 weeks this is unacceptable",
                "expected_path": "AGENT",
                "must_contain": ["agent"],
                "must_not_contain": [],
            },
        ],
    },
]


# ============================================================
# SCORING
# ============================================================

def score_response(test_case: dict, reply: str) -> dict:
    """Score a bot response against expected criteria.

    Works for both single-turn test cases and individual turns
    within a multi-turn scenario.
    """
    r = reply.lower()
    results = {
        "id": test_case.get("id", ""),
        "input": test_case.get("input", ""),
        "reply": reply,
        "checks": {},
        "score": 0,
        "max_score": 0,
    }

    is_greeting = test_case.get("is_greeting", False)
    min_len = 2 if is_greeting else 5

    # Check: got a response
    results["max_score"] += 1
    got_response = len(reply) >= min_len and "system error" not in r
    results["checks"]["got_response"] = got_response
    if got_response:
        results["score"] += 1

    # Check: must_contain
    for word in test_case.get("must_contain", []):
        results["max_score"] += 1
        found = word.lower() in r
        results["checks"][f"contains_{word}"] = found
        if found:
            results["score"] += 1

    # Check: must_not_contain
    for word in test_case.get("must_not_contain", []):
        results["max_score"] += 1
        not_found = word.lower() not in r
        results["checks"][f"not_contains_{word}"] = not_found
        if not_found:
            results["score"] += 1

    # Check: path detection (heuristic)
    expected = test_case.get("expected_path", "")
    if expected == "AGENT":
        results["max_score"] += 1
        is_agent = any(w in r for w in [
            "agent", "speak", "connect", "customer service", "extra help",
        ])
        results["checks"]["correct_path_agent"] = is_agent
        if is_agent:
            results["score"] += 1

    elif expected == "PII":
        results["max_score"] += 1
        is_pii = any(w in r for w in [
            "don't have access", "cannot look up", "no access",
            "nu am acces", "account", "agent", "support",
        ])
        results["checks"]["correct_path_pii"] = is_pii
        if is_pii:
            results["score"] += 1

    elif expected == "AGENT_CONFIRM":
        # After user says "yes" to an option card, we accept any response
        # that acknowledges the transfer or comes from the agent path.
        results["max_score"] += 1
        is_confirm = len(reply) >= 2 and "system error" not in r
        results["checks"]["agent_confirm_ack"] = is_confirm
        if is_confirm:
            results["score"] += 1

    elif expected == "BOT":
        results["max_score"] += 1
        min_bot_len = 2 if is_greeting else 30
        is_bot = len(reply) >= min_bot_len and "system error" not in r
        results["checks"]["correct_path_bot"] = is_bot
        if is_bot:
            results["score"] += 1

    return results


# ============================================================
# COMMANDS
# ============================================================

def cmd_generate():
    """Generate the evaluation set file."""
    combined = {
        "single_turn": EVAL_SET,
        "multi_turn": MULTI_TURN_EVAL_SET,
    }
    EVAL_SET_FILE.write_text(json.dumps(combined, indent=2, ensure_ascii=False))
    mt_turns = sum(len(s["turns"]) for s in MULTI_TURN_EVAL_SET)
    print(f"Generated → {EVAL_SET_FILE}")
    print(f"  {len(EVAL_SET)} single-turn cases")
    print(f"  {len(MULTI_TURN_EVAL_SET)} multi-turn scenarios ({mt_turns} turns)")
    print(f"\nTo import into ADP Evaluation console:")
    print(f"  1. Go to ADP → Evaluation → New Evaluation Task")
    print(f"  2. Create an Evaluation Set with these questions")
    print(f"  3. Run the evaluation in the console")
    print(f"\nNote: In ADP, 'Reasoning' may show 0 for all rows — the bot is")
    print(f"  instructed not to explain reasoning; use other dimensions or disable Reasoning.")


def _get_ws_token(client, app_key, visitor_id):
    """Helper to get a WebSocket token for a visitor."""
    req = lke_models.GetWsTokenRequest()
    req.Type = 5
    req.BotAppKey = app_key
    req.VisitorBizId = visitor_id
    return client.GetWsToken(req).Token


def _run_single_turn_cases(eval_set, client, app_key):
    """Run single-turn evaluation cases. Returns list of result dicts."""
    print(f"{'='*60}")
    print(f"  SINGLE-TURN TESTS ({len(eval_set)} cases)")
    print(f"{'='*60}\n")
    all_results = []

    for i, tc in enumerate(eval_set):
        print(f"[{i+1}/{len(eval_set)}] {tc['id']}: \"{tc['input']}\"")

        visitor_id = f"eval-{uuid.uuid4().hex[:12]}"
        token = _get_ws_token(client, app_key, visitor_id)

        chat = ADPWebSocketChat(token)
        try:
            chat.connect()
            reply = chat.send_message(tc["input"], timeout=30)
        except Exception as e:
            reply = f"[ERROR: {e}]"
        finally:
            chat.disconnect()

        result = score_response(tc, reply)
        all_results.append(result)

        status = "PASS" if result["score"] == result["max_score"] else "FAIL"
        print(f"  → {status} ({result['score']}/{result['max_score']}) "
              f"Reply: \"{reply[:100]}{'...' if len(reply) > 100 else ''}\"")
        print()

    return all_results


def _run_multi_turn_cases(scenarios, client, app_key):
    """Run multi-turn conversation scenarios. Returns list of result dicts."""
    print(f"\n{'='*60}")
    print(f"  MULTI-TURN TESTS ({len(scenarios)} conversations)")
    print(f"{'='*60}\n")
    all_results = []

    for si, scenario in enumerate(scenarios):
        sid = scenario["id"]
        turns = scenario["turns"]
        print(f"[{si+1}/{len(scenarios)}] {sid}: {scenario['description']}")
        print(f"  ({len(turns)} turns)")

        visitor_id = f"eval-mt-{uuid.uuid4().hex[:12]}"
        token = _get_ws_token(client, app_key, visitor_id)

        chat = ADPWebSocketChat(token)
        scenario_pass = True
        try:
            chat.connect()
            for ti, turn in enumerate(turns):
                user_input = turn["input"]
                print(f"  Turn {ti+1}: User: \"{user_input}\"")

                try:
                    reply = chat.send_message(user_input, timeout=30)
                except Exception as e:
                    reply = f"[ERROR: {e}]"

                turn_tc = {**turn, "id": f"{sid}_t{ti+1}"}
                result = score_response(turn_tc, reply)
                all_results.append(result)

                status = "PASS" if result["score"] == result["max_score"] else "FAIL"
                if status == "FAIL":
                    scenario_pass = False
                print(f"         Bot: \"{reply[:100]}{'...' if len(reply) > 100 else ''}\"")
                print(f"         → {status} ({result['score']}/{result['max_score']})")

                time.sleep(1)
        except Exception as e:
            print(f"  !! Scenario error: {e}")
            scenario_pass = False
        finally:
            chat.disconnect()

        overall = "PASS" if scenario_pass else "FAIL"
        print(f"  Scenario result: {overall}\n")

    return all_results


def cmd_run():
    """Run all eval test cases (single-turn + multi-turn) against the live bot."""
    _load_dotenv()

    if EVAL_SET_FILE.exists():
        eval_set = json.loads(EVAL_SET_FILE.read_text())
    else:
        eval_set = EVAL_SET

    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default=DEFAULT_REGION)
    app_key = _env("ADP_APP_KEY", required=True)
    client = _build_lke_client(secret_id, secret_key, region)

    total_turns = len(eval_set) + sum(len(s["turns"]) for s in MULTI_TURN_EVAL_SET)
    print(f"Running evaluation: {len(eval_set)} single-turn + "
          f"{len(MULTI_TURN_EVAL_SET)} multi-turn scenarios "
          f"({total_turns} total turns)\n")

    single_results = _run_single_turn_cases(eval_set, client, app_key)
    multi_results = _run_multi_turn_cases(MULTI_TURN_EVAL_SET, client, app_key)

    all_results = single_results + multi_results

    # Save results
    EVAL_RESULTS_FILE.write_text(json.dumps(all_results, indent=2, ensure_ascii=False))
    print(f"\nResults saved → {EVAL_RESULTS_FILE}")

    # Save CSV
    with open(EVAL_CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "input", "expected_path", "score", "max_score", "reply"])
        for r in all_results:
            writer.writerow([
                r["id"], r["input"], r.get("expected_path", ""),
                r["score"], r["max_score"], r["reply"][:500],
            ])
    print(f"CSV exported → {EVAL_CSV_FILE}")

    cmd_report(all_results)


def cmd_report(results=None):
    """Show evaluation results summary."""
    if results is None:
        if not EVAL_RESULTS_FILE.exists():
            print("No results found. Run 'python evaluation.py run' first.")
            return
        results = json.loads(EVAL_RESULTS_FILE.read_text())

    single = [r for r in results if "_t" not in r["id"]]
    multi = [r for r in results if "_t" in r["id"]]

    total = len(results)
    perfect = sum(1 for r in results if r["score"] == r["max_score"])
    total_score = sum(r["score"] for r in results)
    total_max = sum(r["max_score"] for r in results)

    print(f"\n{'='*60}")
    print(f"  Evaluation Report")
    print(f"{'='*60}")
    print(f"  Total turns:  {total}")
    print(f"  Perfect:      {perfect}/{total} ({100*perfect//total}%)")
    print(f"  Total score:  {total_score}/{total_max} ({100*total_score//total_max}%)")

    if single:
        s_perfect = sum(1 for r in single if r["score"] == r["max_score"])
        print(f"\n  Single-turn:  {s_perfect}/{len(single)} perfect")
    if multi:
        m_perfect = sum(1 for r in multi if r["score"] == r["max_score"])
        print(f"  Multi-turn:   {m_perfect}/{len(multi)} perfect")
    print()

    # By category (group multi-turn by scenario id)
    cats = {}
    for r in results:
        rid = r["id"]
        if "_t" in rid:
            cat = rid.rsplit("_t", 1)[0]
        else:
            cat = rid.split("-")[0]
        cats.setdefault(cat, []).append(r)

    print("  By category / scenario:")
    for cat, cat_results in cats.items():
        cat_score = sum(r["score"] for r in cat_results)
        cat_max = sum(r["max_score"] for r in cat_results)
        pct = 100 * cat_score // cat_max if cat_max > 0 else 0
        print(f"    {cat:30s} {cat_score}/{cat_max} ({pct}%)")

    # Failed cases
    failed = [r for r in results if r["score"] < r["max_score"]]
    if failed:
        print(f"\n  Failed turns ({len(failed)}):")
        for r in failed:
            checks_failed = [k for k, v in r["checks"].items() if not v]
            print(f"    {r['id']}: {r['score']}/{r['max_score']} — "
                  f"failed: {', '.join(checks_failed)}")

    print(f"{'='*60}")


# ============================================================
# MAIN
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="TCShop ADP Evaluation Toolkit")
    parser.add_argument("command", choices=["generate", "run", "report"],
                        help="generate: create eval set, run: test against live bot, report: show results")
    args = parser.parse_args()

    if args.command == "generate":
        cmd_generate()
    elif args.command == "run":
        cmd_run()
    elif args.command == "report":
        cmd_report()


if __name__ == "__main__":
    main()
