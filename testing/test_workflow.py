"""
End-to-end workflow tests for TCShop ADP chatbot.

Tests the full conversation flow across multiple scenarios:
  - Greeting & language detection
  - Knowledge base Q&A (BOT path)
  - PII detection (personal data requests)
  - Agent transfer flow
  - Language switching (Romanian/English)
  - Edge cases

Prerequisites:
  - Publish the latest workflow changes in the ADP console BEFORE running
  - .env file with TENCENT_SECRET_ID, TENCENT_SECRET_KEY, ADP_APP_KEY

Usage:
    python test_workflow.py              # run all tests
    python test_workflow.py --scenario 1 # run specific scenario
    python test_workflow.py --list       # list all scenarios
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

# Allow importing chatbot_workflow from repo root when run as testing/test_workflow.py
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from chatbot_workflow import (
    ADPWebSocketChat,
    _load_dotenv,
    _env,
    _build_lke_client,
    WS_ENDPOINT,
    DEFAULT_REGION,
)
from tencentcloud.lke.v20231130 import models as lke_models


PASS = "\033[92m✓ PASS\033[0m"
FAIL = "\033[91m✗ FAIL\033[0m"
WARN = "\033[93m⚠ WARN\033[0m"
BOLD = "\033[1m"
RESET = "\033[0m"


class TestRunner:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.warnings = 0
        self.total = 0

    def check(self, condition: bool, label: str, detail: str = "") -> bool:
        self.total += 1
        if condition:
            self.passed += 1
            print(f"  {PASS}  {label}")
        else:
            self.failed += 1
            print(f"  {FAIL}  {label}")
        if detail:
            print(f"         {detail}")
        return condition

    def warn(self, condition: bool, label: str, detail: str = "") -> bool:
        self.total += 1
        if condition:
            self.passed += 1
            print(f"  {PASS}  {label}")
        else:
            self.warnings += 1
            print(f"  {WARN}  {label}")
        if detail:
            print(f"         {detail}")
        return condition


def create_chat_session():
    """Create and connect a new WebSocket chat session."""
    _load_dotenv()
    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default=DEFAULT_REGION)
    app_key = _env("ADP_APP_KEY", required=True)

    client = _build_lke_client(secret_id, secret_key, region)

    visitor_id = f"test-{uuid.uuid4().hex[:12]}"
    req = lke_models.GetWsTokenRequest()
    req.Type = 5
    req.BotAppKey = app_key
    req.VisitorBizId = visitor_id
    token = client.GetWsToken(req).Token

    chat = ADPWebSocketChat(token)
    chat.connect()
    return chat


def send(chat: ADPWebSocketChat, msg: str, step: str) -> str:
    """Send a message and print the exchange."""
    print(f"  {BOLD}User:{RESET} \"{msg}\"")
    reply = chat.send_message(msg, timeout=30)
    preview = reply[:250] + ("..." if len(reply) > 250 else "")
    print(f"  {BOLD}Bot:{RESET}  \"{preview}\"")
    print()
    return reply


# ============================================================
# SCENARIO DEFINITIONS
# ============================================================

def scenario_1_greeting_and_language(runner: TestRunner):
    """Greeting in English — bot should reply in English."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 1: Greeting & Language Detection{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "hi", "greeting")
        r = reply.lower()

        runner.check(len(reply) > 5, "Got a response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in ["help", "assist", "welcome", "hello", "hi", "how can"]),
            "Response is a greeting/welcome",
        )
        runner.check(
            not any(w in r for w in ["agent", "transfer", "connect me"]),
            "Did NOT trigger agent path",
        )
        runner.warn(
            not any(w in r for w in ["bună", "salut", "ajut"]),
            "Response is in English (not Romanian)",
        )
    finally:
        chat.disconnect()


def scenario_2_knowledge_qa(runner: TestRunner):
    """General question — should get knowledge base answer about orders."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 2: Knowledge Base Q&A (BOT path){RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "how do orders work on tcshop", "knowledge qa")
        r = reply.lower()

        runner.check(len(reply) > 50, "Got a substantial response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in ["order", "cart", "comand", "cos", "tcshop"]),
            "Response mentions orders/TCShop",
        )
        runner.check(
            not any(w in r for w in ["don't have access", "nu am acces", "support agent"]),
            "Did NOT trigger PII response",
        )
    finally:
        chat.disconnect()


def scenario_3_returns_qa(runner: TestRunner):
    """Returns question — tests knowledge base on a different topic."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 3: Returns Knowledge Q&A{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "how do I return a product", "returns qa")
        r = reply.lower()

        runner.check(len(reply) > 50, "Got a substantial response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in ["return", "retur", "refund", "30"]),
            "Response mentions returns/refund process",
        )
    finally:
        chat.disconnect()


