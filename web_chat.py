"""
TCShop ADP Web Chat
=================
A Flask web app that provides a chat interface to the ADP chatbot.
Uses the same WebSocket dialogue API as chatbot_workflow.py.

Usage:
    python web_chat.py

Then open http://localhost:5000 in your browser.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

import websocket
from flask import Flask, request, jsonify, render_template_string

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

app = Flask(__name__)

_sessions: dict[str, "ADPWebSocketChat"] = {}
_sessions_lock = threading.Lock()

# Conversation history per session: list of {"role": "user"|"bot", "text": ..., "record_id": ...}
_history: dict[str, list[dict]] = {}
_history_lock = threading.Lock()

# Auto-detection event log
_events: dict[str, list[dict]] = {}
_events_lock = threading.Lock()


# ============================================================
# ENV HELPERS
# ============================================================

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


def _env(name: str, default: str | None = None, required: bool = False) -> str:
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit(f"ERROR: environment variable {name} is required but not set.")
    return val


# ============================================================
# ADP WEBSOCKET CLIENT
# ============================================================

class ADPWebSocketChat:
    def __init__(self, token: str, visitor_id: str, ws_url: str = WS_ENDPOINT):
        self.token = token
        self.ws_url = ws_url
        self.visitor_id = visitor_id
        self.session_id = str(uuid.uuid4())
        self._ws: websocket.WebSocketApp | None = None
        self._thread: threading.Thread | None = None
        self._authenticated = threading.Event()
        self._latest_content = ""
        self._latest_record_id = ""
        self._options: list[str] = []
        self._got_first_chunk = False
        self._response_complete = threading.Event()
        self._completion_timer: threading.Timer | None = None
        self._connected = False
        self.last_activity = time.time()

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
        return self._latest_record_id

    def send_message(self, content: str, timeout: float = 60) -> dict:
        self._latest_content = ""
        self._latest_record_id = ""
        self._options = []
        self._response_complete.clear()
        self._got_first_chunk = False
        if self._completion_timer:
            self._completion_timer.cancel()
            self._completion_timer = None
        self.last_activity = time.time()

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

        result = {"text": self._latest_content or "[no response]"}
        if self._options:
            result["options"] = self._options
        return result

    def _on_open(self, ws):
        pass

    @staticmethod
    def _parse_socketio_event(raw: str) -> list | None:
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

            # Detect option cards from ADP workflow
            options = (
                payload.get("option_cards")
                or payload.get("options")
                or payload.get("option")
                or []
            )
            if not options:
                wf = payload.get("work_flow") or {}
                options = wf.get("option_cards") or []
            if isinstance(options, list) and options:
                self._options = []
                for opt in options:
                    if isinstance(opt, dict):
                        self._options.append(opt.get("content") or opt.get("label") or opt.get("text") or str(opt))
                    elif isinstance(opt, str):
                        self._options.append(opt)

            # New reply arrived — cancel any pending completion timer so we
            # don't return a partial response.
            if self._completion_timer:
                self._completion_timer.cancel()
                self._completion_timer = None

        if event == "token_stat" and self._got_first_chunk:
            # Delay completion briefly: token_stat can fire before trailing
            # reply events arrive, which would truncate the response.
            if self._completion_timer:
                self._completion_timer.cancel()
            self._completion_timer = threading.Timer(
                0.8, self._response_complete.set
            )
            self._completion_timer.start()

    def _on_error(self, ws, error):
        print(f"  [WS ERROR] {error}", flush=True)

    def _on_close(self, ws, status_code, msg):
        self._connected = False
        self._authenticated.clear()


# ============================================================
# SESSION MANAGEMENT
# ============================================================

def _get_lke_client():
    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default=DEFAULT_REGION)
    cred = credential.Credential(secret_id, secret_key)
    http_prof = HttpProfile()
    http_prof.endpoint = "lke.tencentcloudapi.com"
    client_prof = ClientProfile()
    client_prof.httpProfile = http_prof
    return lke_client.LkeClient(cred, region, client_prof)


def _create_session(session_id: str) -> ADPWebSocketChat:
    client = _get_lke_client()
    app_key = _env("ADP_APP_KEY", required=True)

    visitor_id = f"web-{session_id[:12]}"
    req = lke_models.GetWsTokenRequest()
    req.Type = 5
    req.BotAppKey = app_key
    req.VisitorBizId = visitor_id
    token = client.GetWsToken(req).Token

    chat = ADPWebSocketChat(token, visitor_id)
    chat.session_id = session_id
    chat.connect()
    return chat


def _get_or_create_session(session_id: str) -> ADPWebSocketChat:
    with _sessions_lock:
        if session_id in _sessions and _sessions[session_id].is_connected:
            return _sessions[session_id]
        chat = _create_session(session_id)
        _sessions[session_id] = chat
        return chat


def _remove_session(session_id: str):
    with _sessions_lock:
        if session_id in _sessions:
            _sessions[session_id].disconnect()
            del _sessions[session_id]
    with _history_lock:
        _history.pop(session_id, None)
    with _events_lock:
        _events.pop(session_id, None)


def _fetch_last_bot_record_id(session_id: str) -> str:
    """Fallback: get the last bot message RecordId via GetMsgRecord when WS doesn't send it."""
    try:
        time.sleep(0.8)  # allow backend to persist the message
        client = _get_lke_client()
        app_key = _env("ADP_APP_KEY", required=True)
        req = lke_models.GetMsgRecordRequest()
        req.Type = 5
        req.Count = 20
        req.SessionId = session_id
        req.BotAppKey = app_key
        req.Scene = 2  # published/production
        resp = client.GetMsgRecord(req)
        records = resp.Records or []
        bot_records = [r for r in records if not getattr(r, "IsFromSelf", True) and getattr(r, "CanRating", True)]
        if not bot_records:
            bot_records = [r for r in records if not getattr(r, "IsFromSelf", True)]
        if bot_records:
            return getattr(bot_records[0], "RecordId", "") or ""
    except Exception as e:
        print(f"  [GetMsgRecord fallback] {e}", flush=True)
    return ""


