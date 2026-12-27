"""KTLEV 5 dakikalık teknik izleme ajanı. Emir göndermez."""
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SYMBOL = "KTLEV"
INTERVAL = "5m"
RANGE = "5d"


def fetch_bars():
    ticker = urllib.parse.quote(f"{SYMBOL}.IS", safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={RANGE}&interval={INTERVAL}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as response:
        payload = json.load(response)
    chart = payload.get("chart", {})
    if chart.get("error"):
        raise RuntimeError(str(chart["error"]))
    results = chart.get("result") or []
    if not results:
        raise RuntimeError("Yahoo Finance 5 dakikalık veri döndürmedi.")
    item = results[0]
    quote = item["indicators"]["quote"][0]
    bars = []
    for i, ts in enumerate(item.get("timestamp", [])):
        close = quote.get("close", [])[i]
        if close is None:
            continue
        bars.append({
            "time": int(ts),
            "close": float(close),
            "high": float(quote.get("high", [])[i] or close),
            "low": float(quote.get("low", [])[i] or close),
            "volume": int(quote.get("volume", [])[i] or 0),
        })
    if len(bars) < 60:
        raise RuntimeError(f"Yeterli 5 dakikalık veri yok: {len(bars)} mum.")
    return bars


def ema(values, period):
    if len(values) < period:
        return []
    alpha = 2 / (period + 1)
    out = [sum(values[:period]) / period]
    for value in values[period:]:
        out.append(value * alpha + out[-1] * (1 - alpha))
    return [None] * (period - 1) + out


def rsi_series(values, period=14):
    if len(values) <= period:
        return []
    changes = [b - a for a, b in zip(values[:-1], values[1:])]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    result = [None] * period
    result.append(100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss))
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result.append(100.0 if avg_loss == 0 else 100 - 100 / (1 + avg_gain / avg_loss))
    return result


def telegram(message):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise RuntimeError("Telegram secret eksik.")
    data = json.dumps({"chat_id": chat_id, "text": message}).encode()
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        result = json.load(response)
    if not result.get("ok"):
        raise RuntimeError("Telegram API mesajı kabul etmedi.")


def main():
    bars = fetch_bars()
    closes = [x["close"] for x in bars]
    rsi = rsi_series(closes)
    e9, e21 = ema(closes, 9), ema(closes, 21)
    fast, slow = ema(closes, 12), ema(closes, 26)
    macd = [None if fast[i] is None or slow[i] is None else fast[i] - slow[i] for i in range(len(closes))]
    macd_values = [x for x in macd if x is not None]
    signal_compact = ema(macd_values, 9)
    signal = [None] * (len(macd) - len(signal_compact)) + signal_compact
    if len(bars) < 3 or rsi[-2] is None or e21[-2] is None or signal[-2] is None:
        raise RuntimeError("Göstergeler için yeterli veri oluşmadı.")

    p, prev = closes[-1], closes[-2]
    events = []
    if rsi[-2] < 30 <= rsi[-1]:
        events.append("RSI 30 seviyesini aşağıdan yukarı kesti: aşırı satım bölgesinden çıkış.")
    if rsi[-2] > 70 >= rsi[-1]:
        events.append("RSI 70 seviyesini yukarıdan aşağı kesti: aşırı ısınma bölgesinden çıkış.")
    if e9[-2] <= e21[-2] and e9[-1] > e21[-1]:
        events.append("EMA9, EMA21'i yukarı kesti: kısa vadeli pozitif kesişim.")
    if e9[-2] >= e21[-2] and e9[-1] < e21[-1]:
        events.append("EMA9, EMA21'i aşağı kesti: kısa vadeli negatif kesişim.")
    if macd[-2] <= signal[-2] and macd[-1] > signal[-1]:
        events.append("MACD sinyal çizgisini yukarı kesti.")
    if macd[-2] >= signal[-2] and macd[-1] < signal[-1]:
        events.append("MACD sinyal çizgisini aşağı kesti.")

    now = datetime.now(timezone.utc).astimezone()
    levels = [p * (1 + pct / 100) for pct in (5, 10, 15)]
    message = [
        f"KTLEV — 5 dakikalık teknik uyarı",
        f"Kontrol: {now:%d.%m.%Y %H:%M %Z}",
        f"Son fiyat: {p:.2f} TL",
        f"RSI(14): {rsi[-1]:.1f}",
        f"EMA9: {e9[-1]:.2f} | EMA21: {e21[-1]:.2f}",
        f"MACD: {macd[-1]:.4f} | Sinyal: {signal[-1]:.4f}",
        "",
        "Sinyal:",
        *[f"- {event}" for event in events],
        "",
        f"Fiyat senaryoları (tahmin değildir): +%5 {levels[0]:.2f} TL | +%10 {levels[1]:.2f} TL | +%15 {levels[2]:.2f} TL",
        "Veri: Yahoo Finance, 5 dakikalık mumlar; gecikme/eksiklik olabilir.",
        "Bu teknik uyarı yatırım tavsiyesi değildir ve otomatik emir göndermez.",
    ]
    if events:
        telegram("\n".join(message))
        print("Telegram'a yeni teknik kesişim uyarısı gönderildi.")
    else:
        print(f"Yeni kesişim yok. Fiyat={p:.2f} TL, RSI={rsi[-1]:.1f}, önceki fiyat={prev:.2f} TL.")


if __name__ == "__main__":
    main()
