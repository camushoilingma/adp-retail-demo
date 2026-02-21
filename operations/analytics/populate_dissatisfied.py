"""
Populate ADP Analytics: Message Rating (likes/dislikes) and Dissatisfied Q&As.

1. Runs realistic conversations via WebSocket
2. Fetches RecordIds via GetMsgRecord API
3. Sends like (score=1) and dislike (score=2) ratings via RateMsgRecord API

Run from repo root: python operations/analytics/populate_dissatisfied.py
"""
from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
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


# score: 1 = like (populates Message Rating), 2 = dislike (populates Dissatisfied Q&As too)
SCENARIOS = [
    # ---------- LIKES (score=1) — realistic helpful conversations ----------
    {
        "name": "Returns policy — helpful",
        "turns": ["how do returns work at TCShop?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful_returns_info",
    },
    {
        "name": "Order check — general info",
        "turns": ["how can I check my order status?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful_order_info",
    },
    {
        "name": "Payment methods",
        "turns": ["what payment methods do you accept?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful_payment_info",
    },
    {
        "name": "Delivery options",
        "turns": ["what are the delivery options?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful_delivery_info",
    },
    {
        "name": "Product categories",
        "turns": ["what product categories do you have?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful_product_info",
    },
    {
        "name": "Refund policy",
        "turns": ["how do I get a refund?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful_refund_info",
    },
    {
        "name": "User says thanks after answer",
        "turns": ["how long does delivery take?", "thanks, that helps!"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "user_satisfied",
    },
    {
        "name": "Returns in English",
        "turns": ["can I return a product after 14 days?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful",
    },
    {
        "name": "Invoice request info",
        "turns": ["how can I get my invoice?"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful",
    },
    {
        "name": "Greeting and topic",
        "turns": ["hi, I have a question about returns"],
        "rate_bot_turns": [1],
        "score": 1,
        "reason": "helpful",
    },
    # ---------- DISLIKES (score=2) — Dissatisfied Q&As ----------
    {
        "name": "User frustrated after KB answer",
        "turns": [
            "how do returns work",
            "this doesn't help at all, your answers are useless",
        ],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "unhelpful_answer",
    },
    {
        "name": "User immediately asks for agent",
        "turns": ["I want to talk to a real person right now"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "user_wanted_agent",
    },
    {
        "name": "Repeated question",
        "turns": ["how do I get a refund", "how do I get a refund"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "repeated_question",
    },
    {
        "name": "PII request — bot can't help",
        "turns": ["check my order 999888"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "cannot_access_data",
    },
    {
        "name": "User angry about delivery",
        "turns": [
            "where is my package it's been 3 weeks",
            "this is unacceptable I want to complain",
        ],
        "rate_bot_turns": [1, 2],
        "score": 2,
        "reason": "delivery_complaint",
    },
    {
        "name": "Short/unhelpful greeting",
        "turns": ["hello how are you"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "response_too_short",
    },
    {
        "name": "User gives up",
        "turns": [
            "how do I change my delivery address",
            "forget it this bot is terrible",
        ],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "user_gave_up",
    },
    {
        "name": "Wrong language suspected",
        "turns": ["can you help me with my order please"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "wrong_language",
    },
    {
        "name": "Vague complaint",
        "turns": ["your service is the worst"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "user_complaint",
    },
    {
        "name": "Agent request in Romanian",
        "turns": ["Vreau sa vorbesc cu un agent"],
        "rate_bot_turns": [1],
        "score": 2,
        "reason": "user_wanted_agent",
    },
]


def get_msg_records(client, app_key: str, session_id: str) -> list:
    """Fetch conversation records via GetMsgRecord API."""
    req = lke_models.GetMsgRecordRequest()
    req.Type = 5
    req.Count = 50
    req.SessionId = session_id
    req.BotAppKey = app_key
    req.Scene = 2  # 2 = published/production
    resp = client.GetMsgRecord(req)
    return resp.Records or []


def rate_record_with_score(
    client, app_key: str, record_id: str, score: int, reason: str
):
    """Send a like (score=1) or dislike (score=2) rating to ADP. Retries on InternalError."""
    req = lke_models.RateMsgRecordRequest()
    req.BotAppKey = app_key
    req.RecordId = record_id
    req.Score = score
    if score == 2 and reason:
        req.Reasons = [reason[:20]]
    last_err = None
    for attempt in range(3):
        try:
            return client.RateMsgRecord(req)
        except Exception as e:
            last_err = e
            err_str = str(e).lower()
            if "internalerror" in err_str or "内部" in err_str or "500" in err_str:
                wait = 2 + attempt * 2
                if attempt < 2:
                    print(f"  (retry {attempt + 1}/3 in {wait}s)")
                    time.sleep(wait)
            else:
                raise
    raise last_err


def run():
    _load_dotenv()
    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default=DEFAULT_REGION)
    app_key = _env("ADP_APP_KEY", required=True)
    client = _build_lke_client(secret_id, secret_key, region)

    print(f"Running {len(SCENARIOS)} scenarios to populate Message Rating & Dissatisfied Q&As...\n")
    rated_likes = 0
    rated_dislikes = 0

    for si, scenario in enumerate(SCENARIOS):
        print(f"[{si+1}/{len(SCENARIOS)}] {scenario['name']}")

        visitor_id = f"dissat-{uuid.uuid4().hex[:12]}"
        req = lke_models.GetWsTokenRequest()
        req.Type = 5
        req.BotAppKey = app_key
        req.VisitorBizId = visitor_id
        token = client.GetWsToken(req).Token

        chat = ADPWebSocketChat(token)
        score = scenario.get("score", 2)
        reason = scenario.get("reason", "bad_response" if score == 2 else "helpful")
        rate_turns = scenario.get("rate_bot_turns", [])

        try:
            chat.connect()
            for ti, user_msg in enumerate(scenario["turns"]):
                reply = chat.send_message(user_msg, timeout=30)
                print(f"  Turn {ti+1}: User: \"{user_msg}\"")
                print(f"           Bot:  \"{reply[:80]}{'...' if len(reply)>80 else ''}\"")
                # Rate this bot reply over WebSocket while still connected (often works when API fails)
                if (ti + 1) in rate_turns and chat.last_record_id:
                    try:
                        chat.send_rating(
                            chat.last_record_id,
                            score,
                            [reason] if score == 2 else None,
                        )
                        print(f"  >>> Sent {score} (WS) for turn {ti+1}")
                    except Exception as e:
                        print(f"  >>> WS rate failed: {e}")
                time.sleep(0.5)
        except Exception as e:
            print(f"  CHAT ERROR: {e}")
            chat.disconnect()
            continue

        session_id = chat.session_id
        chat.disconnect()

        # Wait a moment for records to be saved server-side
        print("  Fetching records from API...")
        time.sleep(2)

        try:
            records = get_msg_records(client, app_key, session_id)
            # Bot replies are records where IsFromSelf=False
            bot_records = [r for r in records if not r.IsFromSelf and r.CanRating]
            print(f"  Found {len(records)} total records, {len(bot_records)} ratable bot replies")

            if not bot_records:
                # Try all non-self records
                bot_records = [r for r in records if not r.IsFromSelf]
                print(f"  (fallback: {len(bot_records)} non-self records)")

            score = scenario.get("score", 2)
            label = "LIKE" if score == 1 else "DISLIKE"
            reason = scenario.get("reason", "bad_response" if score == 2 else "helpful")

            for turn_num in scenario.get("rate_bot_turns", []):
                idx = turn_num - 1
                if idx < len(bot_records):
                    rid = bot_records[idx].RecordId
                    try:
                        rate_record_with_score(client, app_key, rid, score, reason)
                        if score == 1:
                            rated_likes += 1
                        else:
                            rated_dislikes += 1
                        print(f"  >>> Rated bot turn {turn_num} as {label} "
                              f"(RecordId={rid[:20]}..., reason={reason})")
                    except Exception as e:
                        print(f"  >>> Rating failed for {rid}: {e}")
                else:
                    print(f"  >>> Bot turn {turn_num} not found in records")

        except Exception as e:
            print(f"  RECORD FETCH ERROR: {e}")

        print()

    print(f"{'='*50}")
    print(f"Done! Sent {rated_likes} like(s) and {rated_dislikes} dislike(s) to ADP.")
    print("Check Analytics → Conversation History (Message Rating) and Dissatisfied Q&As.")
    print("(May take 1-2 minutes to appear.)")


if __name__ == "__main__":
    run()
