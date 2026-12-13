import numpy as np
import pandas as pd
import pytest

import app as web
import bot


@pytest.fixture
def client(tmp_path, monkeypatch):
    idx = pd.bdate_range("2020-01-01", periods=400)
    rng = np.random.default_rng(0)
    c = pd.DataFrame({s: 100 * np.exp(np.cumsum(rng.normal(0.0005 * i, 0.01, 400))) for i, s in enumerate(("BBB", "CCC", "AAA"))}, index=idx)
    P = {"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": c * 0 + 1e7}
    monkeypatch.setattr(bot, "load_market", lambda symbols: (P, c["AAA"], []))
    monkeypatch.setattr(bot, "membership", lambda calendar, symbols: pd.DataFrame(True, index=calendar, columns=symbols))
    monkeypatch.setattr(bot, "news", lambda names: {"market": [], "stocks": {s: [{"title": f"{n} wins order", "source": "Mint", "link": "https://x.test/1", "date": "2021-07-13"}] for s, n in names.items()}})
    monkeypatch.delenv("AI_GATEWAY_API_KEY", raising=False)
    monkeypatch.setattr(web, "LOCAL", tmp_path)
    monkeypatch.setattr(web, "ON_BLOB", False)
    monkeypatch.setattr(web, "PASSWORD", None)
    return web.app.test_client()


def test_budget_is_set_and_changed_from_the_dashboard(client):
    assert client.get("/api/state").json == {"setup": True, "protected": False}
    assert client.post("/api/budget", json={"budget": "lots"}).status_code == 400
    assert client.post("/api/budget", json={"budget": 5}).status_code == 400

    first = client.post("/api/budget", json={"budget": 12000}).json
    assert first["budget"] == 12000 and first["cash"] == 12000 and first["slots"] == 1 and first["orders"]
    assert client.get("/api/state").json["budget"] == 12000  # saved, not just returned
    assert first["backtest"]["start"] == 25000                # the pre-computed record closest to this budget

    raised = client.post("/api/budget", json={"budget": 18000}).json
    assert raised["budget"] == 18000 and raised["cash"] == 18000  # the extra 6,000 is a deposit
    bigger = {o["symbol"]: o["qty"] for o in raised["orders"]}
    assert all(bigger[o["symbol"]] > o["qty"] for o in first["orders"])  # waiting buys are re-sized


def test_failed_price_download_changes_nothing(client, monkeypatch):
    client.post("/api/budget", json={"budget": 40000})
    monkeypatch.setattr(bot, "load_market", lambda symbols: (_ for _ in ()).throw(RuntimeError("Yahoo is down")))
    r = client.post("/api/budget", json={"budget": 90000})
    assert r.status_code == 502 and r.json == {"error": "Yahoo is down"}
    assert client.get("/api/state").json["budget"] == 40000


def test_password_gate(client, monkeypatch):
    monkeypatch.setattr(web, "PASSWORD", "open sesame")
    assert client.get("/api/state").status_code == 401
    assert client.post("/api/budget", json={"budget": 40000}).status_code == 401
    assert client.post("/api/login", json={"password": "guess"}).status_code == 401

    client.set_cookie("session", "9999999999.forged")
    assert client.get("/api/state").status_code == 401

    assert client.post("/api/login", json={"password": "open sesame"}).status_code == 200
    assert client.get("/api/state").json == {"setup": True, "protected": True}


def test_repeated_wrong_passwords_lock_the_login(client, monkeypatch):
    monkeypatch.setattr(web, "PASSWORD", "open sesame")
    said = [client.post("/api/login", json={"password": "guess"}).json["error"] for _ in range(5)]
    assert said[0] == "Wrong password. 4 more tries before a 15-minute lock."
    assert said[3] == "Wrong password. 1 more try before a 15-minute lock." and said[4] == "Wrong password. Locked for 15 minutes."
    assert client.post("/api/login", json={"password": "open sesame"}).status_code == 429


