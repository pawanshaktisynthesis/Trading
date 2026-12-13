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

import requests
from flask import Flask, jsonify, request

import bot

app = Flask(__name__)
PASSWORD = os.environ.get("DASHBOARD_PASSWORD")  # unset = the dashboard is open to anyone with the link
ON_BLOB = bool(os.environ.get("BLOB_READ_WRITE_TOKEN"))
LOCAL = Path(__file__).parent / ".data"
NO_STORE = "Storage is not connected yet. Connect a private Blob store to this project in Vercel, then redeploy."
SESSION_DAYS = 30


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
                   schedule=bool(os.environ.get("CRON_SECRET")))


@app.errorhandler(RuntimeError)
def data_problem(error):  # prices or storage unavailable: nothing was saved
    return jsonify(error=str(error)), 502
