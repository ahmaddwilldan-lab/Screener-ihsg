
import os
import time
import logging
import requests
import yfinance as yf
import pandas as pd

from datetime import datetime
from zoneinfo import ZoneInfo


# ==================================================
# 1. KONFIGURASI UTAMA
# ==================================================

WEBHOOK = os.getenv("DISCORD_WEBHOOK")

TICKERS = [
    x.strip().upper()
    for x in os.getenv(
        "TICKERS",
        "BBCA.JK,BBRI.JK,ANTM.JK,BRMS.JK,DEWA.JK"
    ).split(",")
    if x.strip()
]

TIMEZONE = "Asia/Jakarta"

INTERNAL_LEVELS = [
    0.236, 0.382, 0.500, 0.618, 0.786
]

EXTERNAL_LEVELS = [
    1.130, 1.272, 1.618, 2.240, 2.618
]

ENTRY1 = 0.382
ENTRY2 = 0.500
ENTRY_MAX = 0.786

SL_BUFFER = 0.020
LOOKBACK_DAILY = 120
LOOKBACK_WEEKLY = 52

VOLUME_PERIOD = 20
CONFIRM_LOOKBACK = 10

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)


# ==================================================
# 2. FORMAT HARGA
# ==================================================

def rupiah(value):

    return f"Rp{value:,.0f}"


def percent(value):

    return f"{value:.2f}%"


# ==================================================
# 3. AMBIL DATA SAHAM
# ==================================================

def get_data(ticker):

    data = yf.download(
        ticker,
        period="2y",
        interval="1d",
        auto_adjust=True,
        progress=False,
        threads=False
    )

    if data is None or data.empty:
        raise ValueError("Data saham kosong")

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    required = [
        "Open", "High", "Low", "Close", "Volume"
    ]

    data = data[required].copy()

    data = data.apply(
        pd.to_numeric,
        errors="coerce"
    ).dropna()

    data = data[
        (data["High"] >= data["Low"])
        & (data["Volume"] >= 0)
    ]

    if len(data) < 150:
        raise ValueError("Data historis belum mencukupi")

    return data


# ==================================================
# 4. MEMBUAT CANDLE WEEKLY
# ==================================================

def make_weekly(data):

    weekly = data.resample("W-FRI").agg({
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
        "Volume": "sum"
    }).dropna()

    # Hanya buang candle weekly yang masih berjalan.
    last_daily_date = data.index[-1].date()

    if weekly.index[-1].date() > last_daily_date:
        weekly = weekly.iloc[:-1]

    return weekly


# ==================================================
# 5. DETEKSI SWING FIBONACCI
# ==================================================

def find_swing(data, lookback):

    sample = data.tail(lookback).copy()

    if len(sample) < 20:
        return None

    lows = sample["Low"].values
    highs = sample["High"].values

    # Pivot Low menggunakan 3 candle kiri dan kanan.
    pivot_lows = []

    for i in range(3, len(sample) - 3):

        left = lows[i-3:i]
        right = lows[i+1:i+4]

        if (
            lows[i] <= min(left)
            and lows[i] <= min(right)
        ):
            pivot_lows.append(i)

    if not pivot_lows:
        return None

    # Cari pivot low terbaru yang memiliki swing high
    # setelahnya.
    for low_pos in reversed(pivot_lows):

        high_pos = low_pos + highs[low_pos:].argmax()

        if high_pos <= low_pos:
            continue

        low = float(lows[low_pos])
        high = float(highs[high_pos])

        if high <= low:
            continue

        return {
            "low": low,
            "high": high,
            "range": high - low,
            "low_pos": low_pos,
            "high_pos": high_pos,
            "data": sample
        }

    return None


# ==================================================
# 6. INTERNAL RETRACEMENT
# ==================================================

def internal_retracement(swing):

    high = swing["high"]
    low = swing["low"]
    distance = swing["range"]

    levels = {}

    for ratio in INTERNAL_LEVELS:

        levels[ratio] = (
            high - distance * ratio
        )

    return {
        "low": low,
        "high": high,
        "range": distance,
        "levels": levels
    }


