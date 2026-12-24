import requests, os, time
import yfinance as yf

WEBHOOK = os.getenv("DISCORD_WEBHOOK_NEWS") or "ISI_WEBHOOK_KAMU"
MODAL = 10_000_000
MAX_ENTRY = 7_000_000  # 70% modal kayak contoh

def tick(p):
    return 1 if p<200 else 2 if p<500 else 5 if p<2000 else 10 if p<5000 else 25
def bulat(p):
    t=tick(p); return int(round(p/t)*t)

def kirim(rank, s):
    lot = int(MAX_ENTRY // (s['close']*100))
    risiko_rp = lot*100*(s['close']-s['cl'])
    rr = (s['tp1']-s['close'])/(s['close']-s['cl']) if s['close']>s['cl'] else 0
    desc = f"""━━━━━━━━━━━━━━━━━━━━
🟡 **PANTAU ONLY / BOTTOM FISHING**
━━━━━━━━━━━━━━━━━━━━
📍 **Entry**
**Rp {s['close']:.0f}** (cicil {s['support']:.0f} - {s['close']:.0f})
🛑 **Cutloss**
**Rp {s['cl']}** ({(s['cl']-s['close'])/s['close']*100:.2f}%)
🎯 **Target 1**
**Rp {s['tp1']}** (+{(s['tp1']-s['close'])/s['close']*100:.2f}%)
🎯 **Target 2**
**Rp {s['tp2']}** (+{(s['tp2']-s['close'])/s['close']*100:.2f}%)
🎯 **Target 3**
**Rp {s['tp3']}** (+{(s['tp3']-s['close'])/s['close']*100:.2f}%)
━━━━━━━━━━━━━━━━━━━━
📉 Jebol dari **{s['high14']:.0f}** ke **{s['close']:.0f}** ({s['drop14']:.2f}%) dalam 2 minggu, harga nempel di **SUPPORT TERKUAT {s['support']:.0f}** + di bawah semua MA, volume **{'SEPI' if s['vol_x']<0.8 else 'NORMAL'}** (Value {s['value']/1e6:.2f}M, Vol {s['vol_x']:.2f}x Avg20)
• Entry cicil: **{s['support']:.0f} - {s['close']:.0f}**
• Test lot dulu **10 lot** di {s['close']:.0f} buat pastikan bottom valid
• Cutloss **{s['cl']}** - risiko {abs((s['cl']-s['close'])/s['close']*100):.2f}%
• TP1 {s['tp1']}: partial 30% - Resistance terdekat
• TP2 {s['tp2']}: partial 30% - Resistance tengah
• TP3 {s['tp3']}: partial habis - High sebelum jebol
• Horizon: **10 - 20 bar / 2 - 4 minggu**
• Batal: close <{s['cl']} -> plan **GUGUR**
• Max Entry: **Rp {MAX_ENTRY:,}** = {lot:,} lot
• Risiko: **Rp {risiko_rp:,.0f}**
━━━━━━━━━━━━━━━━━━━━
⚠️ **SARAN:** Skor **{s['skor']:.1f}**. Jangan all-in, cicil di support aja + test lot dulu. R:R TP1 **1:{rr:.2f}**, tapi kalau jebol {s['support']:.0f}, **SKIP total**.
"""
    embed={"title":f"🟡 {s['kode']} - BOTTOM FISHING - SUPPORT TERKUAT - RANK {rank}",
           "description":desc,"color":0xffcc00,
           "footer":{"text":"BOTTOM FISHING | Drop14<=-25% Nempel Support60D Di Bawah MA Vol Sepi | Bukan ajakan beli"}}
    requests.post(WEBHOOK,json={"embeds":[embed]}); time.sleep(1)

def ambil_emiten():
    try:
        r=requests.get("https://www.idx.co.id/primary/StockData/GetSecuritiesStock?start=0&length=9999&code=&sector=&board=&language=id-id",
                       headers={"User-Agent":"Mozilla/5.0"},timeout=20)
        k=[d["Code"] for d in r.json().get("data",[]) if len(d["Code"])==4]
        if len(k)>800: print(f"Dapet {len(k)} emiten"); return k
    except Exception as e: print(e)
    txt=requests.get("https://raw.githubusercontent.com/wildangunawan/Dataset-Saham-IDX/master/List%20Emiten/all.csv",timeout=20).text
    return [l.split(",")[0].strip().strip('"') for l in txt.splitlines()[1:] if len(l.split(",")[0].strip())==4]

SEMUA=ambil_emiten()
print(f"Scan {len(SEMUA)} emiten bottom fishing...")
data=yf.download([k+".JK" for k in SEMUA],period="6mo",group_by="ticker",threads=True,progress=False)

lolos=[]
for kode in SEMUA:
    try:
        df=data[kode+".JK"].dropna()
        if len(df)<65: continue
        close=float(df['Close'].iloc[-1])
        if close<50 or close>5000: continue
        high14=float(df['High'].iloc[-14:].max())
        drop14=(close-high14)/high14*100
        if drop14>-25: continue  # belum jebol parah

        support=float(df['Low'].iloc[-60:].min())
        jarak_support=(close-support)/support*100
        if jarak_support>3 or jarak_support<0: continue  # harus nempel support

        ma20=float(df['Close'].iloc[-20:].mean()); ma50=float(df['Close'].iloc[-50:].mean())
        if not (close<ma20 and close<ma50): continue

        vol=float(df['Volume'].iloc[-1]); avg20=float(df['Volume'].iloc[-21:-1].mean())
        vol_x=vol/avg20 if avg20 else 0
        value=close*vol
        if value<100_000_000: continue  # terlalu sepi / gorengan mati

        cl=bulat(support*0.95)
        # TP dari resistance: high 30 hari, high 60 hari, high sebelum jebol
        tp1=bulat(float(df['High'].iloc[-30:].max())*0.98)
        tp2=bulat(float(df['High'].iloc[-60:].max())*0.98)
        tp3=bulat(high14)
        if not (tp1>close and tp2>tp1 and tp3>=tp2): 
            tp1, tp2, tp3 = bulat(close*1.10), bulat(close*1.25), bulat(close*1.47)

        skor=50 - jarak_support*2 + (abs(drop14)-25)*0.3 - (5 if vol_x>1.5 else 0)
        print(f"LOLOS {kode} {close:.0f} drop{drop14:.1f}% sup{support:.0f} skor{skor:.1f}")
        lolos.append(dict(kode=kode,close=close,support=support,high14=high14,drop14=drop14,
                          vol_x=vol_x,value=value,cl=cl,tp1=tp1,tp2=tp2,tp3=tp3,skor=skor))
    except Exception:
        continue

lolos=sorted(lolos,key=lambda x:x['skor'],reverse=True)
print(f"TOTAL LOLOS BOTTOM: {len(lolos)}",[x['kode'] for x in lolos])
for i,s in enumerate(lolos[:5],1): kirim(i,s)
if not lolos:
    requests.post(WEBHOOK,json={"content":f"📭 Bottom Fishing: scan {len(SEMUA)} emiten, nggak ada yang jebol -25% + nempel support hari ini"})
