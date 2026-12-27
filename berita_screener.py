
import os
import re
import json
import hashlib
import logging
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET

from html import unescape
from html.parser import HTMLParser
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

# ==========================================
# INDONESIA NEWS SCREENER
# Corporate Action & Economic Intelligence
# ==========================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s"
)

WIB = timezone(timedelta(hours=7))

DISCORD_WEBHOOK = os.getenv("DISCORD_WEBHOOK_URL", "")
DAYS_BACK = int(os.getenv("DAYS_BACK", "3"))
MAX_NEWS = int(os.getenv("MAX_NEWS", "15"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "3"))

SEEN_FILE = "berita_seen.json"

# ==========================================
# SUMBER BERITA
# ==========================================

SOURCES = {
    "IDX Channel": "idxchannel.com",
    "IDN Financials": "idnfinancials.com",
    "Bisnis.com": "market.bisnis.com",
    "Emiten News": "emitennews.com",
    "Kabar Bursa": "kabarbursa.com",
    "Investor.id": "investor.id",
    "Keterbukaan Informasi BEI": "idx.id",
}

# ==========================================
# KATEGORI DAN KATA KUNCI
# ==========================================

KEYWORDS = {
    "PRIVATE PLACEMENT": [
        "private placement",
        "penambahan modal tanpa hak memesan efek",
        "pmthmetd",
        "pmthmtd",
        "penambahan modal",
    ],

    "BACKDOOR LISTING": [
        "backdoor listing",
        "back door listing",
        "reverse takeover",
        "reverse merger",
        "akuisisi perusahaan terbuka",
    ],

    "RIGHT ISSUE": [
        "rights issue",
        "right issue",
        "hak memesan efek terlebih dahulu",
        "hmetd",
        "penambahan modal dengan hak memesan efek",
    ],

    "AKUISISI DAN MERGER": [
        "akuisisi",
        "diakuisisi",
        "pengambilalihan",
        "merger",
        "penggabungan usaha",
        "perubahan pengendali",
        "pemegang saham pengendali",
    ],

    "BUYBACK DAN AKSI KORPORASI": [
        "buyback",
        "buy back",
        "pembelian kembali saham",
        "stock split",
        "reverse stock split",
        "divestasi",
        "spin off",
        "rups",
        "dividen",
    ],

    "EKSPANSI DAN INVESTASI": [
        "ekspansi",
        "pabrik baru",
        "pembangunan pabrik",
        "proyek baru",
        "kontrak baru",
        "investasi baru",
        "kapasitas produksi",
        "peningkatan kapasitas",
        "hilirisasi",
        "smelter",
        "anak usaha baru",
    ],

    "PELUNASAN DAN RESTRUKTURISASI UTANG": [
        "pelunasan utang",
        "pelunasan hutang",
        "utang lunas",
        "hutang lunas",
        "melunasi utang",
        "melunasi hutang",
        "restrukturisasi utang",
        "restrukturisasi hutang",
        "penurunan utang",
        "penurunan hutang",
        "beban bunga turun",
        "refinancing",
    ],

    "KINERJA KEUANGAN": [
        "pendapatan meningkat",
        "pendapatan tumbuh",
        "laba bersih meningkat",
        "laba meningkat",
        "laba melonjak",
        "balik laba",
        "rugi menyusut",
        "arus kas positif",
        "margin meningkat",
        "kinerja keuangan membaik",
        "pertumbuhan pendapatan",
    ],

    "KEBIJAKAN PRODUKSI DAN SUBSIDI": [
        "kebijakan produksi",
        "subsidi",
        "insentif",
        "kuota produksi",
        "larangan ekspor",
        "izin ekspor",
        "hilirisasi",
        "kebijakan energi",
        "kebijakan pertambangan",
        "pembatasan produksi",
    ],

    "INFLASI DAN SUKU BUNGA": [
        "inflasi",
        "kenaikan suku bunga",
        "penurunan suku bunga",
        "bi rate",
        "suku bunga acuan",
        "bank indonesia",
        "the fed",
        "federal reserve",
        "interest rate",
        "monetary policy",
    ],

    "MAKRO EKONOMI LOKAL": [
        "ekonomi indonesia",
        "pertumbuhan ekonomi",
        "rupiah",
        "nilai tukar",
        "apbn",
        "pajak",
        "daya beli",
        "konsumsi rumah tangga",
        "ekspor indonesia",
        "impor indonesia",
        "defisit anggaran",
        "kebijakan pemerintah",
    ],

    "MAKRO EKONOMI GLOBAL": [
        "ekonomi global",
        "ekonomi china",
        "ekonomi amerika",
        "ekonomi eropa",
        "resesi global",
        "perang dagang",
        "tarif impor",
        "geopolitik",
        "yield treasury",
        "dolar amerika",
        "global recession",
        "global economy",
    ],

    "MIKRO EKONOMI DAN SEKTOR": [
        "harga batu bara",
        "harga nikel",
        "harga emas",
        "harga minyak",
        "harga cpo",
        "permintaan industri",
        "pasokan bahan baku",
        "biaya produksi",
        "persaingan industri",
        "pertumbuhan sektor",
        "permintaan ekspor",
    ],

    "INDIKASI VALUASI": [
        "undervalue",
        "undervalued",
        "undervaluation",
        "valuasi murah",
        "diskon valuasi",
        "price to book",
        "price earning ratio",
    ],
}

