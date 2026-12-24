"""Kararları agent.py verir, emirler Alpaca SANAL (paper) hesabına gider.
Adres sabit: paper-api. Bu dosya gerçek parayla emir gönderemez."""
import copy, json, os, sys, time, urllib.request
from datetime import datetime, timezone
import agent as A

BASE = "https://paper-api.alpaca.markets/v2"


def api(method, path, body=None):
    req = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body else None,
        headers={"APCA-API-KEY-ID": os.environ["ALPACA_KEY"],
                 "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET"],
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        text = r.read()
    return json.loads(text) if text else None


def order(symbol, side, cid, **size):
    o = api("POST", "/orders", dict(symbol=symbol, side=side, type="market",
            time_in_force="day", client_order_id=cid, **size))
    for _ in range(15):
        if o["status"] == "filled":
            return o["filled_qty"], float(o["filled_avg_price"])
        time.sleep(2)
        o = api("GET", "/orders/" + o["id"])
    api("DELETE", "/orders/" + o["id"])
    raise A.SafeStop("Emir zamanında dolmadı; Alpaca hesabını kontrol edin")


class Plan(A.Agent):
    """Kararı bir kopya üzerinde dener; hiçbir şey kaydetmez."""
    def __init__(self, state):
        self.s, self.decision = copy.deepcopy(state), None

    def save(self):
        pass

    def report(self, *args):
        self.decision = args


def step(agent, symbol, closes, price, now, ts):
    plan = Plan(agent.s)
    plan.step(symbol, closes, price, now, ts)
    agent.s.update(day=plan.s["day"], day_loss=agent.s["day_loss"] if plan.s["day"] == agent.s["day"] else 0.0)
    if not plan.decision:
        return
    _, oid, kind, _, amount, *_, why = plan.decision
    agent.ts = ts
    s = agent.s
    if kind == "ALIS":
        qty, avg = order(symbol, "buy", oid, notional=f"{int(amount * 100) / 100:.2f}")
        cost = float(qty) * avg
        s["cash"] -= cost
        s["position"] = {"id": oid, "symbol": symbol, "entry": avg,
                         "qty": float(qty), "qty_str": qty, "cost": cost}
        s["ordered"] = (s["ordered"] + [oid])[-200:]
        agent.save()
        agent.report(now, oid, kind, symbol, cost, avg, None, 0, price, why + " (Alpaca sanal)")
    else:
        p = s["position"]
        qty, avg = order(symbol, "sell", oid, qty=p["qty_str"])
        if abs(float(qty) - p["qty"]) > 1e-8:
            raise A.SafeStop("Satış miktarı uyuşmuyor")
        proceeds = float(qty) * avg
        pnl = proceeds - p["cost"]
        s["cash"] += proceeds
        s["position"] = None
        s["realized"] += pnl
        s["day_loss"] += max(0, -pnl)
        agent.save()
        agent.report(now, oid, kind, symbol, proceeds, p["entry"], avg, pnl, price, why + " (Alpaca sanal)")


def reconcile(agent):
    """Alpaca'daki SPY/QQQ pozisyonu kayıtlarla aynı olmalı."""
    held = {p["symbol"]: float(p["qty"]) for p in api("GET", "/positions") if p["symbol"] in A.SYMBOLS}
    p = agent.s["position"]
    mine = {p["symbol"]: p["qty"]} if p else {}
    if held.keys() != mine.keys() or any(abs(held[k] - mine[k]) > 1e-8 for k in mine):
        raise A.SafeStop(f"Pozisyon uyuşmuyor: Alpaca={held} kayıt={mine}")


def cycle(agent):
    reconcile(agent)
    if not api("GET", "/clock")["is_open"]:
        print("Piyasa kapalı, işlem yok")
        return
    market = {s: A.fetch(s) for s in A.SYMBOLS}
    held = agent.s["position"]
    now = datetime.now(timezone.utc)
    for s in sorted(A.SYMBOLS, key=lambda s: not (held and held["symbol"] == s)):
        closes, price, ts = market[s]
        if now.timestamp() - ts > A.MAX_AGE:
            print(f"{s}: fiyat eski, işlem yok")
            continue
        step(agent, s, closes, price, now, ts)
    agent.save()
    print(f"Tur tamam, nakit={agent.s['cash']:.2f}")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    halt = os.path.join(here, "HATA_DURDU.txt")
    if os.path.exists(halt):
        sys.exit("Ajan hata nedeniyle durmuştu. HATA_DURDU.txt dosyasını inceleyip silin.")
    if os.path.exists(os.path.join(here, "DUR")):
        print("DUR dosyası bulundu, ajan durdu.")
        return
    try:
        agent = A.Agent(os.path.join(here, "veri", "alpaca"))
        cycle(agent)
    except Exception as e:
        with open(halt, "w") as f:
            f.write(f"{datetime.now(timezone.utc)} {type(e).__name__}: {e}\n")
        print(f"GÜVENLİ DURUŞ: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
