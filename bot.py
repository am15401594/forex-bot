# بوت Order Flow: يفحص آخر شمعة مغلقة ويرسل للتلجرام
import os, json, urllib.request, urllib.parse
from datetime import datetime, timedelta, timezone

SYMBOL = "EUR/USD"     # الزوج
MINUTES = 15           # الفريم بالدقائق (1، 5، 15، 30)
LOOKBACK, TREND, VOL_MULT, COOLDOWN, RR = 20, 200, 1.5, 5, 2
STATE = "state.txt"

TOKEN = os.environ["TG_TOKEN"]
CHAT_ID = os.environ["TG_CHAT_ID"]
API_KEY = os.environ["TD_KEY"]

def get_json(url, params):
    with urllib.request.urlopen(url + "?" + urllib.parse.urlencode(params), timeout=30) as r:
        return json.load(r)

def send(text):
    get_json(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
             {"chat_id": CHAT_ID, "text": text})

def candles():
    data = get_json("https://api.twelvedata.com/time_series", {
        "symbol": SYMBOL, "interval": f"{MINUTES}min", "outputsize": 1500,
        "timezone": "UTC", "order": "ASC", "apikey": API_KEY})
    if "values" not in data:
        raise SystemExit(f"Data error: {data.get('message', data)}")
    now = datetime.now(timezone.utc)
    out = []
    for v in data["values"]:
        t = datetime.strptime(v["datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        close_time = t + timedelta(minutes=MINUTES)
        if close_time <= now:  # الشموع المغلقة فقط
            out.append({"close_time": close_time, "high": float(v["high"]),
                        "low": float(v["low"]), "close": float(v["close"]),
                        "volume": float(v.get("volume") or 0)})
    return out

def signals(c):
    has_vol = any(k["volume"] > 0 for k in c)
    def vol_of(k):
        return k["volume"] if has_vol else (k["high"] - k["low"]) / k["close"] * 100000
    last, ema, found = -COOLDOWN, c[0]["close"], {}
    for i, k in enumerate(c):
        ema += (k["close"] - ema) * 2 / (TREND + 1)
        if i < TREND:
            continue
        prev = c[i - LOOKBACK:i]
        hi = max(p["high"] for p in prev)
        lo = min(p["low"] for p in prev)
        vol = sum(vol_of(p) for p in prev)
        rng = sum(p["high"] - p["low"] for p in prev)
        size = k["high"] - k["low"]
        d = vol_of(k) * ((k["close"] - k["low"]) - (k["high"] - k["close"])) / size if size > 0 else 0
        absorb = vol_of(k) > VOL_MULT * vol / LOOKBACK and size < 0.8 * rng / LOOKBACK
        if i - last < COOLDOWN:
            continue
        if k["close"] > ema and k["low"] < lo and k["high"] <= hi and (d > 0 or absorb):
            found[i] = "BUY"; last = i
        elif k["close"] < ema and k["high"] > hi and k["low"] >= lo and (d < 0 or absorb):
            found[i] = "SELL"; last = i
    return found

def main():
    if os.environ.get("TEST") == "true":
        send("البوت شغال ✅")
    c = candles()
    found = signals(c)
    try:
        sent = open(STATE).read().strip()
    except FileNotFoundError:
        sent = ""
    now = datetime.now(timezone.utc)
    for i, side in found.items():
        k = c[i]
        key = f"{SYMBOL} {MINUTES} {k['close_time'].isoformat()}"
        # فقط الإشارات الجديدة (آخر 45 دقيقة) وما انرسلت قبل
        if now - k["close_time"] > timedelta(minutes=45) or key <= sent:
            continue
        sl = k["low"] if side == "BUY" else k["high"]
        tp = k["close"] + RR * (k["close"] - sl)
        send(f"{'🟢 شراء' if side == 'BUY' else '🔴 بيع'} {SYMBOL} {MINUTES}m\n"
             f"الدخول: {k['close']:.5f}\nالستوب: {sl:.5f}\nالهدف: {tp:.5f}\n"
             f"إغلاق الشمعة: {k['close_time']:%H:%M} UTC")
        sent = key
        with open(STATE, "w") as f:
            f.write(key)
    print("checked", len(c), "candles")

if __name__ == "__main__":
    main()