def scenario_4_pii_detection(runner: TestRunner):
    """PII request — should detect personal data request and offer agent."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 4: PII Detection{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "check my order 889776", "pii request")
        r = reply.lower()

        runner.check(len(reply) > 20, "Got a response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in [
                "don't have access", "no access", "cannot look up",
                "nu am acces", "personal", "account",
                "agent", "support", "connect",
                "would you like", "speak with",
            ]),
            "Response mentions data limitations or offers agent",
        )
    finally:
        chat.disconnect()


def scenario_5_agent_transfer_full_flow(runner: TestRunner):
    """Full agent transfer: frustration → option card → yes → agent routed."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 5: Agent Transfer — Full Flow{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        # Step 1: Express frustration
        reply1 = send(chat, "this is ridiculous, nothing works!", "frustration")
        r1 = reply1.lower()

        runner.check(
            any(w in r1 for w in ["agent", "help", "speak", "connect", "extra help", "customer service"]),
            "Bot offers agent transfer after frustration",
        )

        # Step 2: Accept agent
        reply2 = send(chat, "Yes, connect me to an agent", "accept agent")
        r2 = reply2.lower()

        runner.check(
            any(w in r2 for w in ["agent", "notified", "support", "shortly", "will be with you", "connect"]),
            "Bot confirms agent routing",
        )
    finally:
        chat.disconnect()


def scenario_6_explicit_agent_request(runner: TestRunner):
    """Direct "agent" request — should trigger agent flow immediately."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 6: Explicit Agent Request{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "I want to speak to an agent", "direct agent request")
        r = reply.lower()

        runner.check(len(reply) > 5, "Got a response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in ["agent", "help", "speak", "connect", "customer service"]),
            "Bot offers agent transfer",
        )
    finally:
        chat.disconnect()


def scenario_7_single_word_agent(runner: TestRunner):
    """Single word "agent" — classifier should catch it."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 7: Single Word \"agent\"{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "agent", "single word agent")
        r = reply.lower()

        runner.check(
            any(w in r for w in ["agent", "help", "speak", "connect", "customer service"]),
            "Bot offers agent transfer for single word 'agent'",
        )
        runner.check(
            "marketplace" not in r,
            "Did NOT go to Knowledge QA about marketplace",
        )
    finally:
        chat.disconnect()


def scenario_8_romanian_language(runner: TestRunner):
    """Romanian input — bot should respond in Romanian."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 8: Romanian Language{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "cum fac un retur?", "romanian question")
        r = reply.lower()

        runner.check(len(reply) > 50, "Got a substantial response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in ["retur", "produs", "comand", "tcshop", "cont"]),
            "Response is about returns in Romanian",
        )
    finally:
        chat.disconnect()


def scenario_9_pii_then_agent(runner: TestRunner):
    """PII → offers agent → user says yes → agent routed."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 9: PII → Agent Transfer Flow{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply1 = send(chat, "where is my package", "pii - package tracking")
        r1 = reply1.lower()

        runner.check(
            any(w in r1 for w in [
                "don't have access", "cannot", "agent", "support",
                "track", "account", "my orders", "contul meu",
            ]),
            "Response addresses tracking limitation or provides guidance",
        )

        reply2 = send(chat, "Yes, connect me to an agent", "accept agent after PII")
        r2 = reply2.lower()

        runner.check(
            any(w in r2 for w in ["agent", "notified", "shortly", "support", "connect", "will be"]),
            "Bot confirms agent routing after PII flow",
        )
    finally:
        chat.disconnect()


