# Script Scraping DataHukum

Script untuk mengunduh dan mem-parse seluruh data https://www.datahukum.com/
(direktori peraturan perundang-undangan Indonesia, naskah terkonsolidasi +
catatan Putusan MK). Dibuat 2 Desember 2026.

## Syarat

- Python 3.8 atau lebih baru. **Tidak butuh library tambahan** — semua
  pakai modul bawaan Python (urllib, html.parser, json, csv, hashlib).
- Koneksi internet. Situs mengizinkan scraping (robots.txt: `Allow: /`).

## File-file

| File | Fungsi |
|---|---|
| `update_datahukum.py` | **Dipakai sehari-hari.** Update data: ambil yang baru/berubah saja. |
| `download_all.py` | Download penuh pertama kali (semua halaman). |
| `parse_index.py` | Parse direktori (`search/index.php`) jadi `index_direktori.json`. |
| `parse_pages.py` | Parse semua halaman peraturan jadi `datahukum_peraturan.json` + CSV. |
| `README.md` | Penjelasan dataset (dari hasil scrape 2 Des 2026). |

## Cara pakai

### Pertama kali (folder kosong)

```bash
python3 download_all.py   # download ~1000 halaman peraturan (sekitar 5 menit)
python3 parse_index.py    # bangun indeks direktori
python3 parse_pages.py    # parse jadi JSON + CSV (sekitar 1 menit)
```

### Update berkala (kalau ada data baru di situs)

```bash
python3 update_datahukum.py
```

Satu perintah ini mengerjakan semuanya: download ulang direktori +
sitemap + API, lalu download ulang semua halaman peraturan dan hanya
menulis + parse ulang yang isinya **berubah** (dibandingkan lewat hash
SHA-256 di `hashes.json`). Halaman yang isinya sama persis dilewati.
Hasilnya digabung ke `datahukum_peraturan.json` yang sama — record lama
yang berubah diperbarui, yang baru ditambahkan, yang sudah tidak ada di
direktori tetap tersimpan tapi ditandai `di_direktori: false`.

Satu kali jalan update memakan waktu sekitar 5–6 menit (mayoritas untuk
mengecek 1000 halaman satu per satu). Dijalankan seminggu atau sebulan
sekali sudah cukup — situs ini diperbarui beberapa kali dalam sebulan.

## Hasil

| File | Isi |
|---|---|
| `datahukum_peraturan.json` | Dataset utama: tiap peraturan berisi judul, deskripsi, disahkan/diundangkan, nomor LN/TLN, status (Berlaku/Tidak berlaku/Inkonstitusional), kategori, peraturan induk/anak, daftar putusan MK, node terstruktur per pasal (teks + header/isi/penjelasan/catatan MK), dan teks lengkap. |
| `datahukum_ringkasan.csv` | Ringkasan 1 baris per peraturan (url, tipe, kategori, status, judul, tanggal, jumlah pasal, panjang teks). |
| `index_direktori.json` | Indeks direktori: 993 peraturan + kategori + status + struktur pohon. |
| `pages/` | Arsip HTML mentah tiap halaman peraturan. |
| `hashes.json` | Hash SHA-256 tiap halaman (dipakai update untuk deteksi perubahan). |
| `mk_api.json` | Tindak Lanjut Putusan MK (423 relasi). |
| `sema_api.json` | Kesepakatan Kamar MA (6 kamar, 239 topik). |
| `referensi_index.json` | Indeks Referensi (13 buku). |
| `manifest.csv` | Log download (url, nama file, kode HTTP, ukuran). |

## Catatan

- Situs menyatakan materinya kompilasi informatif, **bukan publikasi
  resmi**. Untuk kepastian hukum, rujuk dokumen dari lembaga berwenang.
- Jangan menaikkan jumlah worker di atas 5 tanpa alasan — situsnya
  server kecil; 5 koneksi paralel yang sopan sudah cukup cepat.
- Halaman "Indeks Yurisprudensi" di situs masih "Dalam Pengembangan"
  (belum ada datanya), jadi tidak ikut ter-scrape.
