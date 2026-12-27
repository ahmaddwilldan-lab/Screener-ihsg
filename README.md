# Indonesia Corporate Action & Economic News Screener

Screener berita harian Python → Discord untuk enam media yang diminta dan keterbukaan informasi BEI.

## Yang disaring
- Private placement, backdoor listing, rights issue, akuisisi, merger, buyback, perubahan pengendali.
- Ekspansi, proyek/kontrak baru, kapasitas dan kebijakan produksi, subsidi/insentif.
- Kinerja keuangan, kenaikan pendapatan/laba, pelunasan atau restrukturisasi utang.
- Inflasi, suku bunga, rupiah, kebijakan ekonomi lokal, ekonomi global, komoditas.
- Berita yang menyebut undervalue/valuasi murah (hanya ditandai, tidak dihitung otomatis sebagai saham undervalued).

## Cara memasang
1. Buat repository baru di GitHub, misalnya `indonesia-news-screener`.
2. Upload seluruh isi folder ini ke root repository.
3. Di Discord, buat webhook pada channel tujuan: **Edit Channel → Integrations → Webhooks → New Webhook → Copy Webhook URL**.
4. Di GitHub repository: **Settings → Secrets and variables → Actions → New repository secret**.
   - Name: `DISCORD_WEBHOOK_URL`
   - Secret: URL webhook Discord (jangan pernah ditulis di source code).
5. Buka tab **Actions**, aktifkan workflow bila diminta, lalu jalankan **Daily Indonesia News Screener → Run workflow** untuk tes.
6. Otomatis berjalan setiap hari pukul **07.30 WIB**. Jadwal GitHub Actions bisa terlambat beberapa menit dan workflow terjadwal dapat dinonaktifkan sementara oleh GitHub pada repo yang tidak aktif.

## Pengaturan
Ubah `MIN_SCORE`, `MAX_ITEMS`, dan `DAYS_BACK` pada `.github/workflows/daily.yml`.
- `MIN_SCORE=3`: lebih banyak berita masuk.
- `MIN_SCORE=5`: lebih selektif.
- `MAX_ITEMS=12`: batas berita per laporan.
- `DAYS_BACK=2`: rentang pencarian dua hari untuk mengurangi berita terlewat bila jadwal gagal sehari.

## Catatan sumber & keterbatasan
- Media berita dicari melalui Google News RSS dengan pembatasan domain. Ini bukan API resmi media dan hasilnya bergantung pada indeks Google News.
- BEI dicoba melalui halaman keterbukaan informasi publik. Struktur halaman bisa berubah; parser dapat perlu disesuaikan.
- Tidak semua situs menyediakan RSS/API publik yang stabil. Artikel berbayar, halaman yang memblokir bot, atau berita yang tidak terindeks mungkin tidak tertangkap.
- Klasifikasi menggunakan kata kunci; ia bisa melewatkan sinonim atau salah mengartikan konteks. Ticker 4 huruf juga hanya deteksi awal, bukan identifikasi yang dijamin benar.
- Skor adalah skor relevansi berita, bukan skor fundamental, valuasi, rekomendasi, atau prediksi harga. Berita ekspansi/rights issue/buyback tidak otomatis positif.
- Periksa dokumen keterbukaan BEI dan laporan keuangan emiten sebelum mengambil kesimpulan.

## Menjalankan di komputer sendiri
```bash
pip install -r requirements.txt
# macOS/Linux:
export DISCORD_WEBHOOK_URL="URL_WEBHOOK_DISCORD"
python main.py
```
Windows PowerShell:
```powershell
$env:DISCORD_WEBHOOK_URL="URL_WEBHOOK_DISCORD"
python main.py
```