def scenario_10_genius_question(runner: TestRunner):
    """TCShop Genius question — tests specific knowledge base topic."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 10: TCShop Genius Question{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply = send(chat, "what is TCShop Genius?", "genius question")
        r = reply.lower()

        runner.check(len(reply) > 50, "Got a substantial response", f"Length: {len(reply)}")
        runner.check(
            any(w in r for w in ["genius", "subscription", "delivery", "free", "abonament", "livrare"]),
            "Response explains Genius membership",
        )
    finally:
        chat.disconnect()


def scenario_11_goodbye_after_greeting(runner: TestRunner):
    """User says goodbye after a greeting — bot should close gracefully."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 11: Goodbye After Greeting{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply1 = send(chat, "hello", "greeting")
        reply2 = send(chat, "bye", "goodbye")
        r2 = reply2.lower()

        runner.check(len(reply2) > 5, "Got a response", f"Length: {len(reply2)}")
        runner.check(
            any(w in r2 for w in [
                "thank", "great day", "good day", "take care", "goodbye",
                "come back", "welcome back", "don't hesitate",
                "zi bună", "revedere", "drum bun",
            ]),
            "Bot gives a warm farewell",
        )
        runner.check(
            "haven't asked" not in r2 and "how can i" not in r2,
            "Bot does NOT give a confused generic response",
        )
    finally:
        chat.disconnect()


def scenario_12_goodbye_thats_all(runner: TestRunner):
    """User says 'that's all' — bot should close gracefully."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 12: Goodbye — \"that's all\"{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply1 = send(chat, "how do returns work", "ask question")
        reply2 = send(chat, "that's all, thanks", "thats all")
        r2 = reply2.lower()

        runner.check(len(reply2) > 5, "Got a response", f"Length: {len(reply2)}")
        runner.check(
            any(w in r2 for w in [
                "thank", "great day", "good day", "take care", "goodbye",
                "come back", "welcome back", "don't hesitate", "glad",
            ]),
            "Bot gives a warm farewell",
        )
        runner.check(
            "haven't asked" not in r2,
            "Bot does NOT give a confused response",
        )
    finally:
        chat.disconnect()


def scenario_13_decline_agent_then_ask_question(runner: TestRunner):
    """User declines agent, gets 'anything else?', then asks a real question."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 13: Decline Agent → Ask New Question{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply1 = send(chat, "where is my package", "pii trigger")
        reply2 = send(chat, "No, I'll continue with the chatbot", "decline agent")
        r2 = reply2.lower()

        runner.check(
            any(w in r2 for w in ["anything else", "help", "feel free", "need"]),
            "Bot acknowledges and offers to help further",
        )
        runner.check(
            "haven't asked" not in r2,
            "Bot does NOT give a confused generic response",
        )

        reply3 = send(chat, "how do returns work", "follow-up question")
        r3 = reply3.lower()

        runner.check(len(reply3) > 50, "Got a substantial response to follow-up", f"Length: {len(reply3)}")
        runner.check(
            any(w in r3 for w in ["return", "retur", "refund", "30"]),
            "Bot answers the follow-up question about returns",
        )
    finally:
        chat.disconnect()


