"""
Suggest categories for uncategorized ADP conversations (no API to set category).

LIMITATION: Tencent Cloud LKE does not expose a public API to:
  - List conversation sessions (including "uncategorized")
  - Set intent/category on a conversation or "move to category"
  - Trigger "Intelligent Classification" in bulk

The console "Intelligent Classification" and "Move to Category" use internal APIs.

This script works around that by:
  1. Taking a list of session IDs (you must provide these, e.g. from console export).
  2. For each session, fetching messages via GetMsgRecord and taking the first user question.
  3. Suggesting a category using keyword rules (aligned with your dashboard categories).
  4. Writing a CSV you can use to manually move conversations in the console, or as reference.

Usage:
  1. In ADP Console → Analytics → Conversation History, filter by "Uncategorized".
  2. If the console allows export/copy of session IDs, save one session ID per line to a file,
     e.g. uncategorized_sessions.txt.
  3. Run:
       python classify_conversations.py uncategorized_sessions.txt
     Or with custom output:
       python classify_conversations.py uncategorized_sessions.txt -o suggested_categories.csv
  4. Use the CSV to manually "Move to Category" in the console, or ask Tencent for an API
     to set conversation category.

If you cannot export session IDs, use the console "Intelligent Classification" button
(it runs Tencent's classifier; there is no equivalent public API to call).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from pathlib import Path

from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.lke.v20231130 import lke_client, models as lke_models


# Map keywords (lowercase) to suggested category label (short, like dashboard categories)
KEYWORD_TO_CATEGORY = [
    (["return", "retur", "refund", "retururi", "retur magic"], "returns"),
    (["order", "comand", "comenzi", "tracking", "livrare", "delivery"], "orders"),
    (["pay", "payment", "plat", "plati", "card", "invoice", "factur"], "payments"),
    (["deliver", "livrar", "livrare", "curier", "package"], "deliveries"),
    (["product", "produs", "categor", "categories"], "products"),
    (["agent", "person", "human", "real people", "vreau sa vorbesc", "connect me"], "agent_request"),
    (["hello", "hi", "hey", "buna", "salut"], "greeting"),
    (["thanks", "thank", "multumesc", "mersi"], "thanks"),
    (["no thanks", "no, i'll continue", "continue with chatbot"], "no_thanks"),
    (["check my order", "my order", "order status"], "check_my_order"),
    (["where is", "where's my", "package"], "where_is_package"),
    (["how do i", "how can i", "cum pot"], "how_do_i"),
    (["what are", "what is", "ce sunt"], "what_are"),
    (["give me", "i want"], "give_me"),
    (["how much", "price", "cost"], "how_much"),
    (["ridiculous", "terrible", "worst", "unacceptable", "complain"], "complaint"),
    (["in english", "english"], "in_english"),
]


def _load_dotenv():
    repo_root = Path(__file__).resolve().parent.parent.parent
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def _env(name: str, default: str | None = None, required: bool = False) -> str:
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit(f"ERROR: environment variable {name} is required but not set.")
    return val


def _build_client():
    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default="ap-jakarta")
    cred = credential.Credential(secret_id, secret_key)
    http_prof = HttpProfile()
    http_prof.endpoint = "lke.tencentcloudapi.com"
    client_prof = ClientProfile()
    client_prof.httpProfile = http_prof
    return lke_client.LkeClient(cred, region, client_prof)


def get_msg_records(client: lke_client.LkeClient, app_key: str, session_id: str) -> list:
    req = lke_models.GetMsgRecordRequest()
    req.Type = 5
    req.Count = 50
    req.SessionId = session_id
    req.BotAppKey = app_key
    req.Scene = 2
    resp = client.GetMsgRecord(req)
    return resp.Records or []


def suggest_category(question: str) -> str:
    if not question or not question.strip():
        return "uncategorized"
    q = question.lower().strip()
    for keywords, category in KEYWORD_TO_CATEGORY:
        if any(kw in q for kw in keywords):
            return category
    # Short question as label (dashboard shows first words)
    if len(q) <= 25:
        return q[:25].replace("\n", " ").strip() or "uncategorized"
    return "uncategorized"


def main():
    _load_dotenv()
    parser = argparse.ArgumentParser(
        description="Suggest categories for ADP conversations by session ID (no API to set category)."
    )
    parser.add_argument(
        "sessions_file",
        nargs="?",
        help="File with one session ID per line (from ADP console uncategorized list)",
    )
    parser.add_argument("-o", "--output", default="suggested_categories.csv", help="Output CSV path")
    parser.add_argument("--app-key", default=None, help="ADP_APP_KEY (default: from .env)")
    args = parser.parse_args()

    if not args.sessions_file or not Path(args.sessions_file).exists():
        print(__doc__.strip())
        print()
        print("Usage: python classify_conversations.py <sessions_file> [-o suggested_categories.csv]")
        print()
        print("Sessions file: one session ID per line (e.g. from ADP Analytics export or copy).")
        print("There is no public API to list uncategorized sessions; you must provide session IDs.")
        sys.exit(1 if not args.sessions_file else 2)

    app_key = args.app_key or _env("ADP_APP_KEY", required=True)
    client = _build_client()

    session_ids = [
        line.strip() for line in Path(args.sessions_file).read_text().splitlines()
        if line.strip()
    ]
    print(f"Loaded {len(session_ids)} session IDs from {args.sessions_file}")
    print(f"Fetching messages and suggesting categories (output: {args.output})...")
    print()

    rows = []
    for i, session_id in enumerate(session_ids):
        try:
            records = get_msg_records(client, app_key, session_id)
            # IsFromSelf=True = user message, False = bot (per LKE GetMsgRecord)
            user_contents = []
            for r in records:
                is_user = getattr(r, "IsFromSelf", True)
                content = (getattr(r, "Content", None) or getattr(r, "DisplayContent", None) or "") or ""
                if content and is_user:
                    user_contents.append(content)
            first_question = user_contents[0] if user_contents else ""
            if not first_question and records:
                first_question = getattr(records[0], "Content", "") or getattr(records[0], "DisplayContent", "") or ""
            category = suggest_category(first_question)
            rows.append((session_id, (first_question or "")[:200], category))
            if (i + 1) % 20 == 0:
                print(f"  Processed {i + 1}/{len(session_ids)} sessions...")
            time.sleep(0.15)
        except Exception as e:
            print(f"  Skip {session_id[:20]}...: {e}")
            rows.append((session_id, "", "error"))

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["session_id", "question", "suggested_category"])
        w.writerows(rows)

    print()
    print(f"Wrote {len(rows)} rows to {args.output}")
    print("LKE has no public API to set conversation category. Use ADP Console → Move to Category,")
    print("or run 'Intelligent Classification' in the console for bulk classification.")


if __name__ == "__main__":
    main()