# ==================================================
# 7. ANALISIS WEEKLY
# ==================================================

def analyze_weekly(data):

    weekly = make_weekly(data)

    if len(weekly) < 30:
        return None

    swing = find_swing(
        weekly,
        LOOKBACK_WEEKLY
    )

    if swing is None:
        return None

    fib = internal_retracement(swing)

    close = weekly["Close"]

    ema20 = close.ewm(
        span=20,
        adjust=False
    ).mean().iloc[-1]

    ema50 = close.ewm(
        span=50,
        adjust=False
    ).mean().iloc[-1]

    current = float(close.iloc[-1])

    # Filter tren utama.
    bullish = (
        ema20 > ema50
        and current > ema50
        and current > fib["levels"][0.786]
    )

    return {
        **fib,
        "trend": "BULLISH" if bullish else "BEARISH",
        "ema20": float(ema20),
        "ema50": float(ema50),
        "close": current
    }


# ==================================================
# 8. ANALISIS DAILY INTERNAL
# ==================================================

def analyze_daily(data):

    swing = find_swing(
        data,
        LOOKBACK_DAILY
    )

    if swing is None:
        return None

    fib = internal_retracement(swing)

    current = float(data["Close"].iloc[-1])

    correction = (
        fib["high"] - current
    ) / fib["range"]

    in_zone = (
        0.236 <= correction <= 0.786
    )

    return {
        **fib,
        "correction": correction,
        "in_zone": in_zone,
        "swing": swing
    }


# ==================================================
# 9. KONFIRMASI HARGA DAN VOLUME
# ==================================================

def analyze_confirmation(data, daily):

    if len(data) < VOLUME_PERIOD + 2:
        return None

    last = data.iloc[-1]
    previous = data.iloc[-2]

    average_volume = (
        data["Volume"]
        .iloc[-VOLUME_PERIOD-1:-1]
        .mean()
    )

    volume_ratio = (
        float(last["Volume"]) / average_volume
        if average_volume > 0 else 0
    )

    bullish_candle = (
        last["Close"] > last["Open"]
    )

    breakout = (
        last["Close"] > previous["High"]
    )

    volume_valid = (
        volume_ratio >= 1.20
    )

    # Periksa apakah harga pernah menyentuh area
    # Fibonacci dalam beberapa candle terakhir.
    recent = data.tail(CONFIRM_LOOKBACK)

    touched_zone = (
        recent["Low"].min()
        <= daily["levels"][0.382]
        and recent["High"].max()
        >= daily["levels"][0.786]
    )

    confirmed = (
        bullish_candle
        and breakout
        and volume_valid
        and touched_zone
    )

    return {
        "confirmed": bool(confirmed),
        "bullish_candle": bool(bullish_candle),
        "breakout": bool(breakout),
        "volume_valid": bool(volume_valid),
        "volume_ratio": volume_ratio,
        "touched_zone": bool(touched_zone)
    }


# ==================================================
# 10. EXTERNAL RETRACEMENT
# ==================================================

def external_retracement(data, daily):

    swing = daily["swing"]

    sample = swing["data"]

    high_pos = swing["high_pos"]

    # Cari titik koreksi terendah setelah swing high.
    correction_data = sample.iloc[high_pos:]

    if correction_data.empty:
        return None

    correction_low = float(
        correction_data["Low"].min()
    )

    distance = daily["range"]

    targets = {}

    for ratio in EXTERNAL_LEVELS:

        targets[ratio] = (
            correction_low + distance * ratio
        )

    return {
        "correction_low": correction_low,
        "targets": targets
    }


# ==================================================
# 11. FIBONACCI AUTO PLAN
# ==================================================

def fibonacci_auto_plan(daily, external):

    high = daily["high"]
    low = daily["low"]
    distance = daily["range"]

    entry1 = high - distance * ENTRY1
    entry2 = high - distance * ENTRY2
    entry_max = high - distance * ENTRY_MAX

    stop_loss = low - (
        distance * SL_BUFFER
    )

    targets = external["targets"]

    return {
        "entry1": entry1,
        "entry2": entry2,
        "entry_max": entry_max,
        "stop_loss": stop_loss,
        "tp1": targets[1.130],
        "tp2": targets[1.618],
        "tp3": targets[2.240]
    }