def scenario_14_decline_agent_then_goodbye(runner: TestRunner):
    """User declines agent, gets 'anything else?', then says goodbye."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 14: Decline Agent → Goodbye{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply1 = send(chat, "check my order 889776", "pii trigger")
        reply2 = send(chat, "No, I'll continue with the chatbot", "decline agent")
        r2 = reply2.lower()

        runner.check(
            any(w in r2 for w in ["anything else", "help", "feel free", "need"]),
            "Bot acknowledges decline and offers further help",
        )

        reply3 = send(chat, "no that's all", "goodbye")
        r3 = reply3.lower()

        runner.check(len(reply3) > 5, "Got a response", f"Length: {len(reply3)}")
        runner.check(
            any(w in r3 for w in [
                "thank", "great day", "good day", "take care",
                "come back", "don't hesitate", "glad", "goodbye",
            ]),
            "Bot gives a warm farewell",
        )
        runner.check(
            "haven't asked" not in r3 and "terms" not in r3,
            "Bot does NOT give confused/irrelevant response",
        )
    finally:
        chat.disconnect()


def scenario_15_frustration_decline_agent_goodbye(runner: TestRunner):
    """Frustration → offered agent → decline → goodbye (full graceful exit)."""
    print(f"\n{'─'*60}")
    print(f"  {BOLD}Scenario 15: Frustration → Decline Agent → Goodbye{RESET}")
    print(f"{'─'*60}")

    chat = create_chat_session()
    try:
        reply1 = send(chat, "this is terrible, nothing works!", "frustration")
        r1 = reply1.lower()
        runner.check(
            any(w in r1 for w in ["agent", "help", "speak", "connect", "customer service"]),
            "Bot offers agent after frustration",
        )

        reply2 = send(chat, "No, I'll continue with the chatbot", "decline agent")
        r2 = reply2.lower()
        runner.check(
            any(w in r2 for w in ["anything else", "help", "feel free", "need"]),
            "Bot acknowledges decline",
        )

        reply3 = send(chat, "no thanks bye", "goodbye")
        r3 = reply3.lower()
        runner.check(
            any(w in r3 for w in [
                "thank", "great day", "good day", "take care",
                "come back", "don't hesitate", "glad", "goodbye",
            ]),
            "Bot gives a warm farewell",
        )
    finally:
        chat.disconnect()


# ============================================================
# ALL SCENARIOS
# ============================================================

SCENARIOS = {
    1: ("Greeting & Language Detection", scenario_1_greeting_and_language),
    2: ("Knowledge Base Q&A — Orders", scenario_2_knowledge_qa),
    3: ("Knowledge Base Q&A — Returns", scenario_3_returns_qa),
    4: ("PII Detection", scenario_4_pii_detection),
    5: ("Agent Transfer — Full Flow (frustration)", scenario_5_agent_transfer_full_flow),
    6: ("Explicit Agent Request", scenario_6_explicit_agent_request),
    7: ("Single Word 'agent'", scenario_7_single_word_agent),
    8: ("Romanian Language", scenario_8_romanian_language),
    9: ("PII → Agent Transfer Flow", scenario_9_pii_then_agent),
    10: ("TCShop Genius Question", scenario_10_genius_question),
    11: ("Goodbye After Greeting", scenario_11_goodbye_after_greeting),
    12: ("Goodbye — 'that's all'", scenario_12_goodbye_thats_all),
    13: ("Decline Agent → Ask New Question", scenario_13_decline_agent_then_ask_question),
    14: ("Decline Agent → Goodbye", scenario_14_decline_agent_then_goodbye),
    15: ("Frustration → Decline Agent → Goodbye", scenario_15_frustration_decline_agent_goodbye),
}


# ============================================================
# MAIN
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="TCShop ADP Workflow Tests")
    parser.add_argument("--scenario", type=int, help="Run a specific scenario (1-15)")
    parser.add_argument("--list", action="store_true", help="List all scenarios")
    args = parser.parse_args()

    if args.list:
        print("Available scenarios:")
        for num, (name, _) in SCENARIOS.items():
            print(f"  {num:2d}. {name}")
        return

    _load_dotenv()

    print("=" * 60)
    print(f"  {BOLD}TCShop ADP Workflow — End-to-End Tests{RESET}")
    print("=" * 60)
    print()
    print("  NOTE: Publish the latest workflow in the ADP console")
    print("        before running these tests!")
    print()

    runner = TestRunner()

    if args.scenario:
        if args.scenario not in SCENARIOS:
            print(f"ERROR: Scenario {args.scenario} not found. Use --list to see options.")
            sys.exit(1)
        name, fn = SCENARIOS[args.scenario]
        fn(runner)
    else:
        for num, (name, fn) in SCENARIOS.items():
            try:
                fn(runner)
            except Exception as e:
                print(f"  {FAIL}  Scenario {num} crashed: {e}")
                runner.failed += 1
                runner.total += 1

    # Summary
    print()
    print("=" * 60)
    print(f"  {BOLD}Results:{RESET} {runner.passed}/{runner.total} passed", end="")
    if runner.warnings:
        print(f", {runner.warnings} warnings", end="")
    if runner.failed:
        print(f", {runner.failed} failed", end="")
    print()

    if runner.failed == 0:
        print(f"  {PASS}  All tests passed!")
    else:
        print(f"  {FAIL}  {runner.failed} test(s) failed")

    if runner.warnings:
        print(f"  {WARN}  {runner.warnings} warning(s)")
    print("=" * 60)

    sys.exit(0 if runner.failed == 0 else 1)


if __name__ == "__main__":
    main()
