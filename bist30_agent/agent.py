"""BIST 30 günlük teknik tarama ajanı. Emir göndermez; yalnızca analiz/uyarı üretir."""
import json
import os
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def active_symbols(today=None):
    today = today or date.today()
    period = CONFIG["current_period"]
    if date.fromisoformat(period["from"]) <= today <= date.fromisoformat(period["to"]):
        return period["symbols"], period["from"], period["to"]
    raise RuntimeError("Bu tarih için BIST 30 listesi tanımlı değil; config.json güncellenmeli.")


def fetch_daily(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}.IS?range={CONFIG['settings']['history_days']}&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as response:
        payload = json.load(response)
    result = payload.get("chart", {}).get("result")
    if not result:
        raise RuntimeError(f"{symbol}: veri sağlayıcı sonuç döndürmedi")
    item = result[0]
    quote = item["indicators"]["quote"][0]
    bars = []
    for ts, close, volume, high, low in zip(item.get("timestamp", []), quote.get("close", []),
            quote.get("volume", []), quote.get("high", []), quote.get("low", [])):
        if close is not None:
            bars.append({"time": ts, "close": float(close), "volume": int(volume or 0),
                         "high": float(high if high is not None else close),
                         "low": float(low if low is not None else close)})
    if len(bars) < 60:
        raise RuntimeError(f"{symbol}: yeterli geçmiş veri yok ({len(bars)} bar)")
    return bars


def ema(values, period):
    if len(values) < period:
        return []
    alpha = 2 / (period + 1)
    result = [sum(values[:period]) / period]
    for value in values[period:]:
        result.append(value * alpha + result[-1] * (1 - alpha))
    return result


def rsi(values, period=14):
    if len(values) <= period:
        return None
    changes = [b - a for a, b in zip(values[:-1], values[1:])]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - 100 / (1 + rs)


def analyze(symbol, bars):
    closes = [b["close"] for b in bars]
    volumes = [b["volume"] for b in bars]
    last = closes[-1]
    e20, e50 = ema(closes, 20)[-1], ema(closes, 50)[-1]
    fast, slow = ema(closes, 12), ema(closes, 26)
    macd_line = [fast[i - 11] - slow[i - 25] for i in range(25, len(closes))]
    signal_series = ema(macd_line, 9)
    macd = macd_line[-1]
    macd_signal = signal_series[-1] if signal_series else 0
    current_rsi = rsi(closes)
    avg_vol = sum(volumes[-21:-1]) / max(1, len(volumes[-21:-1]))
    vol_ratio = volumes[-1] / avg_vol if avg_vol else 0
    window = bars[-60:]
    highest, lowest = max(x["high"] for x in window), min(x["low"] for x in window)
    span = highest - lowest
    fib = {"23.6": highest - span * 0.236, "38.2": highest - span * 0.382,
           "50.0": highest - span * 0.5, "61.8": highest - span * 0.618}
    checks = [
        (last > e20, "Fiyat EMA20 üzerinde" if last > e20 else "Fiyat EMA20 altında"),
        (e20 > e50, "EMA20, EMA50 üzerinde" if e20 > e50 else "EMA20, EMA50 altında"),
        (macd > macd_signal, "MACD sinyal çizgisinin üzerinde" if macd > macd_signal else "MACD sinyal çizgisinin altında"),
        (current_rsi is not None and 45 <= current_rsi <= 65, "RSI dengeli bölgede" if current_rsi is not None and 45 <= current_rsi <= 65 else "RSI dengeli bölgede değil"),
        (vol_ratio >= 1.3, "Hacim 20 günlük ortalamanın üzerinde" if vol_ratio >= 1.3 else "Hacim teyidi yok")
    ]
    score = sum(1 for passed, _ in checks if passed)
    if current_rsi is not None and current_rsi >= CONFIG["settings"]["rsi_overbought"]:
        status = "AŞIRI ISINMA"
    elif current_rsi is not None and current_rsi <= CONFIG["settings"]["rsi_oversold"]:
        status = "AŞIRI SATIM — teyit bekle"
    elif score >= 4:
        status = "GÜÇLÜ POZİTİF — izleme listesi"
    elif score >= 3:
        status = "POZİTİF — izlemeye değer"
    elif score <= 1:
        status = "ZAYIF — risk yüksek"
    else:
        status = "NÖTR — teyit bekle"
    return {"symbol":symbol,"price":last,"rsi":current_rsi,"ema20":e20,"ema50":e50,
            "macd":macd,"macd_signal":macd_signal,"volume_ratio":vol_ratio,
            "support":lowest,"resistance":highest,"fib":fib,"score":score,
            "status":status,"reasons":[reason for _,reason in checks],"bar_time":bars[-1]["time"]}


