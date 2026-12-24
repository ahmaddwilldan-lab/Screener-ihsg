import requests, os, time
import yfinance as yf

WEBHOOK = os.getenv("DISCORD_WEBHOOK_NEWS") or "ISI_WEBHOOK_KAMU"

def tick(price):
    if price < 200: return 1
    if price < 500: return 2
    if price < 2000: return 5
    if price < 5000: return 10
    return 25

def bulat_tick(price):
    t = tick(price)
    return int(round(price / t) * t)

def buat_sinyal(rank, kode, close, open_, high, low, high_kemarin, chg, vol_lot, avg20_lot, vol_kemarin_lot, value_m, freq_est):
    cp = ((close - low) / (high - low) * 100) if high > low else 50
    vol_x_avg = vol_lot / avg20_lot if avg20_lot else 0
    vol_naik_x = vol_lot / vol_kemarin_lot if vol_kemarin_lot else 0
    jebol_pct = (close - high_kemarin) / high_kemarin * 100
    haka = int(close)
    max_kejar = bulat_tick(close * 1.028)
    retest = bulat_tick(high_kemarin + tick(high_kemarin))
    cicil1 = int(high_kemarin)
    cicil2 = bulat_tick(close * 0.922)
    tp1 = bulat_tick(close * 1.106)
    tp2 = bulat_tick(close * 1.218)
    sl_asli = bulat_tick(cicil2 - tick(cicil2))
    sl_pct_asli = (sl_asli - close) / close * 100
    sl = bulat_tick(close * 0.9274) if sl_pct_asli < -7.5 else sl_asli
    sl_pct = (sl - close) / close * 100
    tp1_pct = (tp1 - close) / close * 100
    tp2_pct = (tp2 - close) / close * 100
    vol_min_besok = avg20_lot * 1.5 / 1_000_000

    alasan = []
    if cp >= 85: alasan.append(f"✅ CP {cp:.0f} Close nempel High, buyer menang telak")
    elif cp >= 60: alasan.append(f"✅ CP {cp:.0f} Close di atas tengah, buyer pegang kendali")
    else: alasan.append(f"⚠️ CP {cp:.0f} Close jauh dari High, ada distribusi")
    alasan.append(f"{'✅' if vol_x_avg>=1 else '⚠️'} Vol {vol_x_avg:.2f}x Avg20")
    if freq_est >= 10000: alasan.append(f"✅ Freq Est {freq_est:,}x, rame transaksi")
    if close > high_kemarin: alasan.append(f"✅ Jebol High Kemarin {int(high_kemarin)} ke {int(close)} ({jebol_pct:+.1f}%)")
    if value_m >= 10: alasan.append(f"✅ Value rame {value_m:.2f} M")
    alasan.append(f"✅ Hari ini naik {chg:+.1f}%")
    if sl_pct_asli < -7.5: alasan.append(f"⚠️ SL asli {sl_pct_asli:.1f}% kejauhan, SL dipangkas ke {sl_pct:.2f}%")
    if vol_naik_x < 1.2: alasan.append(f"⚠️ Volume cuma naik {vol_naik_x:.2f}x, ledakannya nanggung")

    desc = f"""**Sinyal**
Chg Hari Ini: **{chg:+.2f}%** | CP {cp:.1f} | Freq Est {freq_est:,}x | Vol {vol_lot/1_000_000:.2f} Jt Lot (Naik {vol_naik_x:.2f}x | {vol_x_avg:.2f}x Avg20) | Value {value_m:.2f} M | Close {close:.0f} | Open {open_:.0f} | High Kemarin {high_kemarin:.0f}
📋 **Kenapa Bagus / Jelek?**
""" + "\n".join(alasan) + f"""

✅ **LAYAK ENTRY BESOK - Cicil, jangan kejar kalau gap up >3%**
🎯 **3 Rumus Entry**
1️⃣ HAKA Open: **{haka}** (Max Kejar: {max_kejar})
2️⃣ Retest: **{retest}** (Balik ke High Kemarin)
3️⃣ Cicil: **{cicil1}** (20%) + **{cicil2}** (80%)
⚠️ Kalau Open besok di atas **{max_kejar}**, JANGAN KEJAR - Tunggu Retest / Cicil
📌 **Konfirmasi Besok**
📌 Saham akan KUAT NAIK jika besok harga bisa TEMBUS / BERTAHAN di atas High Hari Ini **{int(high)}**
Didukung Volume min **1.5x Avg20** = min **{vol_min_besok:.2f} Jt Lot**
Kalau besok tembus tapi volume di bawah 1.5x = lemes, JANGAN HAKA - Tunggu Retest / Cicil
🎯 **Trading Plan**
TP1: **{tp1}** ({tp1_pct:+.1f}%)
TP2: **{tp2}** ({tp2_pct:+.1f}%)
SL / CL: **{sl}** ({sl_pct:.2f}%)
💰 **Money Management**
Porsi: **10% Modal**
Cicil: 20% di {cicil1} + 80% di {cicil2}
Max Loss per saham: 1% dari total modal
Kalau jebol SL, CL tanpa nego
"""
    embed = {"title": f"🟢 RANK {rank} - PALING SIAP GAS | {kode} [V]", "description": desc, "color": 0x00ff00,
             "footer": {"text": "SINYAL VS - [V] CHG>=5% FREQ EST>=500 CP>=60 Value>=500Jt | Bukan ajakan beli"}}
    requests.post(WEBHOOK, json={"embeds": [embed]})
    time.sleep(1)

