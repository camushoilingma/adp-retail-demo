# Demo: Long-Term Memory (Tencent Cloud ADP)

This guide explains how to **enable** and **demo** the [Long-Term Memory](https://www.tencentcloud.com/document/product/1254/73194) feature so the chatbot remembers key facts about the user across conversations.

## What you need

- **ADP app** with long-term memory **enabled** (see below).
- **Stable `visitor_biz_id`** for each user. The platform ties memory to the **user** (via `VisitorBizId`) and the **application**. If you use a new random ID every time, there is no “returning user” and nothing to recall.

## 1. Enable long-term memory in ADP

1. In **Tencent Cloud Console**, open your application.
2. Go to **Application → Variable and Memory** (or **Application Overview** as per [the doc](https://www.tencentcloud.com/document/product/1254/73194)).
3. Enable **Long-Term Memory** and set the **retention period** if needed.
4. Publish the app so the workflow uses the updated config.

Without this, the Chat API will not summarize or recall memory, even if you send `VisitorBizId`.

## 2. How this repo uses `VisitorBizId`

- **Web chat** (`web_chat.py`): sends `VisitorBizId = "web-{session_id[:12]}"`. The session ID is persisted in the browser (localStorage) so the **same visitor** is reused across page reloads and new conversations.
- **CLI** (`chatbot_workflow.py`): by default uses a **new random** visitor each run (`visitor-{uuid}`). For a **CLI demo** of LTM, use a **fixed** visitor ID (see below).

So for a **web demo**, once LTM is enabled, the same browser session (same stored session ID) is the same “user” and memory can be recalled in new conversations.

## 3. Web demo script (same user across reloads)

1. **Enable LTM** in ADP as above and open the web chat (e.g. `python web_chat.py` → http://localhost:5000).
2. **First conversation — give the bot something to remember**
   - e.g. *“My name is Alex and I’m vegetarian.”*
   - Ask a few other questions so the dialogue has enough content for the **Long-Term Memory Summarization** to run (it runs after each round).
3. **Start a new conversation** (click “New conversation” in the UI). The app keeps the same **visitor ID** (same user), so the new chat still belongs to “Alex”.
4. **Trigger recall**
   - e.g. *“What’s my name?”* or *“Recommend a restaurant for me.”*
   - The bot should use **Long-Term Memory Recall** and answer with your name or vegetarian-friendly options.
5. **Optional: new tab / later visit**
   - Close the tab and open the chat again (or use another tab). Because the session ID is stored in localStorage, you are still the same visitor, so the bot can still recall “Alex” and “vegetarian” in a new conversation.

If the bot does **not** recall, check:

- LTM is enabled and the app is published.
- You are not using a new session (e.g. incognito or cleared storage) so the same `VisitorBizId` is sent.
- You gave clear, memorable information in the first conversation and had at least one full round so summarization could run.

## 4. CLI demo (fixed visitor ID)

By default the CLI creates a **new** visitor every run, so LTM has nothing to recall. To **demo LTM from the CLI**, use a **fixed** visitor ID so multiple runs share the same user memory.

Example with an env-based fixed visitor:

```bash
# First run: teach the bot something
ADP_VISITOR_ID=demo-user-alice python chatbot_workflow.py ws-chat
# You: My name is Alice and I prefer gluten-free options.

# Second run (same visitor = same user)
ADP_VISITOR_ID=demo-user-alice python chatbot_workflow.py ws-chat
# You: What's my name? What can you recommend for me?
```

If your `chatbot_workflow.py` does not yet support `ADP_VISITOR_ID`, add it: when set, use it as `VisitorBizId` instead of `visitor-{uuid}` (see code change below).

## 5. Summary

| Requirement | How it’s done here |
|------------|---------------------|
| **LTM enabled** | Application → Variable and Memory in ADP |
| **Stable user** | Web: same session ID (persisted in localStorage) → same `VisitorBizId`. CLI: use fixed `ADP_VISITOR_ID`. |
| **Chat API** | `VisitorBizId` is sent in both WebSocket token and dialog calls; no extra code needed once LTM is on. |

Memory is stored in **SYS.Memory** per (application, user). Summarization runs after each round; recall runs when starting new conversations for that user. For more detail, see [Long-Term Memory](https://www.tencentcloud.com/document/product/1254/73194).
