"""Web app for the trading bot: dashboard API, password gate, budget setting and the daily run.

Runs on Vercel (Flask). The portfolio lives in a private Vercel Blob store; on your own machine,
without a store, it falls back to files in .data/.
"""
import hashlib
import hmac
import json
import os
import time
from pathlib import Path

import anthropic
import requests
from flask import Flask, jsonify, request

import bot

app = Flask(__name__)
PASSWORD = os.environ.get("DASHBOARD_PASSWORD")  # unset = the dashboard is open to anyone with the link
ON_BLOB = bool(os.environ.get("BLOB_READ_WRITE_TOKEN"))
LOCAL = Path(__file__).parent / ".data"
NO_STORE = "Storage is not connected yet. Connect a private Blob store to this project in Vercel, then redeploy."
SESSION_DAYS = 30
CHAT_MODEL = "anthropic/claude-opus-5.5"  # Vercel AI Gateway's name for claude-opus-5-5
CHAT_PER_DAY = 40  # a leaked password must not be able to run up a model bill


# ---------- storage ----------

def load(name):
    if ON_BLOB:
        from vercel.blob import sync as blob
        try:
            url = blob.head_blob(name).url
        except blob.BlobNotFoundError:
            return None
        # cache=0 reads from origin. The CDN copy can lag a write by a minute, which let a burst of
        # wrong passwords slip past the lockout and could lose a budget change made just before a run.
        r = requests.get(url, params={"cache": "0"}, timeout=20,
                         headers={"Authorization": f"Bearer {os.environ['BLOB_READ_WRITE_TOKEN']}"})
        r.raise_for_status()
        raw = r.content
    elif "VERCEL" in os.environ:  # Vercel's own disk is wiped between requests: never keep a portfolio there
        raise RuntimeError(NO_STORE)
    else:
        raw = (LOCAL / name).read_bytes() if (LOCAL / name).exists() else None
    return json.loads(raw) if raw else None


def save(name, obj):
    raw = json.dumps(obj).encode()
    if ON_BLOB:
        from vercel.blob import sync as blob
        blob.put_blob(name, raw, access="private", allow_overwrite=True,
                      content_type="application/json", cache_control_max_age=60)
    elif "VERCEL" in os.environ:
        raise RuntimeError(NO_STORE)
    else:
        LOCAL.mkdir(exist_ok=True)
        (LOCAL / name).write_bytes(raw)


# ---------- password gate ----------

def _sign(expiry):
    return hmac.new(PASSWORD.encode(), f"session:{expiry}".encode(), "sha256").hexdigest()


def authed():
    if not PASSWORD:
        return True
    expiry, _, sig = request.cookies.get("session", "").partition(".")
    return expiry.isdigit() and int(expiry) > time.time() and hmac.compare_digest(sig, _sign(expiry))


@app.post("/api/login")
def login():
    if not PASSWORD:
        return jsonify(ok=True)
    # counted per address, so a stranger hammering the login cannot lock the owner out
    address = request.headers.get("x-real-ip") or request.remote_addr or "unknown"
    key = f"fails-{hashlib.sha256(address.encode()).hexdigest()[:16]}.json"
    guard = load(key) or {"fails": 0, "until": 0}
    if guard["until"] > time.time():
        return jsonify(error="Too many wrong attempts. Try again in 15 minutes."), 429
    given = str((request.get_json(silent=True) or {}).get("password", ""))
    if not hmac.compare_digest(given.encode(), PASSWORD.encode()):
        fails = guard["fails"] + 1
        save(key, {"fails": fails % 5, "until": time.time() + 900 if fails >= 5 else 0})
        left = 5 - fails
        return jsonify(error="Wrong password. " + (f"{left} more {'try' if left == 1 else 'tries'} before a 15-minute lock."
                                                   if left > 0 else "Locked for 15 minutes.")), 401
    if guard["fails"]:
        save(key, {"fails": 0, "until": 0})
    expiry = int(time.time()) + SESSION_DAYS * 86400
    resp = jsonify(ok=True)
    resp.set_cookie("session", f"{expiry}.{_sign(expiry)}", max_age=SESSION_DAYS * 86400,
                    httponly=True, secure="VERCEL" in os.environ, samesite="Strict")
    return resp


# ---------- dashboard ----------

def refresh(budget=None, sync=False):
    """Run the bot for the saved (or a new) budget and store the result. None until a budget exists."""
    portfolio = load("portfolio.json")
    budget = budget or (portfolio or {}).get("budget")
    if not budget:
        return None
    portfolio, data = bot.daily(portfolio, budget, load("broker.json"), sync)
    save("portfolio.json", portfolio)
    save("report.json", data)
    return data


@app.get("/api/state")
def state():
    if not authed():
        return jsonify(error="login"), 401
    return jsonify(dict(load("report.json") or {"setup": True}, protected=bool(PASSWORD)))


@app.post("/api/budget")
def set_budget():
    if not authed():
        return jsonify(error="login"), 401
    try:
        budget = float((request.get_json(silent=True) or {}).get("budget"))
        assert 1000 <= budget <= 1e9
    except (TypeError, ValueError, AssertionError):
        return jsonify(error="Enter a budget between ₹1,000 and ₹100 crore."), 400
    return jsonify(dict(refresh(budget), protected=bool(PASSWORD)))


