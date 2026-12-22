import requests, os, time
import yfinance as yf
import pandas as pd

WH = {
 "volume": os.getenv("WEBHOOK_VOLUME") or os.getenv("DISCORD_WEBHOOK_NEWS"),
 "momentum": os.getenv("WEBHOOK_MOMENTUM") or os.getenv("DISCORD_WEBHOOK_NEWS"),
 "oversold": os.getenv("WEBHOOK_OVERSOLD") or os.getenv("DISCORD_WEBHOOK_NEWS"),
 "swing": os.getenv("WEBHOOK_SWING") or os.getenv("DISCORD_WEBHOOK_NEWS"),
}

def tick(p): return 1 if p<200 else 2 if p<500 else 5 if p<2000 else 10 if p<5000 else 25
def bulat(p): t=tick(p); return int(round(p/t)*t)

def rsi(close, n=14):
    d=close.diff(); gain=d.clip(lower=0).rolling(n).mean(); loss=(-d.clip(upper=0)).rolling(n).mean()
    return float(100-(100/(1+gain.iloc[-1]/loss.iloc[-1]))) if loss.iloc[-1]!=0 else 50

def kirim(channel, icon, judul, s, alasan):
    entry=s['close']; cl=bulat(entry*0.93); tp1=bulat(entry*1.10); tp2=bulat(entry*1.20)
    cicil1=bulat(entry*0.98); cicil2=bulat(entry*0.94)
    desc=f"""━━━━━━━━━━━━━━━━━━━━
{icon} **{judul}**
━━━━━━━━━━━━━━━━━━━━
📍 **Entry Cicil**
**{cicil1}** (30%) + **{cicil2}** (70%) | HAKA Max **{bulat(entry*1.028)}**
🛑 **Cutloss / SL**
**{cl}** (-7.00%)
🎯 **TP1** **{tp1}** (+10.00%)
🎯 **TP2** **{tp2}** (+20.00%)
━━━━━━━━━━━━━━━━━━━━
💰 Close **{entry:.0f}** | Chg **{s['chg']:+.2f}%** | CP **{s['cp']:.0f}**
📊 Vol **{s['vol_x']:.2f}x Avg20** | Value **{s['value']/1e9:.2f} M** | RSI **{s['rsi']:.0f}**
📈 MA5 {s['ma5']:.0f} | MA20 {s['ma20']:.0f} | Support {s['support']:.0f} | Resistance {s['resist']:.0f}
━━━━━━━━━━━━━━━━━━━━
""" + "\n".join(alasan) + """
━━━━━━━━━━━━━━━━━━━━
⚠️ Cicil, jangan kejar kalau gap up >3%. Jebol SL = CL tanpa nego.
"""
    embed={"title":f"{icon} {s['kode']} - {judul}","description":desc,
           "color":{"volume":0x00bfff,"momentum":0xff4500,"oversold":0x00ffff,"swing":0xff0000}[channel],
           "footer":{"text":"Scan 800+ Emiten IHSG | Bukan ajakan beli"}}
    if WH[channel]: requests.post(WH[channel],json={"embeds":[embed]}); time.sleep(1)

def ambil_emiten():
    try:
        r=requests.get("https://www.idx.co.id/primary/StockData/GetSecuritiesStock?start=0&length=9999&code=&sector=&board=&language=id-id",headers={"User-Agent":"Mozilla/5.0"},timeout=20)
        k=[d["Code"] for d in r.json().get("data",[]) if len(d["Code"])==4]
        if len(k)>800: return k
    except: pass
    txt=requests.get("https://raw.githubusercontent.com/wildangunawan/Dataset-Saham-IDX/master/List%20Emiten/all.csv",timeout=20).text
    return [l.split(",")[0].strip().strip('"') for l in txt.splitlines()[1:] if len(l.split(",")[0].strip())==4]

SEMUA=ambil_emiten(); print(f"Scan {len(SEMUA)} emiten...")
data=yf.download([k+".JK" for k in SEMUA],period="6mo",group_by="ticker",threads=True,progress=False)

hasil={"volume":[],"momentum":[],"oversold":[],"swing":[]}
for kode in SEMUA:
    try:
        df=data[kode+".JK"].dropna()
        if len(df)<65: continue
        close,open_,high,low=[float(df[x].iloc[-1]) for x in ['Close','Open','High','Low']]
        prev=float(df['Close'].iloc[-2]); chg=(close-prev)/prev*100
        vol=float(df['Volume'].iloc[-1]); avg20=float(df['Volume'].iloc[-21:-1].mean())
        vol_x=vol/avg20 if avg20 else 0; value=close*vol
        if value<500_000_000 or close<50: continue
        cp=((close-low)/(high-low)*100) if high>low else 50
        ma5=float(df['Close'].iloc[-5:].mean()); ma20=float(df['Close'].iloc[-20:].mean())
        support=float(df['Low'].iloc[-20:].min()); resist=float(df['High'].iloc[-20:].max())
        sideways=(resist-support)/support*100
        s=dict(kode=kode,close=close,chg=chg,cp=cp,vol_x=vol_x,value=value,rsi=rsi(df['Close']),
               ma5=ma5,ma20=ma20,support=support,resist=resist,sideways=sideways)

        # 🐋 VOLUME SPIKE: vol meledak 3-6x, harga belum lari
        if 3 <= vol_x <= 6 and -2 <= chg <= 5 and close>ma5:
            hasil["volume"].append((vol_x,s,[f"✅ Volume meledak **{vol_x:.2f}x Avg20**","✅ Harga masih sideways, belum kemahalan",f"✅ Close di atas MA5 {ma5:.0f}"]))

        # 🔥 MOMENTUM: naik kenceng + CP tinggi
        if chg>=5 and cp>=60 and close>ma5>ma20:
            hasil["momentum"].append((chg+cp/10,s,[f"✅ Naik **{chg:+.2f}%** hari ini",f"✅ CP {cp:.0f} buyer pegang kendali","✅ Close > MA5 > MA20, tren naik"]))

        # 💎 OVERSOLD: RSI rendah + dekat support
        if s['rsi']<=30 and (close-support)/support*100<=5:
            hasil["oversold"].append((30-s['rsi'],s,[f"✅ RSI **{s['rsi']:.0f}** oversold, udah murah",f"✅ Dekat support {support:.0f}","⚠️ Pantau mantul dulu, jangan all-in"]))

        # 🎯 SWING: sideways sempit + akumulasi vol + dekat resistance
        if sideways<=15 and vol_x>=2 and close>ma20 and (resist-close)/close*100<=5:
            hasil["swing"].append((vol_x,s,[f"✅ Sideways {sideways:.1f}% selama 20 hari",f"✅ Akumulasi volume {vol_x:.2f}x",f"✅ Tinggal {(resist-close)/close*100:.1f}% lagi jebol resistance {resist:.0f}","🎯 Horizon swing ±1 bulan"]))
    except Exception:
        continue

for ch,icon,judul in [("volume","🐋","VOLUME SPIKE"),("momentum","🔥","MOMENTUM"),("oversold","💎","OVERSOLD"),("swing","🎯","SWING TRADING")]:
    lst=sorted(hasil[ch],key=lambda x:x[0],reverse=True)[:5]
    print(ch,len(hasil[ch]),[x[1]['kode'] for x in lst])
    for skor,s,alasan in lst: kirim(ch,icon,judul,s,alasan)
    if not lst and WH[ch]:
        requests.post(WH[ch],json={"content":f"📭 {icon} {judul}: scan {len(SEMUA)} emiten, nggak ada yang lolos hari ini"})
