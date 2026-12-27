import os, re, sqlite3, hashlib, logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus
import requests
import feedparser
from bs4 import BeautifulSoup
from dateutil import parser as dateparser

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
WIB = timezone(timedelta(hours=7))
DB_PATH = os.getenv("DB_PATH", "seen.sqlite3")
WEBHOOK = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
DAYS_BACK = int(os.getenv("DAYS_BACK", "2"))
MAX_ITEMS = int(os.getenv("MAX_ITEMS", "12"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "3"))

SOURCES = [
    ("IDX Channel", "idxchannel.com"),
    ("IDN Financials", "idnfinancials.com"),
    ("Bisnis.com", "bisnis.com"),
    ("Emiten News", "emitennews.com"),
    ("Kabar Bursa", "kabarbursa.com"),
    ("Investor.id", "investor.id"),
    ("BEI / IDX", "idx.id"),
]
# Topic groups and simple relevance weights. This is a screening heuristic, not a price forecast.
KEYWORDS = {
    "Aksi korporasi": {
        "private placement": 5, "penambahan modal tanpa hak memesan efek": 5,
        "backdoor listing": 5, "backdoor": 3, "right issue": 5, "rights issue": 5,
        "hak memesan efek": 5, "hm et": 4, "akuisisi": 4, "pengambilalihan": 4,
        "merger": 4, "penggabungan usaha": 4, "buyback": 4, "buy back": 4,
        "pembelian kembali saham": 4, "divestasi": 3, "spin off": 3,
        "stock split": 2, "reverse stock": 2, "perubahan pengendali": 5,
        "perubahan pemegang saham": 3, "rups": 2, "konversi utang": 4,
    },
    "Ekspansi & operasional": {
        "ekspansi": 3, "pabrik baru": 3, "kapasitas produksi": 3,
        "proyek baru": 3, "kontrak baru": 3, "investasi baru": 3,
        "hilirisasi": 3, "smelter": 2, "target produksi": 2,
        "peningkatan produksi": 3, "subsidi": 3, "insentif": 2,
        "izin usaha": 2, "diversifikasi": 2,
    },
    "Keuangan emiten": {
        "laba bersih meningkat": 4, "pendapatan meningkat": 4,
        "pendapatan tumbuh": 3, "arus kas positif": 3,
        "restrukturisasi utang": 3, "pelunasan utang": 4,
        "utang lunas": 4, "melunasi utang": 4, "beban bunga turun": 3,
        "rugi menyusut": 3, "balik laba": 4, "going concern": 2,
        "dividen": 2, "default": 3, "gagal bayar": 3,
    },
    "Makro Indonesia": {
        "inflasi": 3, "suku bunga": 3, "bi rate": 3,
        "bank indonesia": 2, "rupiah": 3, "apbn": 2,
        "pajak": 2, "ekspor": 2, "impor": 2, "subsidi energi": 3,
        "upah minimum": 1, "daya beli": 2, "pertumbuhan ekonomi": 2,
        "kebijakan pemerintah": 2,
    },
    "Makro global": {
        "the fed": 3, "federal reserve": 3, "interest rate": 3,
        "global inflation": 3, "recession": 3, "resesi": 3,
        "tarif impor": 2, "perang dagang": 3, "harga minyak": 2,
        "harga batu bara": 2, "harga nikel": 2, "harga emas": 2,
        "dolar as": 2, "yield treasury": 3, "geopolitik": 2,
        "ekonomi china": 3, "ekonomi amerika": 2,
    },
    "Valuasi & peluang": {
        "undervalue": 2, "undervalued": 2, "valuasi murah": 2,
        "diskon valuasi": 2, "price to book": 2, "price earning": 2,
    },
}

TICKER_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{4})(?![A-Z0-9])")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; IndonesiaNewsScreener/1.0; +https://github.com/)"}