# ============================================================
# AUTO-DETECTION: ESCALATION + RESPONSE QUALITY
# ============================================================

_ESCALATION_BOT_PHRASES = [
    "speak with a customer service agent",
    "connect you with a support agent",
    "connect you with an agent",
    "agent will be with you shortly",
    "notified our support team",
    "extra help",
    "like to speak with",
    "transfer you to",
]

_ESCALATION_USER_PHRASES = [
    "agent", "human", "representative", "manager",
    "speak to someone", "talk to a person", "transfer me",
    "connect me", "real person",
]

_FRUSTRATION_PHRASES = [
    "unacceptable", "useless", "terrible", "worst", "awful",
    "furious", "angry", "complain", "lawsuit", "legal action",
    "waste of time", "ridiculous", "incompetent", "stupid bot",
    "not helpful", "doesn't help", "still not working",
]

_SATISFACTION_PHRASES = [
    "thank", "thanks", "great", "perfect", "helpful",
    "that helps", "got it", "awesome", "excellent", "wonderful",
    "multumesc", "mersi", "super",
]


def _detect_escalation(bot_reply: str) -> bool:
    """Check if the bot reply offers or confirms agent transfer."""
    r = bot_reply.lower()
    return any(p in r for p in _ESCALATION_BOT_PHRASES)


def _detect_user_wants_agent(user_msg: str) -> bool:
    """Check if the user is asking for an agent."""
    m = user_msg.lower()
    return any(p in m for p in _ESCALATION_USER_PHRASES)


def _detect_frustration(user_msg: str) -> bool:
    """Check if the user is frustrated."""
    m = user_msg.lower()
    return any(p in m for p in _FRUSTRATION_PHRASES)


