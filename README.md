# DataHukum Scraper

Script untuk mengunduh dan mem-parse seluruh data https://www.datahukum.com/ —
direktori peraturan perundang-undangan Indonesia (naskah terkonsolidasi +
catatan Putusan MK), oleh [LeIP](https://leip.or.id/).

Dataset hasil scrape 2 Desember 2026 (diperbarui malam yang sama):
**1.006 peraturan, 71.963 pasal, 67,8 juta karakter teks lengkap.**
Status: 717 Berlaku, 279 Tidak berlaku, 5 Inkonstitusional (Putusan MK).
93 peraturan punya catatan Putusan MK.

Dataset lengkap juga tersedia di Hugging Face (publik):
https://huggingface.co/datasets/podsni/datahukum

## Isi repo

| File | Isi |
|---|---|
| `update_datahukum.py` | **Dipakai sehari-hari.** Update data: ambil yang baru/berubah saja. |
| `download_all.py` | Download penuh pertama kali (semua halaman). |
| `parse_index.py` | Parse direktori jadi `index_direktori.json`. |
| `parse_pages.py` | Parse halaman peraturan jadi `datahukum_peraturan.json` + CSV. |
| `datahukum_ringkasan.csv` | Ringkasan 1 baris per peraturan (1.006 baris). |
| `index_direktori.json` | Indeks direktori: 993 peraturan + kategori + status + struktur pohon. |
| `mk_api.json` | Tindak Lanjut Putusan MK (423 relasi). |
| `sema_api.json` | Kesepakatan Kamar MA (6 kamar, 239 topik). |
| `referensi_index.json` | Indeks Referensi (13 buku). |
| `hashes.json` | Hash SHA-256 tiap halaman (dipakai update untuk deteksi perubahan). |

## Cara pakai

Tidak butuh library tambahan — hanya **Python 3.8+** (stdlib saja).

```bash
# Pertama kali (folder kosong)
python3 download_all.py
python3 parse_index.py
python3 parse_pages.py

# Update berkala (kalau ada data baru di situs)
python3 update_datahukum.py
```

`update_datahukum.py` mengerjakan semuanya: download ulang direktori +
sitemap + API, lalu download ulang semua halaman peraturan dan hanya
menulis + parse ulang yang isinya **berubah** (dibandingkan lewat hash
SHA-256 di `hashes.json`). Sekali jalan sekitar 5–6 menit. Dijalankan
seminggu atau sebulan sekali sudah cukup.

## Dataset lengkap

File `datahukum_peraturan.json` (207 MB, per pasal terstruktur + teks
lengkap) dan arsip HTML mentah (`pages/`, 166 MB) **tidak ada di repo ini**
karena GitHub membatasi satu file maksimal 100 MB. Paket lengkapnya
(JSON + CSV + indeks + MK/SEMA/referensi + HTML mentah, ZIP ~52 MB) ada di
[Releases](../../releases) repo ini, dan datasetnya (JSON + CSV + indeks)
juga ada di Hugging Face: https://huggingface.co/datasets/podsni/datahukum

## Catatan

- Situs menyatakan materinya kompilasi informatif, **bukan publikasi
  resmi**. Untuk kepastian hukum, rujuk dokumen dari lembaga berwenang.
- Situs mengizinkan scraping (`robots.txt: Allow: /`). Jaga jumlah worker
  tetap 5 — servernya kecil, 5 koneksi paralel yang sopan sudah cukup cepat.
- Halaman "Indeks Yurisprudensi" di situs masih "Dalam Pengembangan"
  (belum ada datanya), jadi tidak ikut ter-scrape.
