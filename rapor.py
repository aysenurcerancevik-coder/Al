"""Piyasa raporu ajanı: yalnızca okur ve açıklar, işlem yapmaz."""
import os
import agent as A


def report(symbol, closes, price):
    c = closes + [price]
    s20, s50, r = A.sma(c, 20), A.sma(c, 50), A.rsi(c)
    checks = [(price > s50, f"Fiyat {price:.2f} > 50 günlük {s50:.2f}"),
              (s20 > s50, f"20 günlük {s20:.2f} > 50 günlük {s50:.2f}"),
              (40 <= r <= 70, f"RSI {r:.0f}, 40-70 arasında")]
    lines = [f"## {symbol}"] + [f"- {'✅' if ok else '❌'} {text}" for ok, text in checks]
    lines.append("**Alım şartları tamam**" if all(ok for ok, _ in checks) else "**Bekle: şartlar tamam değil**")
    return "\n".join(lines)


def main():
    parts = []
    for symbol in A.SYMBOLS + ["KTLEV.IS"]:
        closes, price, ts = A.fetch(symbol)
        day = A.datetime.fromtimestamp(ts, A.timezone.utc).date()
        parts.append(report(symbol, closes, price) + f"\n\nVeri tarihi: {day}")
    text = "\n\n".join(parts) + "\n\nBu bir yatırım tavsiyesi değildir."
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)


if __name__ == "__main__":
    main()