def test_daily_run_needs_the_cron_secret(client, monkeypatch):
    assert client.get("/api/cron").status_code == 401  # no secret configured: nobody can trigger it
    monkeypatch.setenv("CRON_SECRET", "s3cret-value-1234")
    assert client.get("/api/cron", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = {"Authorization": "Bearer s3cret-value-1234"}
    assert client.get("/api/cron", headers=ok).json == {"ok": True, "date": None, "summary": None}  # no budget yet
    client.post("/api/budget", json={"budget": 40000})
    reply = client.get("/api/cron", headers=ok).json
    assert reply["date"] == "2021-07-13" and "BUY" in reply["summary"]
    assert client.get("/api/state").json["orders"]


def test_on_vercel_without_storage_it_refuses_instead_of_losing_the_portfolio(client, monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    r = client.get("/api/state")
    assert r.status_code == 502 and "Storage is not connected" in r.json["error"]


def test_upstox_snapshot_needs_the_secret_and_corrects_the_portfolio(client, monkeypatch):
    snap = {"as_of": "13 Dec 2026", "cash": 0, "holdings": [
        {"symbol": "AAA", "qty": 3, "avg_price": 150.0, "last_price": 200.0},
        {"symbol": "GOLD", "qty": 5, "avg_price": 100.0, "last_price": 90.0}]}
    assert client.post("/api/broker", json=snap).status_code == 401
    monkeypatch.setenv("CRON_SECRET", "s3cret-value-1234")
    auth = {"Authorization": "Bearer s3cret-value-1234"}
    assert client.post("/api/broker", json={"cash": "x"}, headers=auth).status_code == 400
    assert client.post("/api/broker", json=snap, headers=auth).json == {"ok": True, "synced": False, "positions": None, "previous_sync": None}

    client.post("/api/budget", json={"budget": 40000})   # budget set after the snapshot: shown, not adopted
    assert client.get("/api/state").json["positions"] == []
    r = client.post("/api/broker", json=snap, headers=auth).json
    assert [(p["symbol"], p["qty"], p["entry"]) for p in r["positions"]] == [("AAA", 3, 150.0)]
    state = client.get("/api/state").json
    assert state["cash"] == 40000 - 3 * 150.0
    assert [(h["symbol"], h["managed"]) for h in state["broker"]["holdings"]] == [("AAA", True), ("GOLD", False)]
    assert all(o["symbol"] != "AAA" for o in state["orders"])   # no buy slip for a stock already held
    client.get("/api/cron", headers=auth)                       # a later daily run must not undo or redo the sync
    assert client.get("/api/state").json["cash"] == 40000 - 3 * 150.0


def test_login_lock_is_per_address(client, monkeypatch):
    monkeypatch.setattr(web, "PASSWORD", "open sesame")
    attacker, owner = {"x-real-ip": "203.0.113.9"}, {"x-real-ip": "198.51.100.7"}
    for _ in range(5):
        client.post("/api/login", json={"password": "guess"}, headers=attacker)
    assert client.post("/api/login", json={"password": "open sesame"}, headers=attacker).status_code == 429
    assert client.post("/api/login", json={"password": "open sesame"}, headers=owner).status_code == 200


def test_chat_answers_from_the_report_and_keeps_the_upstox_account_out(client, monkeypatch):
    ask = lambda text, **kw: client.post("/api/chat", json={"messages": [{"role": "user", "content": text}]}, **kw)
    assert ask("hi").status_code == 503                                   # no model connected
    monkeypatch.setenv("AI_GATEWAY_API_KEY", "test-key")
    assert ask("hi").status_code == 400                                   # no budget, so nothing to talk about
    monkeypatch.setenv("CRON_SECRET", "s3cret-value-1234")
    client.post("/api/budget", json={"budget": 40000})
    client.post("/api/broker", headers={"Authorization": "Bearer s3cret-value-1234"}, json={"as_of": "13 Dec 2026", "cash": 98765.43,
                "holdings": [{"symbol": "GOLDPRIVATE", "qty": 5, "avg_price": 100.0, "last_price": 90.0}]})
    sent = []

    class Fake:
        def __init__(self, **kw):
            self.messages = self

        def create(self, **kw):
            sent.append(kw)
            return type("Reply", (), {"stop_reason": "end_turn", "content": [type("B", (), {"type": "thinking"}), type("B", (), {"type": "text", "text": " Buy AAA. "})]})

    monkeypatch.setattr(web.anthropic, "Anthropic", Fake)
    assert client.post("/api/chat", json={"messages": []}).status_code == 400
    assert client.post("/api/chat", json={"messages": [{"role": "robot", "content": "x"}]}).status_code == 400
    history = [{"role": "assistant", "content": "old"}, {"role": "user", "content": "why AAA?"}]
    assert client.post("/api/chat", json={"messages": history}).json == {"reply": "Buy AAA."}
    prompt = sent[0]["system"][0]["text"]
    assert sent[0]["messages"] == history[1:] and sent[0]["model"] == web.CHAT_MODEL
    assert '"ranks"' in prompt and "wins order" in prompt and "98765" not in prompt and "GOLDPRIVATE" not in prompt
    assert prompt == bot.briefing({k: v for k, v in client.get("/api/state").json.items() if k != "protected"})  # same report, same bytes: it caches

    monkeypatch.setattr(web, "CHAT_PER_DAY", 1)
    assert ask("again").status_code == 429                                # the one answered above used today's allowance
    monkeypatch.setattr(web, "PASSWORD", "open sesame")
    assert ask("hi").status_code == 401