# Bobot kategori untuk penyaringan relevansi.
CATEGORY_WEIGHTS = {
    "PRIVATE PLACEMENT": 5,
    "BACKDOOR LISTING": 5,
    "RIGHT ISSUE": 5,
    "AKUISISI DAN MERGER": 5,
    "BUYBACK DAN AKSI KORPORASI": 4,
    "EKSPANSI DAN INVESTASI": 4,
    "PELUNASAN DAN RESTRUKTURISASI UTANG": 4,
    "KINERJA KEUANGAN": 4,
    "KEBIJAKAN PRODUKSI DAN SUBSIDI": 3,
    "INFLASI DAN SUKU BUNGA": 3,
    "MAKRO EKONOMI LOKAL": 3,
    "MAKRO EKONOMI GLOBAL": 3,
    "MIKRO EKONOMI DAN SEKTOR": 3,
    "INDIKASI VALUASI": 2,
}

# ==========================================
# GOOGLE NEWS RSS
# ==========================================

class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def get_text(self):
        return " ".join(self.parts)


def clean_html(value):
    parser = TextExtractor()
    parser.feed(value or "")
    return unescape(parser.get_text()).strip()


def make_search_query(domain):
    terms = [
        "private placement",
        "backdoor listing",
        "rights issue",
        "akuisisi",
        "merger",
        "buyback",
        "ekspansi",
        "pelunasan utang",
        "pendapatan meningkat",
        "laba meningkat",
        "restrukturisasi utang",
        "subsidi",
        "produksi",
        "inflasi",
        "suku bunga",
        "ekonomi",
        "undervalue",
        "keterbukaan informasi",
    ]

    keyword_query = " OR ".join(
        '"' + term + '"' for term in terms
    )

    return f"site:{domain} ({keyword_query})"


def fetch_news(source_name, domain):
    query = make_search_query(domain)

    params = urllib.parse.urlencode({
        "q": query,
        "hl": "id",
        "gl": "ID",
        "ceid": "ID:id",
    })

    url = "https://news.google.com/rss/search?" + params

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 IndonesiaNewsScreener/1.0"
        }
    )

    try:
        with urllib.request.urlopen(
            request, timeout=30
        ) as response:
            xml_data = response.read()

        root = ET.fromstring(xml_data)

        articles = []

        for item in root.findall(".//item"):
            title = item.findtext("title", "").strip()
            link = item.findtext("link", "").strip()
            description = clean_html(
                item.findtext("description", "")
            )
            published = item.findtext("pubDate", "").strip()

            if not title or not link:
                continue

            articles.append({
                "source": source_name,
                "title": title,
                "url": link,
                "summary": description[:1000],
                "published": published,
            })

        logging.info(
            "%s: ditemukan %s artikel",
            source_name,
            len(articles)
        )

        return articles

    except Exception as error:
        logging.warning(
            "Gagal mengambil %s: %s",
            source_name,
            error
        )
        return []


