"""
TCShop ADP Workflow Runner
========================
Drives a customer-support workflow that lives inside a Tencent Cloud ADP
application configured in **single-workflow mode**.

The workflow (designed in the ADP console) handles per-turn:
  1. Sentiment detection          → LLM node
  2. Agent-transfer intent check  → Intent Recognition node / LLM node
  3. Conditional routing           → Logic Judgment node
  4. Ask "speak to agent?"         → Option Card node (yes / no)
  5. Route to human agent          → Tool node  (send_message → WeCom)
  6. Normal knowledge Q&A          → Knowledge QA node

This script provides two ways to interact with that workflow:

  • **Async API mode** (CreateWorkflowRun → poll DescribeWorkflowRun)
    Good for batch / back-end integrations.

  • **Dialogue mode** (GetWsToken → WebSocket)
    Good for real-time chat; ADP automatically routes every user message
    through the published workflow.

Environment variables (or .env file):
    TENCENT_SECRET_ID   - Tencent Cloud API SecretId
    TENCENT_SECRET_KEY  - Tencent Cloud API SecretKey
    ADP_BOT_BIZ_ID      - Application BotBizId (for async API mode)
    ADP_APP_KEY          - Published application AppKey (for dialogue mode)
    ADP_REGION           - API region (default: ap-jakarta)

Usage:
    # Async API mode – single query through the workflow
    python chatbot_workflow.py run "I am very frustrated with my order"

    # Async API mode – interactive loop
    python chatbot_workflow.py chat

    # Dialogue / WebSocket mode – real-time chat via published app
    python chatbot_workflow.py ws-chat
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path

import websocket

from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.lke.v20231130 import lke_client, models as lke_models

# ============================================================
# CONFIG
# ============================================================

DEFAULT_REGION = "ap-jakarta"
WS_ENDPOINT = (
    "wss://wss.lke.tencentcloud.com/v1/qbot/chat/conn/"
    "?EIO=4&transport=websocket"
)
POLL_INTERVAL = 1.5          # seconds between DescribeWorkflowRun calls
POLL_MAX_WAIT = 120          # max seconds to wait for a workflow run


# ============================================================
# HELPERS
# ============================================================

def _env(name: str, default: str | None = None, required: bool = False) -> str:
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit(f"ERROR: environment variable {name} is required but not set.")
    return val


def _load_dotenv():
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def _build_lke_client(
    secret_id: str, secret_key: str, region: str
) -> lke_client.LkeClient:
    cred = credential.Credential(secret_id, secret_key)
    http_prof = HttpProfile()
    http_prof.endpoint = "lke.tencentcloudapi.com"
    client_prof = ClientProfile()
    client_prof.httpProfile = http_prof
    return lke_client.LkeClient(cred, region, client_prof)


# ============================================================
# MODE 1 — ASYNC WORKFLOW API  (CreateWorkflowRun)
# ============================================================

def run_workflow(
    client: lke_client.LkeClient,
    app_biz_id: str,
    query: str,
    run_env: int = 0,
    custom_vars: dict[str, str] | None = None,
) -> str:
    """Trigger the workflow once and return its final output."""

    # --- create the run ---
    req = lke_models.CreateWorkflowRunRequest()
    req.AppBizId = app_biz_id
    req.RunEnv = run_env          # 0 = test, 1 = production
    req.Query = query

    if custom_vars:
        cv_list = []
        for k, v in custom_vars.items():
            cv = lke_models.CustomVariable()
            cv.Name = k
            cv.Value = v
            cv_list.append(cv)
        req.CustomVariables = cv_list

    resp = client.CreateWorkflowRun(req)
    run_id = resp.WorkflowRunId
    print(f"  WorkflowRunId: {run_id}")

    # --- poll until complete ---
    elapsed = 0.0
    while elapsed < POLL_MAX_WAIT:
        time.sleep(POLL_INTERVAL)
        elapsed += POLL_INTERVAL

        desc = lke_models.DescribeWorkflowRunRequest()
        desc.AppBizId = app_biz_id
        desc.WorkflowRunId = run_id
        detail = client.DescribeWorkflowRun(desc)

        state = detail.WorkflowRun.State
        # 0=queued  1=running  2=success  3=failed  4=cancelled
        if state == 2:
            return detail.WorkflowRun.Output or "[workflow returned no output]"
        if state in (3, 4):
            msg = detail.WorkflowRun.FailMessage or "unknown"
            return f"[workflow {'failed' if state == 3 else 'cancelled'}: {msg}]"

        print(f"  … waiting ({elapsed:.0f}s, state={state})")

    return "[timeout waiting for workflow to finish]"


def run_single(client: lke_client.LkeClient, app_biz_id: str, query: str):
    """One-shot: send a single query through the workflow and print the result."""
    print(f"Query: {query}")
    output = run_workflow(client, app_biz_id, query)
    print(f"\nWorkflow output:\n{output}")


def run_chat_loop(client: lke_client.LkeClient, app_biz_id: str):
    """Interactive loop: each user message triggers a new workflow run."""
    print("=" * 55)
    print("  TCShop Workflow Chat  (async API mode)")
    print("  Type /quit to exit")
    print("=" * 55)

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() == "/quit":
            print("Goodbye!")
            break

        output = run_workflow(client, app_biz_id, user_input)
        print(f"\nBot: {output}")


# ============================================================
# MODE 2 — DIALOGUE WEBSOCKET  (GetWsToken → Socket.IO v4)
# ============================================================

class ADPWebSocketChat:
    """Socket.IO v4 (Engine.IO 4) client for the ADP dialogue API.

    When the app is in *single-workflow mode*, every user message
    automatically flows through the published workflow.
    """

    def __init__(self, token: str, ws_url: str = WS_ENDPOINT):
        self.token = token
        self.ws_url = ws_url
        self.session_id = str(uuid.uuid4())

        self._ws: websocket.WebSocketApp | None = None
        self._thread: threading.Thread | None = None
        self._authenticated = threading.Event()
        self._latest_content = ""
        self._latest_record_id = ""
        self._got_first_chunk = False
        self._response_complete = threading.Event()
        self._completion_timer: threading.Timer | None = None
        self._connected = False
        self._pending_options: list[dict] = []

    def connect(self, timeout: float = 10):
        self._ws = websocket.WebSocketApp(
            self.ws_url,
            on_open=self._on_open,
            on_message=self._on_message,
            on_error=self._on_error,
            on_close=self._on_close,
        )
        self._thread = threading.Thread(
            target=self._ws.run_forever, daemon=True
        )
        self._thread.start()
        if not self._authenticated.wait(timeout=timeout):
            raise ConnectionError("WebSocket auth timed out")
        self._connected = True

    def disconnect(self):
        self._connected = False
        if self._ws:
            self._ws.close()

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def last_record_id(self) -> str:
        """RecordId of the last bot reply (for RateMsgRecord API)."""
        return self._latest_record_id

    @property
    def pending_options(self) -> list[dict]:
        """Return and clear any option-card choices received from ADP."""
        opts = self._pending_options[:]
        self._pending_options.clear()
        return opts

    def send_message(self, content: str, timeout: float = 60) -> str:
        self._latest_content = ""
        self._latest_record_id = ""
        self._got_first_chunk = False
        self._pending_options.clear()
        self._response_complete.clear()
        if self._completion_timer:
            self._completion_timer.cancel()
            self._completion_timer = None

        payload = json.dumps([
            "send",
            {
                "payload": {
                    "content": content,
                    "session_id": self.session_id,
                    "request_id": str(uuid.uuid4()),
                },
            },
        ])
        self._ws.send(f"42{payload}")
        self._response_complete.wait(timeout=timeout)
        return self._latest_content or "[no response]"

    def send_rating(self, record_id: str, score: int, reasons: list[str] | None = None) -> None:
        """Send a like (1) or dislike (2) over the WebSocket. Same connection = may work when API fails."""
        if not record_id or not self._ws:
            return
        payload = {"record_id": record_id, "score": score}
        if reasons and score == 2:
            payload["reasons"] = [str(r)[:20] for r in reasons[:5]]
        packet = json.dumps(["rate", {"payload": payload}])
        self._ws.send(f"42{packet}")

    # ---- Engine.IO / Socket.IO handlers ----

    def _on_open(self, ws):
        pass

    @staticmethod
    def _parse_socketio_event(raw: str) -> list | None:
        """Extract the JSON array from a Socket.IO EVENT packet.

        Packets look like ``42["event",{...}]`` or, when an ack-id is
        present, ``42<digits>["event",{...}]``.  We find the first ``[``
        after the ``42`` prefix and parse from there.
        """
        bracket = raw.find("[", 2)
        if bracket == -1:
            return None
        try:
            return json.loads(raw[bracket:])
        except (json.JSONDecodeError, IndexError):
            return None

    def _on_message(self, ws, raw: str):
        if raw.startswith("0"):
            ws.send(f'40{json.dumps({"token": self.token})}')
        elif raw == "2":
            ws.send("3")
        elif raw.startswith("40"):
            self._authenticated.set()
        elif raw.startswith("42"):
            data = self._parse_socketio_event(raw)
            if data:
                self._handle_event(
                    data[0], data[1] if len(data) > 1 else {}
                )

    def _handle_event(self, event: str, data: dict):
        payload = data.get("payload", {}) if isinstance(data, dict) else {}
        is_from_self = payload.get("is_from_self", False)
        content = payload.get("content", "")

        if event == "reply" and not is_from_self and content:
            self._latest_content = content
            self._got_first_chunk = True
            record_id = payload.get("record_id", "") or payload.get("id", "")
            if record_id:
                self._latest_record_id = record_id

            options = payload.get("options") or payload.get("choices") or []
            if options:
                self._pending_options = (
                    options if isinstance(options, list) else [options]
                )

            if self._completion_timer:
                self._completion_timer.cancel()
                self._completion_timer = None

        if event in ("option", "options", "interactive", "option_card"):
            options = (
                payload.get("options")
                or payload.get("choices")
                or payload.get("list")
                or []
            )
            if options:
                self._pending_options = (
                    options if isinstance(options, list) else [options]
                )
            option_content = payload.get("content", "") or payload.get("title", "")
            if option_content and not self._latest_content:
                self._latest_content = option_content
            self._got_first_chunk = True
            if self._completion_timer:
                self._completion_timer.cancel()
            self._completion_timer = threading.Timer(
                0.8, self._response_complete.set
            )
            self._completion_timer.start()

        if event == "token_stat" and self._got_first_chunk:
            if self._completion_timer:
                self._completion_timer.cancel()
            self._completion_timer = threading.Timer(
                0.8, self._response_complete.set
            )
            self._completion_timer.start()

    def _on_error(self, ws, error):
        print(f"  [WS ERROR] {error}")

    def _on_close(self, ws, status_code, msg):
        self._connected = False
        self._authenticated.clear()


# ============================================================
# FEEDBACK — RateMsgRecord API
# ============================================================

def rate_message(
    client: lke_client.LkeClient,
    app_key: str,
    record_id: str,
    score: int,
    reasons: list[str] | None = None,
):
    """Send thumbs up/down feedback for a bot reply.

    Args:
        score: 0 = cancel, 1 = thumbs up, 2 = thumbs down
        record_id: The RecordId from the bot's reply payload.
        reasons: Optional list of tags (max 20 chars each) for filtering
                 in the ADP Analytics → Dissatisfied Q&As dashboard.
    """
    req = lke_models.RateMsgRecordRequest()
    req.BotAppKey = app_key
    req.RecordId = record_id
    req.Score = score
    if reasons:
        req.Reasons = reasons
    return client.RateMsgRecord(req)


# ============================================================
# AGENT-TRANSFER DETECTION
# ============================================================

_AGENT_TRANSFER_RE = re.compile(
    r"reply\s+['\"\u2018\u2019]?(?:yes|da)['\"\u2018\u2019]?"
    r"|support\s+agent"
    r"|agent\s+de\s+suport"
    r"|connect\s+you\s+with"
    r"|v[aă]\s+conect[aă]m?"
    r"|doriti\s+sa\s+vorbiti"
    r"|dori[țt]i\s+s[aă]",
    re.IGNORECASE,
)


def _suggests_agent_transfer(text: str) -> bool:
    """Return True if the bot response is offering to connect to a human agent."""
    return bool(_AGENT_TRANSFER_RE.search(text))


def _format_options(options: list[dict]) -> str:
    """Format ADP option-card choices for terminal display."""
    lines = []
    for i, opt in enumerate(options, 1):
        if isinstance(opt, dict):
            label = opt.get("label") or opt.get("content") or opt.get("value") or str(opt)
        else:
            label = str(opt)
        lines.append(f"  [{i}] {label}")
    return "\n".join(lines)


def _pick_option(options: list[dict]) -> str | None:
    """Prompt the user to pick one of the option-card choices.  Returns the
    value string to send back through the workflow, or None if skipped."""
    print(_format_options(options))
    try:
        choice = input("Choose an option (number) or press Enter to skip: ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not choice:
        return None
    try:
        idx = int(choice) - 1
        if 0 <= idx < len(options):
            opt = options[idx]
            if isinstance(opt, dict):
                return opt.get("value") or opt.get("label") or opt.get("content") or str(opt)
            return str(opt)
    except ValueError:
        pass
    return choice


# ============================================================
# WS-CHAT  (dialogue via ADP — all routing handled by ADP workflow)
# ============================================================

def run_ws_chat(client: lke_client.LkeClient, app_key: str):
    """Real-time chat via the dialogue WebSocket.

    All routing (sentiment detection, agent-transfer intent, language
    detection, knowledge Q&A, WeCom handoff) is handled by the ADP
    workflow.  This client is a clean passthrough.
    """
    print("=" * 55)
    print("  TCShop Customer Support Chatbot")
    print("  Powered by Tencent Cloud ADP")
    print("=" * 55)
    print("\n  Commands: /quit  /status\n")
    print("Connecting…")

    req = lke_models.GetWsTokenRequest()
    req.Type = 5
    req.BotAppKey = app_key
    # Use fixed visitor ID for long-term memory demo (ADP_VISITOR_ID); else random per run
    visitor_id = os.environ.get("ADP_VISITOR_ID") or f"visitor-{uuid.uuid4().hex[:12]}"
    req.VisitorBizId = visitor_id
    token = client.GetWsToken(req).Token

    chat = ADPWebSocketChat(token)
    chat.connect()
    print("Connected!\n" + "-" * 40)

    try:
        while True:
            try:
                user_input = input("\nYou: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break

            if not user_input:
                continue
            if user_input.lower() == "/quit":
                print("Goodbye!")
                break
            if user_input.lower() == "/status":
                print(f"  WebSocket: {'connected' if chat.is_connected else 'disconnected'}")
                continue

            reply = chat.send_message(user_input)
            print(f"\nBot: {reply}")

            options = chat.pending_options
            if options:
                selected = _pick_option(options)
                if selected:
                    reply = chat.send_message(selected)
                    print(f"\nBot: {reply}")
            elif _suggests_agent_transfer(reply):
                try:
                    choice = input("\n→ Connect with a support agent? (yes/no): ").strip().lower()
                except (EOFError, KeyboardInterrupt):
                    print("\nGoodbye!")
                    break
                if choice in ("yes", "y", "da", "1"):
                    reply = chat.send_message("yes")
                    print(f"\nBot: {reply}")
                    options = chat.pending_options
                    if options:
                        selected = _pick_option(options)
                        if selected:
                            reply = chat.send_message(selected)
                            print(f"\nBot: {reply}")
    finally:
        chat.disconnect()


# ============================================================
# CLI
# ============================================================

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="TCShop ADP Workflow Runner",
    )
    sub = p.add_subparsers(dest="command", required=True)

    # --- run: single query (async API) ---
    r = sub.add_parser(
        "run",
        help="Send one query through the workflow and print the result",
    )
    r.add_argument("query", help="The user message to send")
    r.add_argument(
        "--env", type=int, default=0, choices=[0, 1],
        help="0 = test environment, 1 = production (default: 0)",
    )

    # --- chat: interactive loop (async API) ---
    sub.add_parser(
        "chat",
        help="Interactive chat loop using CreateWorkflowRun API",
    )

    # --- ws-chat: real-time WebSocket dialogue ---
    sub.add_parser(
        "ws-chat",
        help="Real-time chat via WebSocket dialogue API "
             "(requires published app with single-workflow mode)",
    )

    return p


def main():
    _load_dotenv()

    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default=DEFAULT_REGION)
    bot_biz_id = _env("ADP_BOT_BIZ_ID")
    app_key = _env("ADP_APP_KEY")

    parser = build_parser()
    args = parser.parse_args()

    client = _build_lke_client(secret_id, secret_key, region)

    if args.command in ("run", "chat"):
        if not bot_biz_id:
            if app_key:
                req = lke_models.DescribeRobotBizIDByAppKeyRequest()
                req.AppKey = app_key
                bot_biz_id = client.DescribeRobotBizIDByAppKey(req).BotBizId
            else:
                sys.exit(
                    "ERROR: set ADP_BOT_BIZ_ID or ADP_APP_KEY for "
                    "async workflow mode."
                )

        if args.command == "run":
            run_single(client, bot_biz_id, args.query)
        else:
            run_chat_loop(client, bot_biz_id)

    elif args.command == "ws-chat":
        if not app_key:
            sys.exit("ERROR: ADP_APP_KEY is required for ws-chat mode.")
        run_ws_chat(client, app_key)


if __name__ == "__main__":
    main()
