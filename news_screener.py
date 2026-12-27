
import os
import re
import time
import sqlite3
import logging
import requests
import feedparser

from urllib.parse import urlencode
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# =====================================
# KONFIGURASI
# =====================================

WEBHOOK = os.getenv("DISCORD_WEBHOOK")
DB = "news_database.db"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

SOURCES = {
    "IDX Channel": "idxchannel.com",
    "IDN Financials": "idnfinancials.com",
    "Bisnis Market": "market.bisnis.com",
    "Emiten News": "emitennews.com",
    "Kabar Bursa": "kabarbursa.com",
    "Investor.id": "investor.id"
}

KEYWORDS = {
    "PRIVATE PLACEMENT": [
        "private placement", "pmthmetd",
        "penambahan modal tanpa hak memesan efek"
    ],
    "BACKDOOR LISTING": [
        "backdoor listing", "back door listing",
        "reverse merger", "reverse takeover"
    ],
    "AKSI KORPORASI": [
        "aksi korporasi", "merger",
        "stock split", "dividen",
        "restrukturisasi", "spin off"
    ],
    "RIGHT ISSUE": [
        "rights issue", "right issue",
        "hmetd", "hak memesan efek terlebih dahulu"
    ],
    "EKSPANSI": [
        "ekspansi", "pabrik baru",
        "investasi baru", "perluasan usaha",
        "kapasitas produksi"
    ],
    "AKUISISI": [
        "akuisisi", "pengambilalihan",
        "takeover", "take over"
    ],
    "BUYBACK": [
        "buyback", "share buyback",
        "pembelian kembali saham"
    ],
    "PELUNASAN HUTANG": [
        "pelunasan utang", "pelunasan hutang",
        "pelunasan obligasi", "pembayaran utang",
        "debt repayment"
    ],
    "PRODUKSI DAN SUBSIDI": [
        "kebijakan produksi", "subsidi",
        "kuota produksi", "pemangkasan produksi",
        "peningkatan produksi"
    ],
    "INFLASI": [
        "inflasi", "deflasi",
        "consumer price index", "cpi"
    ],
    "SUKU BUNGA": [
        "suku bunga", "bi rate",
        "the fed", "fed rate",
        "interest rate"
    ],
    "MAKRO EKONOMI LOKAL": [
        "ekonomi indonesia", "pdb indonesia",
        "pertumbuhan ekonomi", "apbn",
        "rupiah", "neraca perdagangan",
        "bank indonesia"
    ],
    "MAKRO EKONOMI GLOBAL": [
        "ekonomi global", "ekonomi dunia",
        "ekonomi china", "ekonomi amerika",
        "resesi global", "perang dagang"
    ],
    "MIKRO EKONOMI LOKAL": [
        "penjualan perusahaan", "laba bersih",
        "pendapatan emiten", "kinerja emiten",
        "konsumsi masyarakat", "daya beli"
    ],
    "MIKRO EKONOMI GLOBAL": [
        "permintaan global", "harga minyak dunia",
        "harga batu bara dunia", "harga emas dunia",
        "harga nikel dunia", "supply chain"
    ]
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 StockNewsScanner/1.0"
}

# =====================================
# DATABASE ANTI DUPLIKASI
# =====================================

def init_db():
    with sqlite3.connect(DB) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS news (
                url TEXT PRIMARY KEY,
                title TEXT,
                sent_at TEXT
            )
        """)

def is_sent(url):
    with sqlite3.connect(DB) as conn:
        result = conn.execute(
            "SELECT 1 FROM news WHERE url=?",
            (url,)
        ).fetchone()
    return result is not None

def save_news(url, title):
    with sqlite3.connect(DB) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO news VALUES (?, ?, ?)",
            (
                url,
                title,
                datetime.now(timezone.utc).isoformat()
            )
        )

# =====================================
# DETEKSI KATEGORI
# =====================================

def detect_category(text):
    text = text.lower()
    result = []

    for category, words in KEYWORDS.items():
        if any(word in text for word in words):
            result.append(category)

    return result

# =====================================
# PENCARIAN BERITA RSS
# =====================================

def get_feed(domain):

    query = f"site:{domain}"

    params = {
        "q": query,
        "hl": "id",
        "gl": "ID",
        "ceid": "ID:id"
    }

    url = (
        "https://news.google.com/rss/search?"
        + urlencode(params)
    )

    response = requests.get(
        url,
        headers=HEADERS,
        timeout=25
    )

    response.raise_for_status()

    return feedparser.parse(response.content)

# =====================================
# AMBIL SEMUA BERITA
# =====================================

def collect_news():

    results = []

    for source, domain in SOURCES.items():

        logging.info("Mencari berita: %s", source)

        try:
            feed = get_feed(domain)

            for item in feed.entries[:50]:

                title = item.get("title", "").strip()
                link = item.get("link", "").strip()

                summary = item.get("summary", "")
                summary = re.sub(
                    r"<[^>]+>", " ", summary
                )

                if not title or not link:
                    continue

                categories = detect_category(
                    title + " " + summary
                )

                if not categories:
                    continue

                results.append({
                    "title": title,
                    "url": link,
                    "source": source,
                    "category": categories,
                    "date": item.get("published", "")
                })

        except Exception as error:
            logging.error(
                "%s gagal: %s",
                source,
                error
            )

        time.sleep(1)

    return results

# =====================================
# KIRIM NOTIFIKASI DISCORD
# =====================================

def send_discord(article):

    if not WEBHOOK:
        logging.error("Webhook belum diatur")
        return False

    category = ", ".join(article["category"])

    message = (
        "🚨 **STOCK NEWS ALERT** 🚨\n\n"
        f"📰 **Judul:** {article['title']}\n\n"
        f"🏷️ **Kategori:** {category}\n"
        f"🏢 **Sumber:** {article['source']}\n"
        f"📅 **Tanggal:** {article['date'] or 'Tidak tersedia'}\n\n"
        f"🔗 **Baca berita:**\n{article['url']}\n\n"
        "⚠️ Informasi berita, bukan rekomendasi beli/jual."
    )

    payload = {
        "content": message[:1900],
        "allowed_mentions": {"parse": []}
    }

    try:
        response = requests.post(
            WEBHOOK,
            json=payload,
            timeout=20
        )

        response.raise_for_status()

        return True

    except Exception as error:
        logging.error("Discord gagal: %s", error)
        return False

# =====================================
# PROGRAM UTAMA
# =====================================

def main():

    if not WEBHOOK:
        raise ValueError(
            "DISCORD_WEBHOOK belum diatur"
        )

    init_db()

    logging.info("START STOCK NEWS SCREENER")

    articles = collect_news()

    logging.info(
        "Total berita cocok: %s",
        len(articles)
    )

    sent = 0

    for article in articles:

        if is_sent(article["url"]):
            continue

        if send_discord(article):

            save_news(
                article["url"],
                article["title"]
            )

            sent += 1

            logging.info(
                "Berhasil: %s",
                article["title"]
            )

            time.sleep(2)

    logging.info(
        "SELESAI. Berita terkirim: %s",
        sent
    )

if __name__ == "__main__":
    main()