# ==========================================
# KETERBUKAAN INFORMASI BEI
# ==========================================

def fetch_idx_disclosures():
    # Pencarian berita yang terindeks dari domain resmi BEI.
    # Ini bukan API resmi BEI.
    return fetch_news(
        "Keterbukaan Informasi BEI",
        "idx.id"
    )


# ==========================================
# ANALISIS DAN SCORING
# ==========================================

def analyze_article(article):
    text = (
        article["title"] + " " +
        article.get("summary", "")
    ).lower()

    categories = []
    matched_keywords = []
    score = 0

    for category, keywords in KEYWORDS.items():
        matches = [
            word for word in keywords
            if word in text
        ]

        if matches:
            categories.append(category)
            matched_keywords.extend(matches)

            score += CATEGORY_WEIGHTS[category]

            # Bonus kecil untuk beberapa kecocokan tambahan.
            score += min(2, len(matches) - 1)

    if article["source"] == "Keterbukaan Informasi BEI":
        score += 2

    return {
        "categories": categories,
        "keywords": matched_keywords[:12],
        "score": score,
    }


def parse_date(value):
    if not value:
        return None

    try:
        dt = parsedate_to_datetime(value)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)

        return dt.astimezone(WIB)

    except Exception:
        return None


def article_id(article):
    value = (
        article.get("url") or
        article.get("title", "")
    ).strip().lower()

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


# ==========================================
# RIWAYAT BERITA AGAR TIDAK BERULANG
# ==========================================

def load_seen():
    if not os.path.exists(SEEN_FILE):
        return {}

    try:
        with open(
            SEEN_FILE, "r", encoding="utf-8"
        ) as file:
            return json.load(file)

    except Exception:
        return {}


def save_seen(seen):
    cutoff = datetime.now(WIB) - timedelta(days=30)

    cleaned = {}

    for key, value in seen.items():
        try:
            dt = datetime.fromisoformat(value)

            if dt >= cutoff:
                cleaned[key] = value

        except Exception:
            continue

    with open(
        SEEN_FILE, "w", encoding="utf-8"
    ) as file:
        json.dump(
            cleaned,
            file,
            ensure_ascii=False,
            indent=2
        )


# ==========================================
# DETEKSI KODE SAHAM SEMENTARA
# ==========================================

STOP_WORDS = {
    "YANG", "DAN", "INI", "DARI", "PADA",
    "UNTUK", "BANK", "RUPS", "IDX", "BEI",
    "ASIA", "GLOBAL", "BIKA", "THE", "NEWS",
    "SAHAM", "EMIT", "DATA", "LABA"
}


def detect_ticker(article):
    text = (
        article["title"] + " " +
        article.get("summary", "")
    ).upper()

    candidates = set(
        re.findall(r"(?<![A-Z0-9])([A-Z]{4})(?![A-Z0-9])", text)
    )

    candidates -= STOP_WORDS

    return sorted(candidates)[:5]


# ==========================================
# DISCORD SENDER
# ==========================================

def send_discord(message):
    if not DISCORD_WEBHOOK:
        raise RuntimeError(
            "DISCORD_WEBHOOK_URL belum diatur di GitHub Secrets."
        )

    payload = json.dumps({
        "content": message
    }).encode("utf-8")

    request = urllib.request.Request(
        DISCORD_WEBHOOK,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "IndonesiaNewsScreener/1.0"
        },
        method="POST"
    )

    with urllib.request.urlopen(
        request, timeout=30
    ) as response:
        if response.status not in (200, 204):
            raise RuntimeError(
                f"Discord mengembalikan status {response.status}"
            )