def _detect_satisfaction(user_msg: str) -> bool:
    """Check if the user is satisfied."""
    m = user_msg.lower()
    return any(p in m for p in _SATISFACTION_PHRASES)


def _score_response_quality(
    user_msg: str,
    bot_reply: str,
    history: list[dict],
) -> dict:
    """Auto-score a bot response. Returns detection results."""
    result = {
        "escalation_offered": _detect_escalation(bot_reply),
        "user_wants_agent": _detect_user_wants_agent(user_msg),
        "user_frustrated": _detect_frustration(user_msg),
        "user_satisfied": _detect_satisfaction(user_msg),
        "is_error": "system error" in bot_reply.lower() or bot_reply == "[no response]",
        "is_short": len(bot_reply) < 10 and not _detect_escalation(bot_reply),
        "auto_rating": None,  # 1 = good, 2 = bad, None = neutral
        "reasons": [],
    }

    # Determine auto-rating
    if result["is_error"]:
        result["auto_rating"] = 2
        result["reasons"].append("system_error")

    elif result["user_frustrated"]:
        # User is frustrated — the previous bot reply was probably bad
        result["auto_rating"] = 2
        result["reasons"].append("user_frustrated")

    elif result["escalation_offered"] and not result["user_wants_agent"]:
        # Bot offered agent when user didn't ask — could be PII or frustration detection
        # Not necessarily bad, but worth flagging
        result["reasons"].append("escalation_triggered")

    elif result["user_wants_agent"]:
        # User explicitly asked for agent — bot couldn't resolve their issue
        result["auto_rating"] = 2
        result["reasons"].append("user_requested_agent")

    elif result["is_short"]:
        result["auto_rating"] = 2
        result["reasons"].append("response_too_short")

    elif result["user_satisfied"]:
        result["auto_rating"] = 1
        result["reasons"].append("user_satisfied")

    # Check for repeated question (user asked the same thing twice)
    if len(history) >= 4:
        prev_user_msgs = [h["text"].lower().strip() for h in history if h["role"] == "user"]
        if len(prev_user_msgs) >= 2 and prev_user_msgs[-1] == prev_user_msgs[-2]:
            result["auto_rating"] = 2
            result["reasons"].append("repeated_question")

    return result


def _log_event(session_id: str, event: dict):
    """Log a detection event for the session."""
    with _events_lock:
        _events.setdefault(session_id, []).append({
            **event,
            "timestamp": time.time(),
        })


def _auto_rate_if_needed(record_id: str, detection: dict):
    """Send auto-rating to ADP if confidence is high enough."""
    if not record_id or detection["auto_rating"] is None:
        return

    try:
        client = _get_lke_client()
        app_key = _env("ADP_APP_KEY", required=True)
        req = lke_models.RateMsgRecordRequest()
        req.BotAppKey = app_key
        req.RecordId = record_id
        req.Score = detection["auto_rating"]
        if detection["reasons"]:
            req.Reasons = [r[:20] for r in detection["reasons"][:5]]
        client.RateMsgRecord(req)
        print(f"  [AUTO-RATE] record={record_id[:16]}... "
              f"score={detection['auto_rating']} "
              f"reasons={detection['reasons']}", flush=True)
    except Exception as e:
        print(f"  [AUTO-RATE ERROR] {e}", flush=True)


