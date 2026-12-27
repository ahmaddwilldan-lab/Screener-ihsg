
import os
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# ==========================================
# INDONESIA STOCK NEWS SCREENER
# ==========================================

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")

DAYS_BACK = int(os.getenv("DAYS_BACK", "3"))
MAX_NEWS = int(os.getenv("MAX_NEWS", "15"))
MIN_SCORE = int(os.getenv("MIN_SCORE", "3"))

HISTORY_FILE = "berita_seen.json"

SOURCES = [
    "idxchannel.com",
    "idnfinancials.com",
    "market.bisnis.com",
    "emitennews.com",
    "kabarbursa.com",
    "investor.id",
    "idx.id"
]

KEYWORDS = {
    "Aksi Korporasi": [
        "private placement",
        "rights issue",
        "buyback",
        "akuisisi",
        "merger",
        "backdoor listing",
        "dividen",
        "stock split",
        "pengambilalihan",
        "perubahan pengendali"
    ],

    "Ekspansi dan Bisnis": [
        "ekspansi",
        "pabrik baru",
        "kontrak baru",
        "proyek baru",
        "investasi baru",
        "kerja sama",
        "ekspor",
        "kapasitas produksi",
        "tambang baru"
    ],

    "Kinerja Keuangan": [
        "laba bersih",
        "pendapatan meningkat",
        "penjualan meningkat",
        "laba meningkat",
        "utang lunas",
        "restrukturisasi utang",
        "arus kas",
        "kinerja keuangan"
    ],

    "Makroekonomi": [
        "suku bunga",
        "inflasi",
        "nilai tukar rupiah",
        "pertumbuhan ekonomi",
        "bank indonesia",
        "the fed",
        "harga minyak",
        "harga batu bara",
        "harga emas",
        "kebijakan pemerintah",
        "subsidi",
        "pajak"
    ],

    "Sentimen Pasar": [
        "ihsg",
        "investor asing",
        "arus modal",
        "pasar saham",
        "sektor perbankan",
        "sektor energi",
        "sektor properti",
        "sektor komoditas"
    ]
}


def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (json.JSONDecodeError, OSError):
        return []


def save_history(history):
    with open(HISTORY_FILE, "w", encoding="utf-8") as file:
        json.dump(history, file, ensure_ascii=False, indent=2)


def search_news(source):
    query = f"site:{source} saham OR emiten OR ekonomi when:{DAYS_BACK}d"

    params = urllib.parse.urlencode({
        "q": query,
        "hl": "id",
        "gl": "ID",
        "ceid": "ID:id"
    })

    url = "https://news.google.com/rss/search?" + params

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            xml_data = response.read()

        root = ET.fromstring(xml_data)
        articles = []

        for item in root.findall(".//item"):
            title = item.findtext("title", default="").strip()
            link = item.findtext("link", default="").strip()
            pub_date = item.findtext("pubDate", default="").strip()

            if not title or not link:
                continue

            articles.append({
                "title": title,
                "link": link,
                "date": pub_date,
                "source": source
            })

        return articles

    except Exception as error:
        print(f"Gagal mengambil {source}: {error}")
        return []


def calculate_score(title):
    text = title.lower()
    score = 0
    categories = []

    for category, keywords in KEYWORDS.items():
        matched = [
            keyword for keyword in keywords
            if keyword in text
        ]

        if matched:
            score += len(matched)
            categories.append(category)

    return score, categories


def format_date(date_text):
    try:
        date = parsedate_to_datetime(date_text)
        return date.strftime("%d-%m-%Y %H:%M WIB")
    except Exception:
        return "Tanggal tidak tersedia"


def send_discord(message):
    if not DISCORD_WEBHOOK_URL:
        print("ERROR: DISCORD_WEBHOOK_URL belum diatur.")
        return False

    payload = json.dumps({
        "content": message
    }).encode("utf-8")

    request = urllib.request.Request(
        DISCORD_WEBHOOK_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Indonesia-News-Screener"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status in (200, 204)

    except Exception as error:
        print(f"Gagal mengirim Discord: {error}")
        return False


def main():
    print("Memulai Indonesia Stock News Screener...")

    history = load_history()
    seen_links = set(history)

    all_articles = []

    for source in SOURCES:
        print(f"Mencari berita: {source}")

        articles = search_news(source)
        all_articles.extend(articles)

    new_articles = []

    for article in all_articles:
        link = article["link"]

        if link in seen_links:
            continue

        score, categories = calculate_score(article["title"])

        if score < MIN_SCORE:
            continue

        article["score"] = score
        article["categories"] = categories

        new_articles.append(article)

    new_articles.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    selected = new_articles[:MAX_NEWS]

    if not selected:
        print("Tidak ada berita baru yang memenuhi kriteria.")
        return

    today = datetime.now(timezone.utc).strftime("%d-%m-%Y")

    message = (
        f"**INDONESIA STOCK NEWS SCREENER**\n"
        f"📅 Tanggal: {today}\n"
        f"📰 Berita terpilih: {len(selected)}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
    )

    for index, article in enumerate(selected, start=1):
        categories = ", ".join(article["categories"])

        section = (
            f"\n**{index}. {article['title']}**\n"
            f"📊 Skor relevansi: {article['score']}\n"
            f"🏷️ Kategori: {categories}\n"
            f"📰 Sumber: {article['source']}\n"
            f"🕒 Tanggal: {format_date(article['date'])}\n"
            f"🔗 {article['link']}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
        )

        if len(message) + len(section) > 1850:
            if send_discord(message):
                message = "**LANJUTAN BERITA SCREENER**\n"
            else:
                return

        message += section

    if message.strip():
        if not send_discord(message):
            return

    for article in selected:
        seen_links.add(article["link"])

    save_history(list(seen_links))

    print("Screener selesai.")


if __name__ == "__main__":
    main()
