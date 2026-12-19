#!/usr/bin/env python3
"""
Pre-Pump Hunter v3.2 (Auto Monitor & Paper Trade Edition)
Siap pakai untuk GitHub Actions (otomatis tanpa laptop menyala) maupun terminal lokal.
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

try:
    import requests
except ImportError:
    print("Library 'requests' belum terpasang. Jalankan: pip install requests")
    sys.exit(1)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POS_FILE = os.path.join(BASE_DIR, "positions.json")
LOG_CSV = os.path.join(BASE_DIR, "trade_log.csv")

# Muat .env sederhana jika ada (untuk pemakaian di terminal lokal)
ENV_FILE = os.path.join(BASE_DIR, ".env")
if os.path.exists(ENV_FILE):
    with open(ENV_FILE, "r", encoding="utf-8") as ef:
        for line in ef:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

BASE_URL = os.environ.get("BASE_URL", "https://data-api.binance.vision").rstrip("/")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

CONFIG = {
    "timeframe": "1h",
    "trend_timeframe": "1h",
    "max_symbols": 120,
    "min_quote_volume_24h": 5_000_000,
    "min_rvol": 1.2,
    "max_rvol": 2.8,
    "min_taker_buy_ratio": 0.51,
    "rsi_min": 40.0,
    "rsi_max": 68.0,
    "min_extension_pct": -1.5,
    "max_extension_pct": 2.5,
    "min_score": 60,
    "sl_pct": 4.5,
    "rr": 1.8,
    "horizon_hours": 24,
    "fee_per_side_pct": 0.10,
    "slippage_per_side_pct": 0.15,
    "position_size_usdt": 100.0,
    "max_open_positions": 3,
    "cooldown_minutes": 60,
}

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "EUR", "GBP", "PAXG", "WBTC", "USTC"
}


def log(msg):
    now = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[{now}] {msg}", flush=True)


def fmt_price(p):
    if p is None:
        return "0"
    if p >= 1000:
        return f"{p:,.2f}"
    if p >= 1:
        return f"{p:.4f}"
    if p >= 0.01:
        return f"{p:.5f}"
    return f"{p:.8f}"


def send_telegram(text):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log("Telegram tidak disetel (skip kirim notifikasi).")
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "disable_web_page_preview": True,
    }
    try:
        r = requests.post(url, json=payload, timeout=15)
        if r.status_code != 200:
            log(f"Gagal kirim Telegram ({r.status_code}): {r.text[:150]}")
            return False
        return True
    except Exception as e:
        log(f"Error kirim Telegram: {e}")
        return False


def http_get_json(path, params=None, retries=2):
    url = f"{BASE_URL}{path}"
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 418):
                time.sleep(2 + attempt * 2)
                continue
            return None
        except Exception:
            if attempt < retries:
                time.sleep(1.5)
                continue
            return None
    return None


def fetch_klines(symbol, interval="1h", limit=120):
    raw = http_get_json("/api/v3/klines", {"symbol": symbol, "interval": interval, "limit": limit})
    if not raw or not isinstance(raw, list):
        return None
    parsed = []
    for k in raw:
        if not isinstance(k, list) or len(k) < 11:
            continue
        try:
            parsed.append({
                "open_time": int(k[0]),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
                "close_time": int(k[6]),
                "quote_volume": float(k[7]),
                "trades": int(k[8]),
                "taker_buy_base": float(k[9]),
                "taker_buy_quote": float(k[10]),
            })
        except (TypeError, ValueError):
            continue
    return parsed if len(parsed) >= 30 else None


def fetch_top_usdt_pairs(max_symbols=120, min_quote_vol=5_000_000):
    data = http_get_json("/api/v3/ticker/24hr")
    if not data or not isinstance(data, list):
        return []
    pairs = []
    for d in data:
        sym = d.get("symbol", "")
        if not sym.endswith("USDT"):
            continue
        base = sym[:-4]
        if base in EXCLUDED_BASES or base.endswith(("UP", "DOWN", "BULL", "BEAR")):
            continue
        try:
            qvol = float(d.get("quoteVolume", 0))
            chg = float(d.get("priceChangePercent", 0))
        except (TypeError, ValueError):
            continue
        if qvol < min_quote_vol:
            continue
        pairs.append({"symbol": sym, "quote_volume": qvol, "change_24h": chg})
    pairs.sort(key=lambda x: x["quote_volume"], reverse=True)
    return pairs[:max_symbols]


def ema_series(values, period):
    if not values or len(values) < period:
        return []
    k = 2.0 / (period + 1)
    out = [sum(values[:period]) / period]
    for v in values[period:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi_last(closes, period=14):
    if not closes or len(closes) < period + 2:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def load_state():
    if os.path.exists(POS_FILE):
        try:
            with open(POS_FILE, "r", encoding="utf-8") as f:
                st = json.load(f)
                if isinstance(st, dict):
                    st.setdefault("open", [])
                    st.setdefault("closed", [])
                    st.setdefault("cooldown", {})
                    return st
        except Exception as e:
            log(f"Peringatan gagal baca positions.json: {e}")
    return {"open": [], "closed": [], "cooldown": {}}


def save_state(state):
    with open(POS_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def btc_market_ok(tf="1h"):
    kl = fetch_klines("BTCUSDT", interval=tf, limit=100)
    if not kl or len(kl) < 55:
        return True, 0.0, 0.0, "Data BTC terbatas (lanjut hati-hati)"
    closes = [x["close"] for x in kl[:-1]]
    e50 = ema_series(closes, 50)
    c_last = closes[-1]
    c_1h = closes[-2] if len(closes) >= 2 else c_last
    c_24h = closes[-25] if len(closes) >= 25 else closes[0]
    chg_1h = ((c_last - c_1h) / c_1h * 100.0) if c_1h > 0 else 0.0
    chg_24h = ((c_last - c_24h) / c_24h * 100.0) if c_24h > 0 else 0.0
    ok = (c_last >= e50[-1]) and (chg_1h > -2.5)
    note = "pasar OK" if ok else "BTC di bawah EMA50 / lemah"
    return ok, chg_24h, chg_1h, note


def update_positions(state, cfg, notify=True):
    if not state["open"]:
        return False
    changed = False
    still_open = []
    round_trip_cost_pct = 2.0 * (cfg["fee_per_side_pct"] + cfg["slippage_per_side_pct"])
    now_ms = int(time.time() * 1000)

    for pos in state["open"]:
        sym = pos["symbol"]
        kl = fetch_klines(sym, interval=cfg["timeframe"], limit=60)
        if not kl:
            still_open.append(pos)
            continue

        outcome = None
        exit_price = None
        closed_ms = None

        opened_ms = int(pos.get("opened_ms", now_ms))
        sl = float(pos["sl"])
        tp = float(pos["tp"])
        horizon_ms = opened_ms + int(cfg["horizon_hours"] * 3_600_000)

        for c in kl:
            if c["open_time"] < opened_ms:
                continue
            if c["low"] <= sl:
                outcome = "SL"
                exit_price = sl
                closed_ms = c["close_time"]
                break
            if c["high"] >= tp:
                outcome = "TP"
                exit_price = tp
                closed_ms = c["close_time"]
                break
            if c["close_time"] >= horizon_ms:
                outcome = "TIMEOUT"
                exit_price = c["close"]
                closed_ms = c["close_time"]
                break

        if not outcome:
            still_open.append(pos)
            continue

        changed = True
        entry = float(pos["entry"])
        gross_pct = ((exit_price - entry) / entry) * 100.0
        net_pct = gross_pct - round_trip_cost_pct
        size_usdt = float(pos.get("size_usdt", cfg["position_size_usdt"]))
        pnl_usdt = size_usdt * (net_pct / 100.0)
        dur_jam = max(0.0, (closed_ms - opened_ms) / 3_600_000.0)

        closed_rec = {
            "symbol": sym,
            "outcome": outcome,
            "entry": entry,
            "exit": exit_price,
            "ret_pct": round(net_pct, 2),
            "pnl_usdt": round(pnl_usdt, 2),
            "dur_jam": round(dur_jam, 2),
            "size_usdt": size_usdt,
            "opened_ms": opened_ms,
            "closed_ms": closed_ms,
            "score": pos.get("score", 0),
        }
        state["closed"].append(closed_rec)
        state["cooldown"][sym] = closed_ms

        tot_closed = len(state["closed"])
        tot_win = sum(1 for x in state["closed"] if x["pnl_usdt"] > 0)
        tot_pnl = sum(x["pnl_usdt"] for x in state["closed"])
        wr = (100.0 * tot_win / tot_closed) if tot_closed else 0.0

        lines = [
            f"CLOSE TRADE [{outcome}] {sym}",
            f"Masuk : {fmt_price(entry)} | Keluar: {fmt_price(exit_price)}",
            f"Hasil : {net_pct:+.2f}% ({pnl_usdt:+.2f} USDT setelah biaya)",
            f"Durasi: {dur_jam:.1f} jam | Ukuran: {size_usdt:.1f} USDT",
            f"Rekap : {tot_closed} trade | WR {wr:.0f}% | Total {tot_pnl:+.2f} USDT",
            "(Paper Trade v3.2)",
        ]
        msg = "\n".join(lines)
        log(" | ".join(lines))
        if notify:
            send_telegram(msg)

        try:
            new_file = not os.path.exists(LOG_CSV)
            with open(LOG_CSV, "a", encoding="utf-8") as cf:
                if new_file:
                    cf.write("tanggal_tutup_utc,simbol,alasan,masuk,keluar,hasil_pct,pnl_usdt,durasi_jam,ukuran_usdt,skor\n")
                t_str = datetime.fromtimestamp(closed_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
                cf.write(f"{t_str},{sym},{outcome},{entry:.6g},{exit_price:.6g},{net_pct:.2f},{pnl_usdt:.2f},{dur_jam:.2f},{size_usdt:.2f},{pos.get('score', 0):.0f}\n")
        except Exception as e:
            log(f"Gagal tulis trade_log.csv: {e}")

    state["open"] = still_open
    return changed


def analyze_symbol(sym, cfg):
    kl = fetch_klines(sym, interval=cfg["timeframe"], limit=80)
    if not kl or len(kl) < 55:
        return None, "riwayat candle kurang / gagal fetch"

    closed_kl = kl[:-1]
    closes = [x["close"] for x in closed_kl]
    vols = [x["quote_volume"] for x in closed_kl]
    last = closed_kl[-1]

    e20 = ema_series(closes, 20)
    if not e20:
        return None, "EMA20 gagal dihitung"

    ema20_last = e20[-1]
    ext_pct = ((last["close"] - ema20_last) / ema20_last) * 100.0 if ema20_last > 0 else 0.0
    if ext_pct < cfg["min_extension_pct"] or ext_pct > cfg["max_extension_pct"]:
        return None, f"ext {ext_pct:+.1f}% di luar rentang"

    avg_vol = sum(vols[-21:-1]) / 20.0 if len(vols) >= 21 else sum(vols) / len(vols)
    rvol = (last["quote_volume"] / avg_vol) if avg_vol > 0 else 0.0
    if rvol < cfg["min_rvol"] or rvol > cfg["max_rvol"]:
        return None, f"RVOL {rvol:.2f} di luar rentang"

    tbr = (last["taker_buy_quote"] / last["quote_volume"]) if last["quote_volume"] > 0 else 0.0
    if tbr < cfg["min_taker_buy_ratio"]:
        return None, f"taker buy {tbr:.2f} kurang"

    rsi = rsi_last(closes, 14)
    if rsi < cfg["rsi_min"] or rsi > cfg["rsi_max"]:
        return None, f"RSI {rsi:.1f} di luar rentang"

    score = 0
    score += 25 if rvol >= 1.4 else 15
    score += 25 if tbr >= 0.55 else 15
    score += 25 if 0.0 <= ext_pct <= 1.8 else 15
    score += 25 if 48 <= rsi <= 62 else 15

    if score < cfg["min_score"]:
        return None, f"skor {score} < {cfg['min_score']}"

    entry = last["close"]
    sl = entry * (1.0 - cfg["sl_pct"] / 100.0)
    tp = entry * (1.0 + (cfg["sl_pct"] * cfg["rr"]) / 100.0)
    return {
        "symbol": sym,
        "entry": entry,
        "sl": sl,
        "tp": tp,
        "rvol": rvol,
        "tbr": tbr,
        "rsi": rsi,
        "ext_pct": ext_pct,
        "score": score,
    }, "LOLOS"


def run_once(cfg, notify=True):
    state = load_state()
    changed = update_positions(state, cfg, notify=notify)

    pairs = fetch_top_usdt_pairs(cfg["max_symbols"], cfg["min_quote_volume_24h"])
    if not pairs:
        log("Gagal mengambil daftar pair USDT dari API.")
        if changed:
            save_state(state)
        return

    log(f"Memindai {len(pairs)} pair USDT ({cfg['timeframe']})...")
    btc_ok, btc_24h, btc_1h, btc_note = btc_market_ok(cfg["trend_timeframe"])
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    print(f"\nPRE-PUMP HUNTER v3.2 | {now_str} | BTC 24j {btc_24h:+.1f}%, 1j {btc_1h:+.1f}% -> {btc_note}")

    open_syms = {p["symbol"] for p in state["open"]}
    now_ms = int(time.time() * 1000)
    cooldown_ms = int(cfg["cooldown_minutes"] * 60_000)
    signals = []

    if btc_ok and len(state["open"]) < cfg["max_open_positions"]:
        for p in pairs:
            sym = p["symbol"]
            if sym in open_syms:
                continue
            last_closed = int(state["cooldown"].get(sym, 0))
            if now_ms - last_closed < cooldown_ms:
                continue
            sig, _reason = analyze_symbol(sym, cfg)
            if sig:
                signals.append(sig)
            if len(state["open"]) + len(signals) >= cfg["max_open_positions"]:
                break

    if not signals:
        print("Tidak ada sinyal baru yang lolos saat ini.")
    else:
        for sig in signals:
            pos = {
                "symbol": sig["symbol"],
                "entry": sig["entry"],
                "sl": sig["sl"],
                "tp": sig["tp"],
                "size_usdt": cfg["position_size_usdt"],
                "opened_ms": now_ms,
                "score": sig["score"],
            }
            state["open"].append(pos)
            changed = True
            open_lines = [
                f"OPEN PAPER TRADE [v3.2] {sig['symbol']}",
                f"Masuk: {fmt_price(sig['entry'])} | SL: {fmt_price(sig['sl'])} | TP: {fmt_price(sig['tp'])}",
                f"Skor : {sig['score']} | RVOL: {sig['rvol']:.2f} | RSI: {sig['rsi']:.1f} | TBR: {sig['tbr']:.2f}",
                f"Ukuran: {cfg['position_size_usdt']:.1f} USDT (Simulasi)",
            ]
            msg = "\n".join(open_lines)
            log(" | ".join(open_lines))
            if notify:
                send_telegram(msg)

    if changed:
        save_state(state)


def show_report():
    state = load_state()
    print("=== REKAP PAPER TRADE v3.2 ===")
    print(f"Posisi terbuka : {len(state['open'])}")
    for p in state["open"]:
        print(f"  - {p['symbol']} | entry {fmt_price(p['entry'])} | SL {fmt_price(p['sl'])} | TP {fmt_price(p['tp'])}")
    closed = state["closed"]
    tot_win = sum(1 for x in closed if x.get("pnl_usdt", 0) > 0)
    tot_pnl = sum(x.get("pnl_usdt", 0) for x in closed)
    wr = (100.0 * tot_win / len(closed)) if closed else 0.0
    print(f"Trade tertutup : {len(closed)} | Win rate: {wr:.0f}% | Total PnL: {tot_pnl:+.2f} USDT")


def main():
    parser = argparse.ArgumentParser(description="Pre-Pump Hunter v3.2")
    parser.add_argument("--tf", default=CONFIG["timeframe"], help="Timeframe candle (default: 1h)")
    parser.add_argument("--no-notify", action="store_true", help="Nonaktifkan kirim Telegram")
    parser.add_argument("--loop", action="store_true", help="Jalankan terus menerus tiap 300 detik (untuk lokal)")
    parser.add_argument("--report", action="store_true", help="Tampilkan ringkasan positions.json")
    args = parser.parse_args()

    if args.report:
        show_report()
        return

    cfg = dict(CONFIG)
    cfg["timeframe"] = args.tf
    cfg["trend_timeframe"] = args.tf
    notify = not args.no_notify

    if args.loop:
        log("Mode loop aktif (setiap 300 detik). Tekan Ctrl+C untuk berhenti.")
        while True:
            try:
                run_once(cfg, notify=notify)
            except Exception as e:
                log(f"Error loop: {e}")
            time.sleep(300)
    else:
        run_once(cfg, notify=notify)


if __name__ == "__main__":
    main()