# ============================================================
# HTML TEMPLATE
# ============================================================

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>TCShop Customer Support</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }

        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #f0f2f5;
            height: 100vh;
            display: flex;
            justify-content: center;
            align-items: center;
        }

        .chat-container {
            width: 100%;
            max-width: 480px;
            height: 90vh;
            max-height: 750px;
            background: #fff;
            border-radius: 16px;
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.12);
            display: flex;
            flex-direction: column;
            overflow: hidden;
        }

        .chat-header {
            background: linear-gradient(135deg, #1a73e8, #0d47a1);
            color: white;
            padding: 14px 20px;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .chat-header-text h1 { font-size: 16px; font-weight: 600; }
        .chat-header-text p { font-size: 11px; opacity: 0.85; margin-top: 2px; }

        .header-actions { display: flex; gap: 8px; align-items: center; }

        .header-btn {
            background: rgba(255,255,255,0.2);
            border: none;
            color: white;
            padding: 6px 12px;
            border-radius: 6px;
            cursor: pointer;
            font-size: 12px;
            transition: background 0.2s;
        }
        .header-btn:hover { background: rgba(255,255,255,0.35); }

        .session-bar {
            background: #e8edf2;
            padding: 6px 16px;
            font-size: 11px;
            color: #666;
            display: flex;
            justify-content: space-between;
            border-bottom: 1px solid #ddd;
        }

        .chat-messages {
            flex: 1;
            overflow-y: auto;
            padding: 16px;
            display: flex;
            flex-direction: column;
            gap: 10px;
        }

        .message {
            max-width: 82%;
            padding: 10px 14px;
            border-radius: 14px;
            font-size: 14px;
            line-height: 1.5;
            word-wrap: break-word;
            animation: fadeIn 0.25s ease;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(6px); }
            to { opacity: 1; transform: translateY(0); }
        }

        .message.bot {
            background: #f0f2f5;
            color: #1a1a1a;
            align-self: flex-start;
            border-bottom-left-radius: 4px;
        }

        .message.user {
            background: #1a73e8;
            color: white;
            align-self: flex-end;
            border-bottom-right-radius: 4px;
        }

        .message.system {
            background: #fff3cd;
            color: #856404;
            align-self: center;
            font-size: 13px;
            text-align: center;
            border-radius: 8px;
            max-width: 90%;
        }

        .option-buttons {
            display: flex;
            flex-direction: column;
            gap: 6px;
            margin-top: 8px;
            align-self: flex-start;
            max-width: 82%;
            animation: fadeIn 0.25s ease;
        }

        .option-btn {
            background: white;
            border: 2px solid #1a73e8;
            color: #1a73e8;
            padding: 10px 16px;
            border-radius: 10px;
            cursor: pointer;
            font-size: 13px;
            font-weight: 500;
            text-align: left;
            transition: all 0.2s;
        }

        .option-btn:hover {
            background: #1a73e8;
            color: white;
        }

        .option-btn:disabled {
            opacity: 0.5;
            cursor: not-allowed;
        }

        .typing-indicator {
            align-self: flex-start;
            padding: 10px 14px;
            background: #f0f2f5;
            border-radius: 14px;
            border-bottom-left-radius: 4px;
            display: none;
        }

        .typing-indicator span {
            display: inline-block;
            width: 7px;
            height: 7px;
            background: #999;
            border-radius: 50%;
            margin: 0 2px;
            animation: bounce 1.4s infinite ease-in-out;
        }

        .typing-indicator span:nth-child(2) { animation-delay: 0.2s; }
        .typing-indicator span:nth-child(3) { animation-delay: 0.4s; }

        @keyframes bounce {
            0%, 80%, 100% { transform: translateY(0); }
            40% { transform: translateY(-5px); }
        }

        .chat-input {
            display: flex;
            padding: 12px 16px;
            border-top: 1px solid #e8e8e8;
            background: #fff;
            gap: 8px;
        }

        .chat-input input {
            flex: 1;
            padding: 10px 16px;
            border: 1px solid #ddd;
            border-radius: 24px;
            font-size: 14px;
            outline: none;
            transition: border-color 0.2s;
        }

        .chat-input input:focus { border-color: #1a73e8; }

        .send-btn {
            width: 40px;
            height: 40px;
            border: none;
            background: #1a73e8;
            color: white;
            border-radius: 50%;
            cursor: pointer;
            font-size: 16px;
            display: flex;
            align-items: center;
            justify-content: center;
            transition: background 0.2s;
        }

        .send-btn:hover { background: #1557b0; }
        .send-btn:disabled { background: #ccc; cursor: not-allowed; }

        .chat-messages a { color: #1a73e8; text-decoration: underline; }
        .message.bot h1, .message.bot h2, .message.bot h3 {
            font-size: 14px; font-weight: 700; margin: 8px 0 4px 0;
        }
        .message.bot h3:first-child { margin-top: 0; }
        .message.bot ul, .message.bot ol { padding-left: 18px; margin: 6px 0; }
        .message.bot p { margin: 4px 0; }
        .message.bot table {
            border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 12px;
        }
        .message.bot th, .message.bot td {
            border: 1px solid #ddd; padding: 6px 8px; text-align: left;
        }
        .message.bot th { background: #e8e8e8; font-weight: 600; }
        .message.bot code {
            background: #e8e8e8; padding: 2px 4px; border-radius: 3px; font-size: 13px;
        }
        .message.bot strong { font-weight: 600; }

        .feedback-row {
            display: flex;
            gap: 6px;
            align-self: flex-start;
            margin-top: -4px;
            animation: fadeIn 0.25s ease;
        }
        .feedback-btn {
            background: none;
            border: 1px solid #ddd;
            border-radius: 6px;
            padding: 3px 8px;
            cursor: pointer;
            font-size: 14px;
            color: #888;
            transition: all 0.2s;
        }
        .feedback-btn:hover { background: #f0f2f5; color: #333; }
        .feedback-btn.active-up { background: #e6f4ea; border-color: #34a853; color: #34a853; }
        .feedback-btn.active-down { background: #fce8e6; border-color: #ea4335; color: #ea4335; }
        .feedback-btn:disabled { cursor: default; opacity: 0.7; }
    </style>
</head>
<body>
    <div class="chat-container">
        <div class="chat-header">
            <div class="chat-header-text">
                <h1>TCShop Customer Support</h1>
                <p>Powered by Tencent Cloud ADP</p>
            </div>
            <div class="header-actions">
                <button class="header-btn" onclick="clearChat()" title="New conversation">New Chat</button>
            </div>
        </div>
        <div class="session-bar">
            <span id="sessionInfo">Session: loading...</span>
            <span id="visitorInfo"></span>
        </div>
        <div class="chat-messages" id="messages">
            <div class="message bot" id="welcomeMsg">
                Bine ați venit la Suportul TCShop! 👋<br>
                Welcome to TCShop Support! 👋<br><br>
                📦 Comenzi / Orders<br>
                🔄 Retururi / Returns<br>
                💳 Plăți / Payments<br>
                🚚 Livrări / Deliveries<br>
                🛍️ Produse / Products<br><br>
                Cu ce vă pot ajuta? / How can I help?
            </div>
            <div class="typing-indicator" id="typing">
                <span></span><span></span><span></span>
            </div>
        </div>
        <div class="chat-input">
            <input type="text" id="userInput" placeholder="Type your message..." autocomplete="off" />
            <button class="send-btn" id="sendBtn" onclick="sendMessage()">➤</button>
        </div>
    </div>

    <script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
    <script>
        marked.setOptions({ breaks: true, gfm: true });

        function generateId() {
            if (crypto.randomUUID) return crypto.randomUUID();
            return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
                const r = Math.random() * 16 | 0;
                return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
            });
        }
        const LTM_STORAGE_KEY = 'tcshop_visitor_session';
        let sessionId = (function() {
            try {
                const stored = localStorage.getItem(LTM_STORAGE_KEY);
                if (stored) return stored;
            } catch (e) {}
            const id = generateId();
            try { localStorage.setItem(LTM_STORAGE_KEY, id); } catch (e) {}
            return id;
        })();
        const userId = 'user-' + generateId().slice(0, 8);
        let messageCount = 0;

        const messagesDiv = document.getElementById('messages');
        const typingDiv = document.getElementById('typing');
        const userInput = document.getElementById('userInput');
        const sendBtn = document.getElementById('sendBtn');

        updateSessionBar();

        userInput.addEventListener('keydown', e => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                sendMessage();
            }
        });

        function updateSessionBar() {
            document.getElementById('sessionInfo').textContent =
                'Session: ' + sessionId.slice(0, 8) + '...';
            document.getElementById('visitorInfo').textContent =
                'Visitor: web-' + sessionId.slice(0, 12);
        }

        function addMessage(text, type) {
            const div = document.createElement('div');
            div.className = 'message ' + type;
            if (type === 'bot') {
                div.innerHTML = marked.parse(text);
            } else if (type === 'user') {
                div.textContent = text;
            } else {
                div.innerHTML = text;
            }
            messagesDiv.insertBefore(div, typingDiv);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
            return div;
        }

        function addOptionButtons(options) {
            const container = document.createElement('div');
            container.className = 'option-buttons';
            options.forEach(opt => {
                const btn = document.createElement('button');
                btn.className = 'option-btn';
                btn.textContent = opt;
                btn.onclick = () => selectOption(opt, container);
                container.appendChild(btn);
            });
            messagesDiv.insertBefore(container, typingDiv);
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
        }

        function addDetectionTag(botDiv, label, color) {
            const tag = document.createElement('div');
            tag.style.cssText = 'font-size:10px;margin-top:4px;padding:2px 6px;'
                + 'border-radius:4px;display:inline-block;color:white;background:' + color;
            tag.textContent = label;
            botDiv.appendChild(tag);
        }

        function addFeedbackButtons(recordId) {
            const row = document.createElement('div');
            row.className = 'feedback-row';

            const upBtn = document.createElement('button');
            upBtn.className = 'feedback-btn';
            upBtn.innerHTML = '&#x1F44D;';
            upBtn.title = 'Helpful';
            upBtn.onclick = () => rateBotReply(recordId, 1, upBtn, downBtn);

            const downBtn = document.createElement('button');
            downBtn.className = 'feedback-btn';
            downBtn.innerHTML = '&#x1F44E;';
            downBtn.title = 'Not helpful';
            downBtn.onclick = () => rateBotReply(recordId, 2, upBtn, downBtn);

            row.appendChild(upBtn);
            row.appendChild(downBtn);
            messagesDiv.insertBefore(row, typingDiv);
        }

        async function rateBotReply(recordId, score, upBtn, downBtn) {
            upBtn.disabled = true;
            downBtn.disabled = true;
            if (score === 1) {
                upBtn.classList.add('active-up');
            } else {
                downBtn.classList.add('active-down');
            }
            try {
                const body = {
                    record_id: recordId,
                    score: score,
                    session_id: sessionId,
                };
                if (score === 2) body.reasons = ['user_rated_dislike'];
                await fetch('/rate', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body),
                });
            } catch (e) {
                console.error('Rating failed:', e);
            }
        }

        function selectOption(text, container) {
            container.querySelectorAll('.option-btn').forEach(b => b.disabled = true);
            sendMessageText(text);
        }

        async function sendMessage() {
            const text = userInput.value.trim();
            if (!text) return;
            userInput.value = '';
            sendMessageText(text);
        }

        async function sendMessageText(text) {
            addMessage(text, 'user');
            messageCount++;
            sendBtn.disabled = true;
            userInput.disabled = true;
            typingDiv.style.display = 'block';
            messagesDiv.scrollTop = messagesDiv.scrollHeight;

            try {
                const resp = await fetch('/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        message: text,
                        session_id: sessionId,
                        user_id: userId,
                    }),
                });
                const data = await resp.json();
                if (data.error) {
                    addMessage('Sorry, something went wrong. Please try again.', 'system');
                } else {
                    const botDiv = addMessage(data.reply, 'bot');
                    if (data.detection) {
                        const d = data.detection;
                        if (d.escalation) {
                            addDetectionTag(botDiv, 'Escalation detected', '#e8a735');
                        }
                        if (d.auto_rating === 2) {
                            addDetectionTag(botDiv, 'Auto: bad (' + d.reasons.join(', ') + ')', '#ea4335');
                        } else if (d.auto_rating === 1) {
                            addDetectionTag(botDiv, 'Auto: good', '#34a853');
                        }
                    }
                    if (data.record_id) {
                        addFeedbackButtons(data.record_id);
                    }
                    if (data.options && data.options.length > 0) {
                        addOptionButtons(data.options);
                    }
                }
            } catch (err) {
                addMessage('Connection error. Please refresh and try again.', 'system');
            } finally {
                typingDiv.style.display = 'none';
                sendBtn.disabled = false;
                userInput.disabled = false;
                userInput.focus();
            }
        }

        async function clearChat() {
            try {
                await fetch('/clear', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ session_id: sessionId }),
                });
            } catch (e) {}

            // Keep same sessionId (and thus same visitor_id) so long-term memory can recall in this new conversation
            messageCount = 0;
            updateSessionBar();

            const msgs = messagesDiv.querySelectorAll('.message:not(#welcomeMsg), .option-buttons, .feedback-row');
            msgs.forEach(m => m.remove());

            addMessage('Chat cleared. Starting a new conversation (same visitor for memory recall).', 'system');
            preConnect();
            userInput.focus();
        }

        // Pre-connect WebSocket on page load for faster first message
        async function preConnect() {
            try {
                const resp = await fetch('/connect', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ session_id: sessionId }),
                });
                const data = await resp.json();
                if (data.visitor_id) {
                    document.getElementById('visitorInfo').textContent =
                        'Visitor: ' + data.visitor_id;
                }
            } catch (e) {}
        }
        preConnect();

        userInput.focus();
    </script>