# ===== AMBIL 800+ EMITEN OTOMATIS =====
def ambil_semua_emiten():
    url = "https://www.idx.co.id/primary/StockData/GetSecuritiesStock?start=0&length=9999&code=&sector=&board=&language=id-id"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    try:
        r = requests.get(url, headers=headers, timeout=20)
        data = r.json().get("data", [])
        kode_list = [d["Code"] for d in data if len(d["Code"]) == 4]
        print(f"Dapet {len(kode_list)} emiten dari IDX")
        if len(kode_list) > 800:
            return kode_list
    except Exception as e:
        print("Gagal ambil dari IDX:", e)
    # cadangan kalau IDX block
    try:
        url2 = "https://raw.githubusercontent.com/wildangunawan/Dataset-Saham-IDX/master/List%20Emiten/all.csv"
        txt = requests.get(url2, timeout=20).text
        kode_list = [line.split(",")[0].strip().strip('"') for line in txt.splitlines()[1:] if len(line.split(",")[0].strip()) == 4]
        print(f"Dapet {len(kode_list)} emiten dari cadangan")
        return kode_list
    except:
        return ["BBCA","BBRI","ADRO","CUAN","BUMI","ANTM","BRMS","MDKA","MPMX","BSSR"]

SEMUA = ambil_semua_emiten()
tickers_jk = [k + ".JK" for k in SEMUA]

print(f"Scan {len(SEMUA)} emiten, download data...")
data_all = yf.download(tickers_jk, period="2mo", group_by="ticker", threads=True, progress=False)

lolos = []
for kode in SEMUA:
    try:
        df = data_all[kode + ".JK"].dropna()
        if len(df) < 22: continue
        hari_ini, kemarin = df.iloc[-1], df.iloc[-2]
        close, open_, high, low = float(hari_ini['Close']), float(hari_ini['Open']), float(hari_ini['High']), float(hari_ini['Low'])
        if close <= 0 or kemarin['Close'] <= 0: continue
        chg = (close - float(kemarin['Close'])) / float(kemarin['Close']) * 100
        if chg < 5: continue  # filter awal

        vol_lot = float(hari_ini['Volume']) / 100
        vol_kemarin_lot = float(kemarin['Volume']) / 100
        avg20_lot = float(df['Volume'].iloc[-21:-1].mean()) / 100
        value = close * float(hari_ini['Volume'])
        cp = ((close - low) / (high - low) * 100) if high > low else 50
        freq_est = int(value / (close * 100 * 10))

        print(f"Cek: {kode} {chg:+.2f}% CP{cp:.0f} Freq{freq_est} Value{value/1e9:.2f}M")

        # FILTER SCREENING DI ATAS
        if cp >= 60 and freq_est >= 500 and value >= 500_000_000:
            lolos.append(dict(kode=kode, close=close, open_=open_, high=high, low=low,
                high_kemarin=float(kemarin['High']), chg=float(chg), vol_lot=vol_lot, avg20_lot=avg20_lot,
                vol_kemarin_lot=vol_kemarin_lot, value_m=value/1e9, freq_est=freq_est,
                skor=cp + chg*2 + (vol_lot/avg20_lot*10 if avg20_lot else 0)))
    except Exception:
        continue

lolos = sorted(lolos, key=lambda x: x['skor'], reverse=True)
print(f"\nTOTAL LOLOS: {len(lolos)} dari {len(SEMUA)} emiten")
print([x['kode'] for x in lolos])

for i, s in enumerate(lolos[:5], 1):
    s.pop('skor')
    buat_sinyal(rank=i, **s)

if not lolos:
    requests.post(WEBHOOK, json={"content": f"📭 Sinyal VS: scan {len(SEMUA)} emiten, nggak ada yang lolos CHG>=5% CP>=60 Freq>=500 Value>=500Jt"})
