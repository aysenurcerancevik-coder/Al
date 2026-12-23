"""Sanal (paper) al-sat ajanı. Gerçek emir GÖNDERMEZ.

python agent.py          sürekli döngü (5 dakikada bir)
python agent.py --once   tek tur (GitHub Actions bunu kullanır)
Acil durdurma: bu klasörde DUR adlı bir dosya oluşturun.
"""
import argparse, csv, json, os, sys, time, urllib.request
from datetime import datetime, timezone

SYMBOLS = ["SPY", "QQQ"]
START, FLOOR = 100.0, 95.0
RISK_PER_TRADE, DAILY_LOSS = 0.50, 1.00
STOP, TARGET = 0.03, 0.06          # risk/getiri 1:2
SLIP, FEE = 0.001, 0.0             # her yönde kayma; işlem başı komisyon (USD)
INTERVAL, MAX_AGE = 300, 900       # saniye
MIN_ORDER = 1.0
FIELDS = ["islem_no", "zaman", "fiyat_zamani", "kaynak", "piyasa_fiyati", "id", "tip", "sembol", "tutar", "alis", "satis", "net_kz",
          "komisyon", "hesap_degeri", "ana_sermaye", "kullanilabilir_kar", "neden"]


class SafeStop(Exception):
    pass


def fetch(symbol):
    """(tamamlanmış günlük kapanışlar, son fiyat, son fiyat zamanı)"""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1y&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return parse(json.load(r))