</body>
</html>
"""


# ============================================================
# FLASK ROUTES
# ============================================================

@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/connect", methods=["POST"])
def connect():
    """Pre-connect a WebSocket session so the first message is fast."""
    data = request.get_json()
    session_id = data.get("session_id") or str(uuid.uuid4())
    try:
        ws_chat = _get_or_create_session(session_id)
        return jsonify({
            "status": "connected",
            "session_id": session_id,
            "visitor_id": ws_chat.visitor_id,
        })
    except Exception as e:
        print(f"[CONNECT ERROR] {e}", flush=True)
        return jsonify({"error": str(e)}), 500


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json()
    message = (data.get("message") or "").strip()
    session_id = data.get("session_id") or str(uuid.uuid4())
    user_id = data.get("user_id", "anonymous")

    if not message:
        return jsonify({"error": "empty message"}), 400

    try:
        ws_chat = _get_or_create_session(session_id)

        # Get conversation history for context
        with _history_lock:
            history = _history.get(session_id, [])

        # Check if user's message indicates frustration about previous reply
        # If so, auto-rate the PREVIOUS bot reply as bad
        if history and history[-1]["role"] == "bot":
            prev_record_id = history[-1].get("record_id", "")
            if prev_record_id and _detect_frustration(message):
                threading.Thread(
                    target=_auto_rate_if_needed,
                    args=(prev_record_id, {
                        "auto_rating": 2,
                        "reasons": ["user_frustrated_after"],
                    }),
                    daemon=True,
                ).start()
            elif prev_record_id and _detect_satisfaction(message):
                threading.Thread(
                    target=_auto_rate_if_needed,
                    args=(prev_record_id, {
                        "auto_rating": 1,
                        "reasons": ["user_satisfied_after"],
                    }),
                    daemon=True,
                ).start()

        result = ws_chat.send_message(message)
        reply = result["text"]
        record_id = ws_chat.last_record_id
        if not record_id:
            record_id = _fetch_last_bot_record_id(session_id)

        # Record in history
        with _history_lock:
            hist = _history.setdefault(session_id, [])
            hist.append({"role": "user", "text": message})
            hist.append({"role": "bot", "text": reply, "record_id": record_id})

        # Auto-detect quality
        with _history_lock:
            full_history = list(_history.get(session_id, []))
        detection = _score_response_quality(message, reply, full_history)

        # Log event
        _log_event(session_id, {
            "user_msg": message,
            "bot_reply": reply[:200],
            "record_id": record_id,
            "detection": detection,
        })

        # Auto-rate current reply (errors, too short, etc.)
        if detection["auto_rating"] == 2 and detection["reasons"] != ["user_frustrated"]:
            threading.Thread(
                target=_auto_rate_if_needed,
                args=(record_id, detection),
                daemon=True,
            ).start()

        return jsonify({
            "reply": reply,
            "options": result.get("options", []),
            "record_id": record_id,
            "session_id": session_id,
            "visitor_id": ws_chat.visitor_id,
            "user_id": user_id,
            "detection": {
                "escalation": detection["escalation_offered"],
                "user_wants_agent": detection["user_wants_agent"],
                "auto_rating": detection["auto_rating"],
                "reasons": detection["reasons"],
            },
        })
    except Exception as e:
        print(f"[ERROR] {e}", flush=True)
        return jsonify({"error": str(e)}), 500


@app.route("/rate", methods=["POST"])
def rate():
    """Send thumbs up/down feedback to ADP via RateMsgRecord API."""
    data = request.get_json() or {}
    record_id = data.get("record_id", "")
    score = int(data.get("score", 0))  # 1 = thumbs up, 2 = thumbs down
    reasons = data.get("reasons")  # optional list for Dissatisfied Q&As (e.g. ["unhelpful"])

    if not record_id:
        return jsonify({"error": "missing record_id"}), 400
    if score not in (1, 2):
        return jsonify({"error": "score must be 1 (like) or 2 (dislike)"}), 400

    try:
        client = _get_lke_client()
        app_key = _env("ADP_APP_KEY", required=True)
        req = lke_models.RateMsgRecordRequest()
        req.BotAppKey = app_key
        req.RecordId = record_id
        req.Score = score
        if reasons and isinstance(reasons, list) and score == 2:
            req.Reasons = [str(r)[:20] for r in reasons[:5]]
        client.RateMsgRecord(req)
        return jsonify({"status": "ok", "score": score})
    except Exception as e:
        print(f"[RATE ERROR] {e}", flush=True)
        return jsonify({"error": str(e)}), 500


@app.route("/clear", methods=["POST"])
def clear():
    data = request.get_json()
    session_id = data.get("session_id")
    if session_id:
        _remove_session(session_id)
    return jsonify({"status": "ok"})


@app.route("/events", methods=["GET"])
def events():
    """View auto-detection event log for a session (or all sessions)."""
    session_id = request.args.get("session_id")
    with _events_lock:
        if session_id:
            return jsonify(_events.get(session_id, []))
        return jsonify({k: v for k, v in _events.items()})


@app.route("/health")
def health():
    with _sessions_lock:
        active = sum(1 for c in _sessions.values() if c.is_connected)
    with _events_lock:
        total_events = sum(len(v) for v in _events.values())
        escalations = sum(
            1 for evts in _events.values()
            for e in evts if e.get("detection", {}).get("escalation_offered")
        )
        auto_bad = sum(
            1 for evts in _events.values()
            for e in evts if e.get("detection", {}).get("auto_rating") == 2
        )
    return jsonify({
        "status": "ok",
        "active_sessions": active,
        "total_events": total_events,
        "escalations_detected": escalations,
        "auto_rated_bad": auto_bad,
    })


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    _load_dotenv()

    required_vars = ["TENCENT_SECRET_ID", "TENCENT_SECRET_KEY", "ADP_APP_KEY"]
    missing = [v for v in required_vars if not os.environ.get(v)]
    if missing:
        print(f"ERROR: Missing environment variables: {', '.join(missing)}")
        print("Set them in your .env file or environment.")
        sys.exit(1)

    print("=" * 50)
    print("  TCShop Customer Support Web Chat")
    print("  http://localhost:5000")
    print("=" * 50)

    app.run(host="0.0.0.0", port=5000, debug=False)