def send_messages(lines):
    # Batas aman pesan Discord di bawah 2.000 karakter.
    chunks = []
    current = ""

    for line in lines:
        if len(current) + len(line) + 1 > 1850:
            chunks.append(current)
            current = ""

        current += line + "\n"

    if current:
        chunks.append(current)

    for chunk in chunks:
        send_discord(chunk)


# ==========================================
# MAIN SCREENER
# ==========================================

def main():
    logging.info("Memulai Indonesia News Screener")

    if not DISCORD_WEBHOOK:
        raise RuntimeError(
            "Secret DISCORD_WEBHOOK_URL belum tersedia."
        )

    seen = load_seen()
    all_articles = []

    # Ambil berita dari seluruh sumber yang ditentukan.
    for source, domain in SOURCES.items():
        articles = fetch_news(source, domain)
        all_articles.extend(articles)

    # Tambahan pencarian keterbukaan informasi BEI.
    all_articles.extend(fetch_idx_disclosures())

    cutoff = datetime.now(WIB) - timedelta(
        days=DAYS_BACK
    )

    unique = {}

    for article in all_articles:
        dt = parse_date(article.get("published"))

        # Jika tanggal tersedia, batasi sesuai rentang.
        # Jika tidak tersedia, artikel tetap diperiksa.
        if dt and dt < cutoff:
            continue

        key = article_id(article)

        if key in seen:
            continue

        analysis = analyze_article(article)

        if analysis["score"] < MIN_SCORE:
            continue

        article["analysis"] = analysis
        article["ticker"] = detect_ticker(article)

        unique[key] = article

    ranked = sorted(
        unique.items(),
        key=lambda item: (
            item[1]["analysis"]["score"],
            parse_date(
                item[1].get("published")
            ) or datetime.min.replace(tzinfo=WIB)
        ),
        reverse=True
    )[:MAX_NEWS]

    today = datetime.now(WIB).strftime(
        "%d-%m-%Y %H:%M WIB"
    )

    lines = [
        "📊 **INDONESIA CORPORATE ACTION & ECONOMIC SCREENER**",
        f"🗓️ Laporan: {today}",
        f"🔎 Artikel baru terpilih: {len(ranked)}",
        "━━━━━━━━━━━━━━━━━━━━",
    ]

    if not ranked:
        lines.append(
            "Tidak ditemukan berita baru yang memenuhi "
            "ambang relevansi hari ini."
        )

    for number, (key, article) in enumerate(
        ranked, start=1
    ):
        analysis = article["analysis"]

        dt = parse_date(
            article.get("published")
        )

        date_text = (
            dt.strftime("%d-%m-%Y %H:%M WIB")
            if dt else "Tanggal tidak tersedia"
        )

        categories = ", ".join(
            analysis["categories"]
        )

        keywords = ", ".join(
            analysis["keywords"]
        )

        tickers = (
            ", ".join(article["ticker"])
            if article["ticker"]
            else "Belum terdeteksi"
        )

        lines.append(
            f"\n**{number}. {article['title'][:220]}**\n"
            f"• Sumber: {article['source']}\n"
            f"• Tanggal: {date_text}\n"
            f"• Kategori: {categories}\n"
            f"• Kode saham terdeteksi: {tickers}\n"
            f"• Kata kunci: {keywords}\n"
            f"• Skor relevansi: {analysis['score']}\n"
            f"• Ringkasan: {article['summary'][:450]}\n"
            f"• [Baca berita]({article['url']})\n"
        )

        seen[key] = datetime.now(WIB).isoformat()

    lines.append(
        "\n⚠️ CATATAN:\n"
        "Skor hanya menunjukkan relevansi kata kunci, "
        "bukan rekomendasi beli/jual atau prediksi harga. "
        "Kode saham terdeteksi bersifat sementara dan "
        "harus diverifikasi. Periksa keterbukaan resmi "
        "dan laporan keuangan sebelum menarik kesimpulan."
    )

    send_messages(lines)

    save_seen(seen)

    logging.info(
        "Screener selesai. %s berita dikirim.",
        len(ranked)
    )


if __name__ == "__main__":
    main()
