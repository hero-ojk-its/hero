# Verifikasi Langkah Server Pasca-#273 — 7 Desember 2026

Peran: Data/ML. Sumber angka: `api.mirzafathir.com`, 1.538 dokumen diunduh
halaman demi halaman pada 7 Des 2026 09:47 UTC (**baca saja**, tidak ada data
produksi yang diubah dari sesi ini).

## Kesimpulan

**Bagian 6 laporan audit 3 Des baru jalan separuh.** Langkah 3 (`bridge relasi`)
sudah jalan, tetapi **langkah 2 (`ulang-ekstraksi` dokumen jenis-beda) dan
langkah `bridge identitas` belum**. Akibatnya tiga temuan audit yang sudah
diperbaiki di kode masih utuh di produksi, dan UAT 1.1 (sort hierarki) masih
terhalang.

## Bukti

### Yang sudah berubah → `bridge relasi` jalan

| Metrik | Audit 3 Des | Live 7 Des | Keterangan |
|---|---|---|---|
| `gagal` | 164 | **27** | turun, sesuai harapan |
| `tidak_diketahui` | 162 | **97** | status dihitung dari graf |
| `dicabut` | 261 | **275** | mendekati simulasi audit (277) |
| `diubah` | 129 | **140** | |

### Yang belum berubah → ekstraksi ulang + `identitas` belum jalan

Empat penunjuk yang saling bebas, semuanya menunjuk hal yang sama:

1. **146 keputusan Ketua Bapepam masih berjenis `UU`.** Jenis `UU` di produksi
   masih 181; audit memperkirakan 183 → 31 dan BAPEPAM → 176. Live: BAPEPAM 5,
   PERATURAN BAPEPAM 7, KLASIFIKASI BAPEPAM 2.
   *Kodenya sudah benar* — 1.538 nomor produksi dijalankan lewat
   `_selaraskan_jenis` di mesin lokal: **146 dari 146 terklasifikasi BAPEPAM.**
   Jadi ini murni langkah operasional yang belum dijalankan, bukan sisa bug.
2. **485 dokumen korpus masih tanpa `identity_key`** (audit: 567). Dijalankan
   kering lewat `ref_for_record` di lokal: **481 dari 485 bisa diisi** oleh
   `hero bridge identitas`. Selama kosong, pasal berdampaknya tak bisa disorot
   (#79).
3. **Kolom `bidang` masih 15 ragam, bukan 8.** `normalise_bidang` (#273) dan
   penyimpanan sebagai kode baku (#275) hanya berlaku saat dokumen ditulis
   ulang. 29 dokumen masih membawa nilai lama: `IKNB` (17), `Perbankan` (5),
   `Pasar Modal` (3), `PPDP`, `Perbankan; Syariah`, dan satu kalimat penuh
   ("Perilaku Pelaku Usaha Jasa Keuangan, Edukasi dan Pelindungan Konsumen").
4. **Jenis sampah masih ada** di `by_regulation_type`:
   `PERATURAN/KEPUTUSAN MENTRI` (7, salah ketik), `UNDANG-UNDANG; PERATURAN
   BAPEPAM` (1), dan tiga ragam BAPEPAM yang berdiri sendiri-sendiri.

Catatan: `perlu_koreksi` **naik** 281 → 290, berlawanan dengan harapan audit —
wajar bila ekstraksi ulang memang belum dijalankan.

## Yang perlu dijalankan (tidak berubah dari audit §6)

Urutannya tetap mengikat: koreksi metadata membentuk ulang `identity_key`, jadi
identitas diisi **sesudah** ekstraksi ulang.

```bash
cd /opt/hero
.venv/bin/hero bridge identitas --kering --tulis-jenis-beda /tmp/jenis_beda.txt
xargs -a /tmp/jenis_beda.txt -I{} .venv/bin/hero bridge ulang-ekstraksi -d {} --yakin
.venv/bin/hero bridge ekstraksi --loop
.venv/bin/hero bridge identitas
.venv/bin/hero bridge relasi
```

Penerimaan sesudahnya: `UU` turun ke ±31, BAPEPAM naik ke ±176, `bidang` tinggal
8 nilai tanpa nilai tak dikenal, `identity_key` kosong turun dari 485 ke ±4, dan
jenis salah ketik hilang dari `by_regulation_type`.

## Sisa cacat data yang tidak selesai oleh langkah di atas

Empat dokumen tetap tak teridentifikasi karena **nomornya sendiri rusak di
sumber**, bukan karena polanya kurang:

| Dok | Jenis | `regulation_number` | Soalnya |
|---|---|---|---|
| #1632 | UU | `XIV.B.2` | nomor peraturan Bapepam gaya lama (angka Romawi), bukan nomor/tahun |
| #1981 | UU | `PEDOMAN MENGENAI BENTUK DAN ISI PROSPEKTUS…` | judul terbaca sebagai nomor |
| #1870 | UU | `1500/LK/1999` | keputusan Menteri Keuangan, berjenis salah |
| #1869 | KEPMEN | `1500/LK/1999` | kode `/LK/` belum dikenal |

#1869/#1870 juga tampak **kembar** (nomor sama, jenis berbeda) — perlu diperiksa
saat bersih-bersih duplikat.

Satu cacat sejenis **sudah diperbaiki** di cabang
`fix/identitas-bapepam-tahun-terpotong`: #1787 bernomor `KEP-179/BL/200`
(tahun terpotong) sebelumnya ditolak `canonical_ref` sehingga tak punya
identitas sama sekali.

## Metode

* Dokumen diambil lewat `GET /api/v1/documents/?limit=100&skip=…` dengan
  `curl -A curl/8` (Cloudflare menolak UA python), 16 halaman, dedup per `id`.
* Klasifikasi ulang dan pengisian identitas kering dijalankan dengan kode
  `main` di mesin lokal atas nomor produksi — tidak ada tulis ke backend.
* SSH ke server ditolak classifier dari sesi Claude, jadi langkah §6 harus
  dijalankan pengguna.