# ==================================================
# 12. KEPUTUSAN TERPADU
# ==================================================

def make_decision(
    weekly,
    daily,
    confirmation,
    current,
    plan
):

    if weekly["trend"] != "BULLISH":
        return "TIDAK LOLOS - WEEKLY BEARISH"

    if current < plan["stop_loss"]:
        return "INVALID - STOP LOSS TERLEWATI"

    if current < plan["entry_max"]:
        return "INVALID - KOREKSI TERLALU DALAM"

    if not daily["in_zone"]:

        if current > plan["entry1"]:
            return "WATCHLIST - MENUNGGU PULLBACK"

        return "WATCHLIST - DI LUAR AREA ENTRY"

    if not confirmation["confirmed"]:
        return "WATCHLIST - MENUNGGU KONFIRMASI"

    if current > plan["entry1"]:
        return "TERKONFIRMASI - TUNGGU RETEST ENTRY"

    return "ENTRY TERKONFIRMASI"


# ==================================================
# 13. ANALISIS TERPADU
# ==================================================

def analyze_stock(ticker):

    data = get_data(ticker)

    current = float(data["Close"].iloc[-1])

    # A. WEEKLY INTERNAL
    weekly = analyze_weekly(data)

    if weekly is None:
        raise ValueError("Weekly swing tidak ditemukan")

    # B. DAILY INTERNAL
    daily = analyze_daily(data)

    if daily is None:
        raise ValueError("Daily swing tidak ditemukan")

    # C. DAILY CONFIRMATION
    confirmation = analyze_confirmation(
        data,
        daily
    )

    # D. DAILY EXTERNAL
    external = external_retracement(
        data,
        daily
    )

    if external is None:
        raise ValueError("External tidak dapat dihitung")

    # E. AUTO PLAN
    plan = fibonacci_auto_plan(
        daily,
        external
    )

    # F. KEPUTUSAN
    decision = make_decision(
        weekly,
        daily,
        confirmation,
        current,
        plan
    )

    return {
        "ticker": ticker,
        "current": current,
        "weekly": weekly,
        "daily": daily,
        "confirmation": confirmation,
        "external": external,
        "plan": plan,
        "decision": decision
    }


# ==================================================
# 14. FORMAT DISCORD
# ==================================================