def parse(data):
    res = data["chart"]["result"][0]
    price = float(res["meta"]["regularMarketPrice"])
    ts = int(res["meta"]["regularMarketTime"])
    offset = res["meta"].get("gmtoffset", 0)
    today = (ts + offset) // 86400
    bars = zip(res["timestamp"], res["indicators"]["quote"][0]["close"])
    closes = [float(c) for t, c in bars if c is not None and (t + offset) // 86400 < today]
    if len(closes) < 50 or price <= 0:
        raise SafeStop("Eksik veya geçersiz veri")
    last_bar = max(t for t in res["timestamp"] if (t + offset) // 86400 < today)
    if ts - last_bar > 7 * 86400 or abs(price / closes[-1] - 1) > 0.15:
        raise SafeStop("Veri tutarsız: eski günlük bar veya aşırı fiyat sıçraması")
    return closes, price, ts


def sma(x, n):
    return sum(x[-n:]) / n


def rsi(x, n=14):
    d = [b - a for a, b in zip(x[-n - 1:-1], x[-n:])]
    up, down = sum(v for v in d if v > 0), -sum(v for v in d if v < 0)
    return 50.0 if up + down == 0 else 100 * up / (up + down)


def buy_signal(c):
    return c[-1] > sma(c, 50) and sma(c, 20) > sma(c, 50) and 40 <= rsi(c) <= 70


class Agent:
    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self.state_file = os.path.join(folder, "portfolio.json")
        self.log_file = os.path.join(folder, "islemler.csv")
        if os.path.exists(self.state_file):
            with open(self.state_file) as f:
                self.s = json.load(f)
        else:
            self.s = {"cash": START, "position": None, "day": "", "day_loss": 0.0,
                      "ordered": [], "realized": 0.0, "no": 0}

    def check_books(self):
        p = self.s["position"]
        book = self.s["cash"] + (p["cost"] if p else 0)
        if abs(book - START - self.s["realized"]) > 1e-6:
            raise SafeStop("Muhasebe uyuşmuyor")

    def save(self):
        self.check_books()
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.s, f, indent=2)
        os.replace(tmp, self.state_file)

    def equity(self, price=None):
        p = self.s["position"]
        if not p:
            return self.s["cash"]
        return self.s["cash"] + p["qty"] * (price or p["entry"]) * (1 - SLIP) - FEE

    def report(self, now, oid, kind, symbol, amount, buy, sell, pnl, price, why):
        self.s["no"] += 1
        self.save()
        stamp = datetime.fromtimestamp(self.ts, timezone.utc).isoformat(timespec="seconds")
        row = dict(zip(FIELDS, [self.s["no"], now.isoformat(timespec="seconds"), stamp,
                   "Yahoo Finance chart API", price, oid, kind, symbol,
                   round(amount, 4), round(buy, 4), round(sell, 4) if sell else "",
                   round(pnl, 4), FEE, round(self.equity(price), 4),
                   round(min(START, START + self.s["realized"]), 4),
                   round(max(0, self.s["cash"] - START), 4), why]))
        new = not os.path.exists(self.log_file)
        with open(self.log_file, "a", newline="") as f:
            w = csv.DictWriter(f, FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)
        print(" | ".join(f"{k}={v}" for k, v in row.items() if v != ""))

    def step(self, symbol, closes, price, now, ts=None):
        self.ts = ts or now.timestamp()
        # New York işlem günü (seans saatlerinde UTC-5 kaydırma güvenli)
        day = datetime.fromtimestamp(self.ts - 5 * 3600, timezone.utc).date().isoformat()
        if self.s["day"] != day:
            self.s.update(day=day, day_loss=0.0)
        p = self.s["position"]
        if p:
            if p["symbol"] != symbol:
                return
            why = ("zarar-durdur" if price <= p["entry"] * (1 - STOP) else
                   "hedef" if price >= p["entry"] * (1 + TARGET) else
                   "trend bozuldu" if closes[-1] < sma(closes, 50) else None)
            if why:
                sell = price * (1 - SLIP)
                proceeds = p["qty"] * sell - FEE
                pnl = proceeds - p["cost"]
                self.s["cash"] += proceeds
                self.s["position"] = None
                self.s["realized"] += pnl
                self.s["day_loss"] += max(0, -pnl)
                self.save()
                self.report(now, p["id"] + "-S", "SATIS", symbol, proceeds, p["entry"],
                            sell, pnl, price, why)
            return
        oid = f"{day}-{symbol}"
        budget = self.s["cash"] - FLOOR      # yalnızca taban üstü gerçekleşmiş para
        if (oid in self.s["ordered"] or self.s["day_loss"] >= DAILY_LOSS
                or budget - FEE < MIN_ORDER or not buy_signal(closes)):
            return
        buy = price * (1 + SLIP)
        amount = budget - FEE
        unit_risk = STOP + 2 * SLIP
        amount = min(amount, (RISK_PER_TRADE - 2 * FEE) / unit_risk,
                     (DAILY_LOSS - self.s["day_loss"]) / unit_risk)
        if amount < MIN_ORDER or self.s["cash"] - amount * unit_risk - 2 * FEE < FLOOR:
            return
        self.s["cash"] -= amount + FEE
        self.s["position"] = {"id": oid, "symbol": symbol, "entry": buy,
                              "qty": amount / buy, "cost": amount + FEE}
        self.s["ordered"] = (self.s["ordered"] + [oid])[-200:]
        self.save()                          # önce kaydet: yinelenen emir olmaz
        self.report(now, oid, "ALIS", symbol, amount, buy, None, 0, price, "trend sinyali")


def cycle(agent, folder):
    if os.path.exists(os.path.join(folder, "DUR")):
        raise SafeStop("DUR dosyası bulundu")
    # Tüm veriler alınmadan hiçbir işlem yapılmaz
    market = {s: fetch(s) for s in SYMBOLS}
    held = agent.s["position"]
    order = sorted(SYMBOLS, key=lambda s: not (held and held["symbol"] == s))
    now = datetime.now(timezone.utc)
    for s in order:
        closes, price, ts = market[s]
        age = now.timestamp() - ts
        if age > MAX_AGE:
            print(f"{s}: fiyat eski (piyasa kapalı olabilir), işlem yok")
            continue
        agent.step(s, closes, price, now, ts)
    agent.save()
    print(f"{now:%H:%M} UTC tur tamam, nakit={agent.s['cash']:.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    folder = os.path.join(here, "veri")
    os.makedirs(folder, exist_ok=True)
    halt = os.path.join(here, "HATA_DURDU.txt")
    if os.path.exists(halt):
        sys.exit("Ajan hata nedeniyle durmuştu. HATA_DURDU.txt dosyasını inceleyip silin.")
    lock = os.path.join(here, "ajan.lock")
    try:
        os.close(os.open(lock, os.O_CREAT | os.O_EXCL))
    except FileExistsError:
        sys.exit("Ajan zaten çalışıyor (değilse ajan.lock dosyasını silin).")
    try:
        agent = Agent(folder)
        while True:
            if os.path.exists(os.path.join(here, "DUR")):
                print("DUR dosyası bulundu, ajan durdu.")
                break
            cycle(agent, here)
            if a.once:
                break
            time.sleep(INTERVAL)
    except KeyboardInterrupt:
        print("Elle durduruldu.")
    except Exception as e:
        with open(halt, "w") as f:
            f.write(f"{datetime.now(timezone.utc)} {type(e).__name__}: {e}\n")
        print(f"GÜVENLİ DURUŞ: {e}")
        sys.exit(1)
    finally:
        os.remove(lock)


if __name__ == "__main__":
    main()