def init_db():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""CREATE TABLE IF NOT EXISTS seen
            (id TEXT PRIMARY KEY, title TEXT, url TEXT, published TEXT, sent_at TEXT)""")

def google_news_rss(source_name, domain):
    # Google News RSS query scoped to the requested publisher.
    query = f"site:{domain} (saham OR emiten OR ekonomi OR korporasi OR keterbukaan informasi)"
    url = "https://news.google.com/rss/search?q=" + quote_plus(query) + "&hl=id&gl=ID&ceid=ID:id"
    feed = feedparser.parse(url)
    for entry in feed.entries:
        yield {
            "source": source_name, "title": BeautifulSoup(entry.get("title", ""), "html.parser").get_text(" ", strip=True),
            "url": entry.get("link", ""), "summary": BeautifulSoup(entry.get("summary", ""), "html.parser").get_text(" ", strip=True),
            "published": entry.get("published", ""),
        }

def idx_disclosures():
    # Public IDX disclosure listing. HTML layout can change; failures are logged and skipped.
    url = "https://www.idx.id/id/perusahaan-tercatat/keterbukaan-informasi"
    try:
        response = requests.get(url, headers=HEADERS, timeout=25)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        seen = set()
        for a in soup.select("a[href]"):
            title = a.get_text(" ", strip=True)
            href = a.get("href", "")
            if not title or len(title) < 12 or not href:
                continue
            full = requests.compat.urljoin(url, href)
            if "idx.id" not in full or full in seen:
                continue
            seen.add(full)
            # Include links that resemble disclosure entries or attachment links.
            parent_text = a.parent.get_text(" ", strip=True) if a.parent else title
            context = (title + " " + parent_text).strip()
            if any(k in context.lower() for group in KEYWORDS.values() for k in group):
                yield {"source": "BEI / IDX Keterbukaan", "title": title, "url": full,
                       "summary": context[:1200], "published": ""}
    except Exception as exc:
        logging.warning("IDX disclosure page could not be parsed: %s", exc)

def parse_date(value):
    if not value:
        return None
    try:
        dt = dateparser.parse(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(WIB)
    except Exception:
        return None

def classify(item):
    text = (item["title"] + " " + item.get("summary", "")).lower()
    categories, score = [], 0
    hits = []
    for category, terms in KEYWORDS.items():
        cat_hits = [(term, weight) for term, weight in terms.items() if term in text]
        if cat_hits:
            categories.append(category)
            score += max(w for _, w in cat_hits) + min(2, len(cat_hits)-1)
            hits.extend(t for t, _ in cat_hits[:5])
    # Strong preference for primary exchange disclosure.
    if "Keterbukaan" in item["source"]:
        score += 2
    tickers = sorted(set(TICKER_RE.findall(item["title"].upper() + " " + item.get("summary", "").upper())))
    # Avoid common all-caps words being misidentified as tickers.
    stop = {"YANG", "DAN", "INI", "DARI", "PADA", "UNTUK", "THE", "ASIA", "BANK", "RUPS", "BIKA"}
    tickers = [t for t in tickers if t not in stop]
    return categories, score, hits, tickers

def stable_id(item):
    raw = (item.get("url") or item["title"]).strip().lower()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def already_seen(item_id):
    with sqlite3.connect(DB_PATH) as con:
        return con.execute("SELECT 1 FROM seen WHERE id=?", (item_id,)).fetchone() is not None

def mark_seen(item):
    with sqlite3.connect(DB_PATH) as con:
        con.execute("INSERT OR IGNORE INTO seen VALUES (?, ?, ?, ?, ?)",
                    (stable_id(item), item["title"], item["url"], item.get("published",""),
                     datetime.now(WIB).isoformat()))

def discord_send(items):
    if not WEBHOOK:
        raise RuntimeError("DISCORD_WEBHOOK_URL belum diatur di GitHub Secrets.")
    if not items:
        payload = {"content": "📊 **Indonesia News Screener — laporan harian**\nTidak ada berita baru yang melewati ambang filter hari ini."}
        requests.post(WEBHOOK, json=payload, timeout=20).raise_for_status()
        return
    lines = ["📊 **INDONESIA CORPORATE ACTION & ECONOMIC SCREENER**",
             f"🗓️ {datetime.now(WIB).strftime('%d %B %Y %H:%M WIB')}",
             f"Berita terpilih: **{len(items)}** | Skor minimum: {MIN_SCORE}/...",
             "━━━━━━━━━━━━━━━━━━━━"]
    for i, item in enumerate(items, 1):
        cats, score, hits, tickers = classify(item)
        dt = parse_date(item.get("published", ""))
        date_label = dt.strftime("%d-%m-%Y %H:%M WIB") if dt else "Waktu tidak tersedia"
        ticker_label = ", ".join(tickers[:8]) if tickers else "Belum teridentifikasi"
        lines.append(
            f"**{i}. {item['title'][:220]}**\n"
            f"• Sumber: {item['source']} | {date_label}\n"
            f"• Kategori: {', '.join(cats)}\n"
            f"• Kode terdeteksi: {ticker_label}\n"
            f"• Kata kunci: {', '.join(hits[:8])}\n"
            f"• Skor relevansi: **{score}** (bukan prediksi return)\n"
            f"• [Baca sumber]({item['url']})\n"
        )
    lines.append("⚠️ Skor mengukur kecocokan kata kunci, bukan kualitas fundamental atau sinyal beli/jual. Verifikasi isi berita dan keterbukaan resmi.")
    # Discord message limit is 2000 characters.
    chunks, current = [], ""
    for line in lines:
        if len(current) + len(line) + 1 > 1850:
            chunks.append(current); current = ""
        current += line + "\n"
    if current: chunks.append(current)
    for chunk in chunks:
        requests.post(WEBHOOK, json={"content": chunk}, timeout=20).raise_for_status()

def main():
    init_db()
    collected = []
    for source, domain in SOURCES:
        try:
            collected.extend(list(google_news_rss(source, domain)))
        except Exception as exc:
            logging.warning("Feed search failed for %s: %s", source, exc)
    collected.extend(list(idx_disclosures()))

    cutoff = datetime.now(WIB) - timedelta(days=DAYS_BACK)
    unique = {}
    for item in collected:
        if not item.get("title") or not item.get("url"):
            continue
        dt = parse_date(item.get("published", ""))
        if dt and dt < cutoff:
            continue
        cats, score, hits, tickers = classify(item)
        if score < MIN_SCORE:
            continue
        item_id = stable_id(item)
        if already_seen(item_id):
            continue
        unique[item_id] = item

    ranked = sorted(unique.values(),
        key=lambda x: (classify(x)[1], parse_date(x.get("published","")) or datetime.min.replace(tzinfo=WIB)),
        reverse=True)[:MAX_ITEMS]

    discord_send(ranked)
    for item in ranked:
        mark_seen(item)
    logging.info("Selesai. %s berita dikirim.", len(ranked))

if __name__ == "__main__":
    main()