def signal_plan(x):
    """Conservative watch-only signal; never submits orders."""
    price = x.get("price")
    rsi_value = x.get("rsi")
    ema20_value = x.get("ema20")
    ema50_value = x.get("ema50")
    macd_value = x.get("macd")
    macd_signal_value = x.get("macd_signal")
    volume_ratio = x.get("volume_ratio", 0)
    if any(v is None for v in (price, rsi_value, ema20_value, ema50_value,
                               macd_value, macd_signal_value)):
        return {"signal": "VERİ YETERSİZ", "stop": None, "target": None, "rr": None}
    if rsi_value >= 70:
        return {"signal": "RİSKLİ — AŞIRI ISINMA", "stop": None, "target": None, "rr": None}
    confirmed = (x.get("score", 0) >= 4 and volume_ratio >= 1.3
                 and 45 <= rsi_value < 70 and price > ema20_value
                 and ema20_value > ema50_value and macd_value > macd_signal_value
                 and macd_value > 0)
    if not confirmed:
        return {"signal": "BEKLE — HACİM/TREND TEYİDİ EKSİK",
                "stop": None, "target": None, "rr": None}
    stop = max(x.get("support") or 0, min(price * 0.97, ema20_value))
    if stop >= price:
        return {"signal": "BEKLE — RİSK SEVİYESİ UYGUN DEĞİL",
                "stop": None, "target": None, "rr": None}
    risk = price - stop
    raw_target = price + 2 * risk
    resistance = x.get("resistance")
    target = min(raw_target, resistance) if resistance and resistance > price else raw_target
    reward = target - price
    rr = reward / risk if risk else None
    if rr is None or rr < 1.5:
        return {"signal": "BEKLE — HEDEF/RİSK ORANI DÜŞÜK",
                "stop": stop, "target": target, "rr": rr}
    return {"signal": "AL ADAYI — SANAL TAKİP", "stop": stop,
            "target": target, "rr": rr}

def fmt(value):
    return "—" if value is None else f"{value:,.2f}"


def build_report(results, period):
    now = datetime.now(timezone.utc).astimezone()
    lines = ["# BIST 30 Günlük Teknik Tarama",f"Rapor zamanı: {now:%d.%m.%Y %H:%M %Z}",
             f"Endeks listesi dönemi: {period[0]} – {period[1]}","",
             "| Hisse | Son kapanış (TL) | RSI | EMA20 | EMA50 | Hacim/Ort. | Puan | Durum |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for x in sorted(results,key=lambda item:(item["score"],item["volume_ratio"]),reverse=True):
        lines.append(f"| {x['symbol']} | {fmt(x.get('price'))} | {fmt(x.get('rsi'))} | {fmt(x.get('ema20'))} | {fmt(x.get('ema50'))} | {x['volume_ratio']:.2f}x | {x['score']}/5 | {x['status']} |")
    lines += ["","## Akıllı sinyal ve risk planı (yalnızca izleme; emir göndermez)"]
    for x in sorted(results,key=lambda item:item["score"],reverse=True)[:10]:
        if x.get("error"):
            continue
        plan = signal_plan(x)
        lines += [f"### {x['symbol']} — {x['status']}",
          f"- Sinyal: **{plan['signal']}**",
          f"- İzleme fiyatı: {fmt(x['price'])} TL; örnek stop: {fmt(plan['stop'])} TL; örnek hedef: {fmt(plan['target'])} TL; hedef/risk: {fmt(plan['rr'])}",
          f"- 60 günlük destek: {fmt(x['support'])} TL; direnç: {fmt(x['resistance'])} TL",
          "- Fibonacci: "+", ".join(f"{k}%: {fmt(v)} TL" for k,v in x["fib"].items()),
          f"- Puan: {x['score']}/5; RSI: {fmt(x['rsi'])}; MACD: {fmt(x['macd'])}",
          "- "+"; ".join(x["reasons"]),""]

    errors=[x for x in results if x.get("error")]
    if errors:
        lines += ["## Veri alınamayan hisseler"]+[f"- {x['symbol']}: {x['error']}" for x in errors]
    lines += ["","> Bu rapor teknik taramadır; otomatik alım-satım emri göndermez. Veriler Yahoo Finance üzerinden alınır ve gecikmeli/eksik olabilir. Göstergeler kesin tahmin veya getiri garantisi değildir; yatırım tavsiyesi değildir."]
    return "\n".join(lines)


def notify_telegram(message):
    token,chat_id=os.getenv("TELEGRAM_BOT_TOKEN"),os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("Telegram secrets tanımlı değil; rapor GitHub Actions özetinde gösterilecek.")
        return
    chunks=[message[i:i+3900] for i in range(0,len(message),3900)]
    for chunk in chunks:
        data=json.dumps({"chat_id":chat_id,"text":chunk}).encode()
        req=urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",data=data,headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=20) as response:
            if not json.load(response).get("ok"):
                raise RuntimeError("Telegram bildirimi gönderilemedi")


def main():
    symbols,start,end=active_symbols()
    results=[]
    for symbol in symbols:
        try:
            results.append(analyze(symbol,fetch_daily(symbol)))
        except Exception as exc:
            results.append({"symbol":symbol,"score":-1,"volume_ratio":0,"status":"VERİ HATASI","error":str(exc)})
    report=build_report(results,(start,end))
    print(report)
    summary=os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as f:
            f.write(report+"\n")
    notify_telegram(report)


if __name__=="__main__":
    main()
