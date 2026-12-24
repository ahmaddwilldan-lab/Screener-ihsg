import os, requests, yfinance as yf
import pandas as pd
from datetime import datetime

# Pakai webhook khusus, kalau belum ada pakai webhook news sebagai cadangan
WEBHOOK = os.getenv("DISCORD_WEBHOOK_VOLUME") or os.getenv("DISCORD_WEBHOOK_NEWS")

def tick_size(harga):
    if harga < 200: return 1
    if harga < 500: return 2
    if harga < 2000: return 5
    if harga < 5000: return 10
    return 25

def ambil_semua_emiten():
    sumber = [
        "https://raw.githubusercontent.com/wildangunawan/Dataset-Saham-IDX/master/List%20Emiten/all.csv",
        "https://raw.githubusercontent.com/ardisaz/tickers-indonesia/main/tickers.csv",
    ]
    for url in sumber:
        try:
            df = pd.read_csv(url)
            for kolom in df.columns:
                kode = df[kolom].astype(str).str.strip().str.upper()
                kode = [k for k in kode if len(k) == 4 and k.isalpha()]
                if len(kode) > 700:
                    print(f"Dapat {len(kode)} emiten")
                    return sorted(list(set(kode)))
        except Exception as e:
            print("Gagal", e)
    return []

emiten = ambil_semua_emiten()
if len(emiten) < 700:
    print(f"Cuma dapat {len(emiten)} emiten, berhenti")
    exit()

tickers = [k + ".JK" for k in emiten]
print(f"Scan volume spike {len(tickers)} emiten...")

hasil = []

for i in range(0, len(tickers), 100):
    batch = tickers[i:i+100]
    print(f"Batch {i//100+1}: {batch[0]} - {batch[-1]}")
    try:
        data = yf.download(batch, period="2mo", interval="1d",
                           group_by="ticker", threads=True, progress=False)
    except:
        continue

    for t in batch:
        try:
            df = data[t].dropna()
            if len(df) < 25: continue

            hari_ini = df.iloc[-1]
            open_, high, low, close = float(hari_ini["Open"]), float(hari_ini["High"]), float(hari_ini["Low"]), float(hari_ini["Close"])
            vol = float(hari_ini["Volume"])
            close_kemarin = float(df["Close"].iloc[-2])

            if close < 50: continue
            if close <= open_: continue  # harus candle hijau / ada pembelian

            # Volume biasanya = rata-rata 20 hari SEBELUM hari ini
            vol_avg = float(df["Volume"].iloc[-21:-1].mean())
            if vol_avg <= 0: continue
            vol_ratio = vol / vol_avg
            if vol_ratio < 3: continue  # <-- SPIKE 3X DI SINI

            # Value minimal 100 juta, biar bukan saham mati
            value = close * vol
            if value < 100_000_000: continue

            # Close jangan ditolak jauh dari high (maks turun 3% dari high)
            if close < high * 0.97: continue

            persen = (close - close_kemarin) / close_kemarin * 100
            if persen < 1: continue  # harga harus ikut naik minimal 1%

            tick = tick_size(low)
            entry_bawah = int(low)
            entry_atas = int(low + (5 * tick))   # Low + 5 tick
            cl = int(low - (1 * tick))           # 1 tick di bawah Low

            # TP pakai risk : reward dari entry atas
            risk = entry_atas - cl
            tp1 = int(entry_atas + risk * 2)
            tp2 = int(entry_atas + risk * 3)

            hasil.append({
                "kode": t.replace(".JK",""), "close": close, "open": open_,
                "high": high, "low": low, "persen": persen,
                "vol": vol, "vol_avg": vol_avg, "ratio": vol_ratio,
                "value": value, "tick": tick,
                "entry_bawah": entry_bawah, "entry_atas": entry_atas,
                "cl": cl, "tp1": tp1, "tp2": tp2
            })
        except:
            continue

# Urutkan dari spike paling gede
hasil = sorted(hasil, key=lambda x: x["ratio"], reverse=True)[:15]
print(f"Lolos {len(hasil)} saham")

if not WEBHOOK:
    print(hasil); exit()

if not hasil:
    requests.post(WEBHOOK, json={"embeds":[{
        "title": "🔥 Volume Spike 3x IHSG",
        "description": f"Sudah scan **{len(tickers)} emiten**.\nBelum ada volume spike 3x + candle hijau hari ini.",
        "color": 0x95a5a6,
        "footer": {"text": datetime.now().strftime("%d %b %Y")}
    }]})
else:
    requests.post(WEBHOOK, json={"embeds":[{
        "title": "🔥 Volume Spike 3x IHSG",
        "description": f"Hasil scan **{len(tickers)} emiten**, lolos **{len(hasil)} saham**\nEntry = Low s/d Low+5 tick | CL = 1 tick di bawah Low",
        "color": 0xe67e22
    }]})

    for h in hasil:
        embed = {
            "title": f"🔥 {h['kode']}  •  Rp{int(h['close']):,}  ({h['persen']:+.2f}%)",
            "description": (
                f"**Volume Spike:** **{h['ratio']:.2f}x** dari biasanya\n"
                f"Volume hari ini: {h['vol']/1e6:.2f} jt lot* | Biasanya: {h['vol_avg']/1e6:.2f} jt\n"
                f"Value: Rp{h['value']/1e9:.2f} M\n\n"
                f"**Open:** {int(h['open']):,} | **High:** {int(h['high']):,} | **Low:** {int(h['low']):,} | **Close:** {int(h['close']):,}\n"
                f"1 Tick = Rp{h['tick']}\n\n"
                f"🎯 **Entry:** **{h['entry_bawah']:,} - {h['entry_atas']:,}**\n"
                f"🛑 **CL:** **{h['cl']:,}** (1 tick di bawah Low)\n"
                f"✅ **TP1:** **{h['tp1']:,}** | **TP2:** **{h['tp2']:,}"
            ),
            "color": 0xe91e63,
            "footer": {"text": "Volume spike 3x • Bukan rekomendasi beli"}
        }
        requests.post(WEBHOOK, json={"embeds":[embed]})