@app.post("/api/chat")
def chat():
    """Answer a question about the bot's latest report. The model is reached through Vercel AI Gateway."""
    if not (authed() or machine()):
        return jsonify(error="login"), 401
    # on Vercel each request carries a short-lived token for the gateway; elsewhere set AI_GATEWAY_API_KEY
    key = os.environ.get("AI_GATEWAY_API_KEY") or request.headers.get("x-vercel-oidc-token")
    if not key:
        return jsonify(error="The chat is not connected to a model yet."), 503
    report = load("report.json")
    if not report:
        return jsonify(error="Set a budget first."), 400
    try:
        turns = [{"role": m["role"], "content": str(m["content"])[:2000]} for m in (request.get_json(silent=True) or {})["messages"][-12:]]
        while turns and turns[0]["role"] != "user":  # the kept history must open with the user's turn
            turns.pop(0)
        assert turns and turns[-1]["role"] == "user" and all(m["role"] in ("user", "assistant") and m["content"].strip() for m in turns)
    except (KeyError, TypeError, AssertionError):
        return jsonify(error="Type a question first."), 400
    today, used = time.strftime("%Y-%m-%d"), load("chat.json") or {}
    count = used.get("n", 0) if used.get("day") == today else 0
    if count >= CHAT_PER_DAY:
        return jsonify(error=f"That is {CHAT_PER_DAY} questions today, the daily limit. It resets at midnight UTC."), 429
    save("chat.json", {"day": today, "n": count + 1})
    try:
        # shortcut: waits for the whole answer, switch to streaming if replies feel slow
        reply = anthropic.Anthropic(api_key=key, base_url="https://ai-gateway.vercel.sh", timeout=120).messages.create(
            model=CHAT_MODEL, max_tokens=4000, output_config={"effort": "low"}, messages=turns,
            system=[{"type": "text", "text": bot.briefing(report), "cache_control": {"type": "ephemeral"}}])
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return jsonify(error="The model refused this project's credentials. Check AI Gateway in the Vercel dashboard."), 503
    except anthropic.RateLimitError:
        return jsonify(error="The model is busy. Try again in a minute."), 429
    except anthropic.APIStatusError as e:
        return jsonify(error=f"The model could not answer ({e.status_code}). Try again, or check AI Gateway credits in Vercel."), 502
    except anthropic.APIConnectionError:
        return jsonify(error="Could not reach the model. Try again."), 502
    if reply.stop_reason == "refusal":
        return jsonify(reply="I can't help with that one. Ask me about the bot's orders, your holdings or how the rules work.")
    return jsonify(reply="".join(block.text for block in reply.content if block.type == "text").strip())


def machine():
    """True for callers holding the project's CRON_SECRET: Vercel Cron, and Claude pushing an Upstox snapshot."""
    secret = os.environ.get("CRON_SECRET")
    return bool(secret) and hmac.compare_digest(request.headers.get("Authorization", ""), f"Bearer {secret}")


@app.post("/api/broker")
def broker():
    """Store a snapshot of the real Upstox account and correct the model portfolio to match it.

    Upstox's official MCP only works inside Claude, so Claude reads the account and posts it here.
    """
    if not machine():
        return jsonify(error="unauthorized"), 401
    body = request.get_json(silent=True) or {}
    try:
        snapshot = {"as_of": str(body["as_of"])[:40], "cash": float(body["cash"]), "holdings": [
            {"symbol": str(h["symbol"])[:20], "qty": int(h["qty"]), "avg_price": float(h["avg_price"]),
             "last_price": float(h["last_price"])} for h in body["holdings"]]}
        assert all(h["qty"] > 0 and h["avg_price"] > 0 for h in snapshot["holdings"])
    except (KeyError, TypeError, ValueError, AssertionError):
        return jsonify(error="Expected as_of, cash and holdings[{symbol, qty, avg_price, last_price}]."), 400
    previous = load("broker.json")
    save("broker.json", snapshot)
    data = refresh(sync=True)
    return jsonify(ok=True, synced=bool(data), positions=data and data["positions"],
                   previous_sync=previous and previous["as_of"])


@app.get("/api/cron")
def cron():
    """Daily run, called by Vercel Cron with the project's CRON_SECRET."""
    if not machine():
        return jsonify(error="unauthorized"), 401
    data = refresh()
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if data and token and chat:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": bot.message(data)}, timeout=20)
    return jsonify(ok=True, date=data and data["date"], summary=data and bot.message(data))


@app.get("/api/health")
def health():
    """What is wired up. Shows no portfolio data, so it needs no login."""
    return jsonify(storage=ON_BLOB, prices=bot.fetch("^NSEI") is not None, password=bool(PASSWORD),
                   schedule=bool(os.environ.get("CRON_SECRET")), news=bool(bot.headlines("Nifty", 1)),
                   chat=bool(os.environ.get("AI_GATEWAY_API_KEY") or request.headers.get("x-vercel-oidc-token")))


@app.errorhandler(RuntimeError)
def data_problem(error):  # prices or storage unavailable: nothing was saved
    return jsonify(error=str(error)), 502