def format_message(result):

    ticker = result["ticker"]
    current = result["current"]

    weekly = result["weekly"]
    daily = result["daily"]

    confirm = result["confirmation"]
    external = result["external"]
    plan = result["plan"]

    message = f"""
📊 **FIBONACCI INTEGRATED SCREENER**
━━━━━━━━━━━━━━━━━━━━

🏷️ **SAHAM: {ticker}**
💰 Harga terakhir: {rupiah(current)}

━━━━━━━━━━━━━━━━━━━━
1️⃣ **WEEKLY INTERNAL**
━━━━━━━━━━━━━━━━━━━━

Tren: {weekly['trend']}
EMA20: {rupiah(weekly['ema20'])}
EMA50: {rupiah(weekly['ema50'])}

Swing Low: {rupiah(weekly['low'])}
Swing High: {rupiah(weekly['high'])}
"""

    for level, price in weekly["levels"].items():
        message += f"\nFib {level}: {rupiah(price)}"

    message += f"""

━━━━━━━━━━━━━━━━━━━━
2️⃣ **DAILY INTERNAL**
━━━━━━━━━━━━━━━━━━━━

Swing Low: {rupiah(daily['low'])}
Swing High: {rupiah(daily['high'])}

Koreksi: {percent(daily['correction'] * 100)}
Area Fibonacci: {'VALID' if daily['in_zone'] else 'BELUM VALID'}
"""

    for level, price in daily["levels"].items():
        message += f"\nFib {level}: {rupiah(price)}"

    message += f"""

━━━━━━━━━━━━━━━━━━━━
3️⃣ **DAILY CONFIRMATION**
━━━━━━━━━━━━━━━━━━━━

Bullish Candle: {'✅' if confirm['bullish_candle'] else '❌'}
Breakout: {'✅' if confirm['breakout'] else '❌'}
Volume Valid: {'✅' if confirm['volume_valid'] else '❌'}
Volume Ratio: {confirm['volume_ratio']:.2f}x
Pernah menyentuh zona: {'✅' if confirm['touched_zone'] else '❌'}

Konfirmasi: {'VALID' if confirm['confirmed'] else 'BELUM VALID'}

━━━━━━━━━━━━━━━━━━━━
4️⃣ **DAILY EXTERNAL**
━━━━━━━━━━━━━━━━━━━━

Correction Low: {rupiah(external['correction_low'])}
"""

    for level, price in external["targets"].items():
        message += f"\nFib {level}: {rupiah(price)}"

    message += f"""

━━━━━━━━━━━━━━━━━━━━
5️⃣ **FIBONACCI AUTO PLAN**
━━━━━━━━━━━━━━━━━━━━

Entry 1: {rupiah(plan['entry1'])}
Entry 2: {rupiah(plan['entry2'])}
Entry Max: {rupiah(plan['entry_max'])}

Stop Loss: {rupiah(plan['stop_loss'])}

🎯 **TAKE PROFIT**
TP 1: {rupiah(plan['tp1'])}
TP 2: {rupiah(plan['tp2'])}
TP 3: {rupiah(plan['tp3'])}

━━━━━━━━━━━━━━━━━━━━
🚦 **KEPUTUSAN AKHIR**
{result['decision']}

🕒 Analisis: {datetime.now(ZoneInfo(TIMEZONE)).strftime('%d-%m-%Y %H:%M WIB')}

⚠️ Hasil screening otomatis.
Bukan rekomendasi transaksi.
"""

    return message


# ==================================================
# 15. DISCORD WEBHOOK
# ==================================================

def send_discord(message):

    if not WEBHOOK:
        raise ValueError("DISCORD_WEBHOOK belum diatur")

    chunks = [
        message[i:i + 1900]
        for i in range(0, len(message), 1900)
    ]

    for chunk in chunks:

        for attempt in range(3):

            response = requests.post(
                WEBHOOK,
                json={"content": chunk},
                timeout=30
            )

            if response.status_code == 429:
                try:
                    wait = float(
                        response.json().get(
                            "retry_after", 2
                        )
                    )
                except Exception:
                    wait = 2

                time.sleep(wait + 1)
                continue

            response.raise_for_status()
            break

        else:
            raise RuntimeError(
                "Discord rate limit tidak berhasil diatasi"
            )


# ==================================================
# 16. PROGRAM UTAMA
# ==================================================

def main():

    now = datetime.now(
        ZoneInfo(TIMEZONE)
    )

    logging.info(
        "Screener dimulai: %s",
        now.strftime("%d-%m-%Y %H:%M WIB")
    )

    if not WEBHOOK:
        raise ValueError(
            "Secret DISCORD_WEBHOOK belum tersedia"
        )

    total = len(TICKERS)
    success = 0
    failed = 0

    for ticker in TICKERS:

        try:

            logging.info("Analisis %s", ticker)

            result = analyze_stock(ticker)

            message = format_message(result)

            send_discord(message)

            success += 1

            logging.info(
                "%s berhasil dikirim: %s",
                ticker,
                result["decision"]
            )

            time.sleep(1)

        except Exception as error:

            failed += 1

            logging.exception(
                "Gagal menganalisis %s: %s",
                ticker,
                error
            )

    summary = f"""
📡 **SCREENER SELESAI**

Total saham: {total}
Berhasil: {success}
Gagal: {failed}

Waktu: {now.strftime('%d-%m-%Y %H:%M WIB')}
"""

    send_discord(summary)

    logging.info("Screener selesai")


if __name__ == "__main__":
    main()
