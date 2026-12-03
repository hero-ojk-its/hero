# Audit Lapisan Data — 3 Desember 2026

*Tim Data/ML · untuk PM, PO (Pak Faris, Pak Andika), Backend, Frontend, dan QA*

Audit ini menindaklanjuti **MoM Weekly #11** (1 Des, `docs/28`) dan **Lembar Uji Mitra 1 Des**
(`docs/Lembar_Uji_Mitra_HERO_20261201.xlsx`). Semua angka diambil dari API produksi dan riwayat
analisa di server pada 3 Des 2026 (baca saja), dari kode di `main`, dan dari PDF asli yang diunduh
dari backend. Yang **terbukti** dipisahkan dari yang **masih dugaan**.

## 1. Posisi per hari ini (format *tracking* yang diminta Pak Faris)

| Fase | Target | Posisi lapisan data | Yang menahan |
|---|---|---|---|
| Fase 1 — Scraping & Ingest | diterima | Sumber jalan; 164 dokumen berstatus `gagal` dan 281 di antrean koreksi | Kegagalan warisan kode lama (bagian 3) |
| Fase 2 — Analisa & Summary | diterima | Mode Deterministik < 5 menit terpenuhi; mode AI 4 dari 24 jalan > 5 menit | Batas waktu mode AI (bagian 5) |
| Fase 3 — Harmonisasi | M3 29 Nov (lewat) | Recall otomatis 92,8% terarah / 86,0% seluruh KB (≥ 70%); mesin & layar jalan | **Validasi sampling DPEA belum masuk** (#74); bug temuan hilang (bagian 2) sudah diperbaiki, menunggu merge |
| Fase 4 — Tanggapan PoV | **M4 13 Des** | Mesin, ekspor, versi, dan lembar validasi buta siap; contoh 4 draft (target ≥ 3) | **Pilot user belum ditunjuk** (#29) dan contoh surat mitra belum ada (#27) |
| Fase 5 — Stabilisasi & UAT | 24 Des | Belum mulai di sisi data | Fallback tanpa AI (#83), dokumentasi teknis (#86) |

Target aplikasi 18 Des: **sisa 15 hari kerja**. Yang menahan Fase 3 dan 4 bukan lagi mesinnya,
melainkan **dua masukan dari mitra**: isian lembar sampling harmonisasi dan penunjukan pilot user.

## 2. Temuan utama: temuan harmonisasi hilang diam-diam

Gerbang backend mengirim daftar dokumen pembanding yang boleh dipakai, tetapi layanan analisa
mencocokkan ke **seluruh** korpus lalu membuang temuan yang pembandingnya tidak diizinkan. Pasal
draft yang padanan terbaiknya kebetulan tidak diizinkan **kehilangan temuannya sama sekali**,
padahal padanan kedua boleh ditampilkan. Ringkasan pun tidak lagi cocok dengan daftar temuan.

Bukti dari riwayat analisa produksi:

| Draft | Ringkasan menyebut | Temuan tampil | `disaring_backend` |
|---|---:|---:|---:|
| #2028 (RPOJK TI BPR/BPRS) | 49 pasal | 44 | 31 |
| #2027 (Peraturan Pelaksanaan UU P2SK) | 247 pasal | 247 | 530 |
| #2026 (Perubahan POJK 69) | 59 pasal | 59 | 70 |

**Sudah diperbaiki** (PR #273): korpus dibatasi **sebelum** pencocokan, sehingga tiap pasal draft
mendapat padanan terbaik dari korpus yang diizinkan dan jumlah temuan selalu sama dengan ringkasan.
Ditambah uji regresi agar tidak terulang. Juga: korpus yang habis karena pembatasan sekarang
menyebut sebabnya sendiri, tidak lagi memakai pesan "draft atau korpus tanpa pasal terbaca" yang
membuat mitra menandai UAT 2.7 gagal tanpa petunjuk.

## 3. Kualitas Knowledge Base (1.527 dokumen aktif)

### 3.1 Jenis peraturan salah pada 231 dokumen — berdampak langsung ke UAT 1.1

Tidak ada entri Bapepam di daftar jenis, dan pola "UNDANG-UNDANG" yang longgar menangkap klausul
*Mengingat*. Akibatnya **147 keputusan/peraturan Ketua Bapepam-LK tersimpan berjenis UU**.

| | Sebelum | Sesudah koreksi |
|---|---:|---:|
| UU | 183 | **31** |
| BAPEPAM | 8 + 7 (dua ejaan) | **176** |
| Jenis sampah ("PERATURAN/KEPUTUSAN MENTRI", "KLASIFIKASI BAPEPAM", "PPBI", "UNDANG-UNDANG; PERATURAN BAPEPAM") | 36 | **0** |

Pak Faris meminta sort dashboard memakai **jenis regulasi berurutan hierarki** (UAT 1.1). Dengan
data sekarang, 147 keputusan Bapepam akan duduk di puncak hierarki sebagai "UU". Urutan hierarki
sebaiknya **menunggu data ini dibersihkan**, atau mitra akan melihat urutan yang salah.

### 3.2 567 dokumen tanpa identitas kanonik

`identity_key` (`JENIS|NOMOR|TAHUN`) adalah satu-satunya tali yang menyambungkan dokumen ke graf
relasi: status dicabut/diubah dikirim per kunci, dan harmonisasi mengenali peraturan yang dirujuk
draft lewat kunci yang sama. Backend sengaja hanya menebak kunci untuk jenis OJK, dan lapisan data
tidak pernah mengirimkannya — jadi **181 UU dan 170 PBI, justru peraturan yang paling sering
dirujuk draft, tidak tersambung sama sekali**.

Perintah baru `hero bridge identitas` mengisi **538 kunci** (PBI 189, BAPEPAM 155, SEOJK 61,
POJK 34, PMK 30, UU 27, KMK 18, …), melaporkan 32 nomor yang tidak terbaca, dan menemukan 4 kunci
yang berbeda dari yang tersimpan (mis. #790 tersimpan `SEOJK|43|2016`, seharusnya `POJK|43|2015`).

### 3.3 Kolom `bidang`: 21 nilai untuk 9 kategori

Empat penghasil memakai kosakata sendiri — kode (`iknb`), label (`IKNB`), label sektor JDIH yang
panjang ("IKNB (Sebelum UU Nomor 4 Tahun 2023)"), dan deteksi sektor backend ("Asuransi",
"Fintech", "Tata Kelola IT & AI"). Satu kategori tampil sebagai beberapa filter di layar KB dan
jumlahnya terpecah di dashboard. Sesudah disatukan: **21 → 8 kategori, tanpa sisa**
(pasar-modal 530, perbankan 458, iknb 320, tata-kelola 91, kelembagaan 62,
teknologi-informasi 38, apu-ppt 23, perlindungan-konsumen 5).

> Untuk Backend: `metadata_extraction_service._detect_sector` masih memakai daftar sektornya
> sendiri. Supaya unggahan manual tidak memasukkan nilai baru lagi, daftar itu sebaiknya mengikuti
> `pipeline/config/kategori.yaml` (satu sumber aturan, ADR-07).

### 3.4 Dokumen `gagal` (164) dan antrean koreksi (281) ternyata warisan kode lama

Seluruh 168 baris kegagalan beralasan sama: *"percobaan ekstraksi habis"* — dicoba tiga kali, gagal,
lalu berhenti. Semuanya dibuat 15–16 November, **sebelum** perbaikan ekstraksi (#204, #221, #224)
terpasang.

Pengujian langsung pada **14 dokumen `gagal`** yang diunduh dari backend: **14 dari 14 terbaca
sekarang**, 10 di antaranya lengkap dengan pasal (4 sisanya SEOJK, yang memang tidak berpasal —
lihat 3.5). Pada **10 dokumen antrean koreksi**: 10 dari 10 mendapat jenis yang benar dan 9 dari 10
mendapat identitas.

**Tindakan:** antre ulang ekstraksinya sesudah PR #273 masuk. Bukan perbaikan kode baru, hanya
pekerjaan operasional.

### 3.5 Risiko yang belum ditangani: 414 SEOJK tidak punya pasal

Sampel 8 SEOJK berstatus `terindeks`: **8 dari 8 memiliki 0 pasal** (POJK, PBI, dan UU semuanya
berpasal). Sebabnya SEOJK bukan dokumen berpasal — isinya butir berangka romawi ("I. KETENTUAN
UMUM", lalu "A.", lalu "1."), dan dokumen itu sendiri mengutip dirinya sebagai "butir II.E.5".

Dampaknya: **27% Knowledge Base (414 dokumen) tidak pernah ikut harmonisasi per pasal** maupun Key
Takeaways per pasal. Bila mitra bertanya "kenapa SEOJK X tidak muncul sebagai pembanding?",
inilah jawabannya.

**Belum saya ubah, dan sengaja.** Menambahkan ±8.000 unit baru ke korpus akan menggeser ambang
kemiripan yang dikalibrasi pada pasangan POJK, dan risikonya adalah presisi turun — hal yang
justru dikeluhkan mitra ("di bawah 50% tidak layak dikutip", Weekly #10). Usul: ukur dulu dengan
`hero harmonisasi evaluasi` memakai unit butir, baru putuskan; dikerjakan sesudah M4 bila waktu
mengizinkan. Preseden teknisnya sudah ada — Keputusan tanpa pasal memakai diktum sebagai unit
setara (#197).

### 3.6 Data uji dan kemungkinan duplikat

* **Dokumen uji di Knowledge Base:** #89 ("…TATA KELOLA LEMBAGA JASA KEUANGAN **UJI**", unggahan
  manual). Satu-satunya yang jelas data uji. (Catatan kejujuran: penyaringan kata kunci saya juga
  menangkap "Uji Kemampuan dan Kepatutan / *Fit and Proper Test*" — itu nama peraturan asli, bukan
  data uji.)
* **Draft kajian uji** yang mengotori riwayat Analisa: #2029 (dari `kupon.pdf`), #884, #882, #881,
  #885, #886, #887, #2006, #2007, dan empat salinan #2011–#2014.
* **30 kelompok (64 dokumen)** punya jenis + nomor + tahun sama tetapi tidak ditandai duplikat,
  mis. PBI 14/14/PBI/2012 → #1641, #1619, #1604, #1642. Sesudah `identity_key` terisi, cek duplikat
  identitas backend akan berjalan sendiri pada dokumen-dokumen ini; sisanya perlu keputusan manual.
* **#1961** berjudul "Document2" — judulnya gagal terbaca, bukan data uji; ikut terkoreksi saat
  ekstraksi ulang (sekarang terbaca `BAPEPAM KEP-78/PM/1996`).

Keputusan menonaktifkan dokumen ada di aplikasi (peran PM/QA), bukan di lapisan data — daftar di
atas disiapkan agar bisa dieksekusi tanpa menebak.

## 4. Jawaban atas Lembar Uji Mitra 1 Desember

**1.2 — "saya ketik 'waterfall' keluar regulasi yang tidak mengandung keyword; apakah search sampai
ke dalam file?"**
Ya, pencarian **sudah mencapai isi dokumen**. Diuji di API produksi: `waterfall` mengembalikan
tepat satu dokumen, #700 (Perhitungan Permodalan untuk Eksposur Bank terhadap Lembaga Kliring),
dengan kutipan dari isinya: *"…urutan penggunaan sumber dana melalui QCCP loss bearing **waterfall**
dalam hal terdapat anggota CCP yang mengalami gagal bayar…"*. Kata itu memang tidak ada di judul
peraturan mana pun. Yang perlu diperbaiki ada di tampilan: kutipan yang menandai kata temuan
dikirim backend, jadi mitra bisa melihat *mengapa* sebuah peraturan muncul.

**1.3 — "belum bisa mengakomodir halaman child /\*" dan "gagal karena server dimuat ulang"**
Dua hal berbeda:
1. *Pola `/*`* — situs regulasi OJK ditelusuri adapter khusus yang mengikuti penomoran halaman
   `default.aspx`; pada tolok ukur 3 Okt ia mengindeks 1.577 regulasi. Jadi kedalaman bukan
   dibatasi pola URL, melainkan **batas halaman pemindaian**: pemindaian 2 Des hanya menyentuh
   5 halaman → 50 regulasi. Yang perlu dinaikkan adalah batas halamannya, bukan pola URL-nya.
2. *"Dihentikan karena server dimulai ulang"* — pemindaian JDIH 1 Des putus karena layanan
   di-restart di tengah jalan (pekerjaan pemindaian belum tahan restart). Pemindaian JDIH 2 Des
   berikutnya selesai normal: 445 PDF, 150 regulasi.

**Bebas 2 — sinkron OneDrive menghasilkan 0 PDF**
Tautan OneDrive mitra dipindai pada kedalaman 1, dan **4 subfolder tidak ditelusuri**; PDF-nya ada
di dalam subfolder itu. Perlu dipindai dengan kedalaman ≥ 2. Folder lokal `uji_dpea` sendiri
terbaca normal (5 berkas).

**1.4 / 2.1 — "metadata harus terindeks otomatis, bukan user input"**
Lapisan data memang mengekstrak metadata sendiri (jenis, nomor, tahun, perihal, tanggal) beserta
tingkat keyakinan per field — itulah yang mengisi antrean koreksi 281 dokumen di bagian 3.4.
Penyebab terbesar keyakinan rendah adalah **jenis peraturan (257 dari 281)**, yang diperbaiki di
PR #273.

## 5. Waktu proses (butir UAT 2.1 dan metrik M-04)

Diukur dari 1.142 catatan riwayat analisa produksi:

| Mode | Jalan | Median | Maksimum | > 5 menit |
|---|---:|---:|---:|---:|
| Deterministik | 43 | **0,2 dtk** | 3 dtk | 0 |
| AI | 24 | 31 dtk | **692 dtk** | 4 |
| Harmonisasi (deterministik) | 31 | 7,5 dtk | 17,5 dtk | 0 |

Mode Deterministik — yang menjadi dasar penerimaan M2 — jauh di bawah 5 menit. Keempat jalan yang
melampaui 5 menit semuanya **mode AI pada 30 November**, saat layanan analisa sedang tertekan
memori (#254). Angka ini belum termasuk waktu unggah dan ekstraksi; pengukuran ujung-ke-ujung pada
10 dokumen masih harus dilakukan untuk mengunci M-04 secara resmi.

## 6. Yang harus dijalankan di server (berurutan)

Urutannya penting: koreksi metadata di backend menghitung ulang `identity_key` dengan penebak
OJK-saja, jadi identitas diisi **sesudah** ekstraksi ulang.

```bash
# 0. sesudah PR #273 masuk dan ter-deploy
cd /opt/hero

# 1. lihat dulu, jangan kirim apa pun
.venv/bin/hero bridge identitas --kering --tulis-jenis-beda /tmp/jenis_beda.txt

# 2. antre ulang: dokumen jenis-beda + yang gagal + antrean koreksi
#    (jenis, nomor, identitas, dan bidang dibaca ulang dengan kode baru)
xargs -a /tmp/jenis_beda.txt -I{} .venv/bin/hero bridge ulang-ekstraksi -d {} --yakin
.venv/bin/hero bridge ekstraksi --loop

# 3. isi identitas, lalu hitung ulang status keberlakuan dari graf
.venv/bin/hero bridge identitas
.venv/bin/hero bridge relasi
```

Sesudah itu periksa `/api/v1/dashboard/summary`: `by_regulation_type` tidak lagi memuat jenis
sampah, `gagal` turun dari 164, dan `needs_review` turun dari 281.

## 7. Sisa pekerjaan Data/ML sampai 18 Desember

| # | Pekerjaan | Status | Menunggu |
|---|---|---|---|
| #74 | Validasi sampling harmonisasi (M3 "divalidasi manual") | Lembar & penghitung siap (`hero harmonisasi nilai-sampling`) | **Isian DPEA** |
| #77–#79 | Fase 4: kelengkapan pasal wajib, narasi PoV, penyorotan pasal berdampak | Mesin, ekspor, versi, lembar validasi buta siap; rantai ujung-ke-ujung sudah diuji mekanis hari ini | **Pilot user (#29)** dan contoh surat (#27) |
| #54 | Rumusan label klasifikasi harmonisasi | Draf definisi siap: `KLASIFIKASI_HARMONISASI_UNTUK_MITRA.md` | Persetujuan Pak Faris |
| — | Ekstraksi ulang & isi identitas (bagian 6) | Perintah siap | Merge PR #273 |
| — | Butir SEOJK sebagai unit harmonisasi (3.5) | Diukur dulu, belum diubah | Keputusan prioritas |
| #83, #86 | Fallback tanpa AI & dokumentasi teknis (Fase 5) | Belum mulai | — |

## 8. Catatan metode

* Angka produksi diambil 3 Des 2026 dari `api.mirzafathir.com` (1.527 dokumen aktif, 168 baris
  kegagalan, 281 antrean koreksi, 1.142 catatan riwayat analisa) — semuanya baca saja.
* Pengujian ekstraksi dijalankan di mesin lokal atas 24 PDF asli yang diunduh dari backend; tidak
  ada dokumen mitra yang masuk repo.
* Pemanggilan `/ml/analisa` untuk mengukur waktu menambah catatan baru di riwayat analisa server
  (5 dokumen: #700, #106, #89, #2016, #2025). Tidak ada data KB yang diubah.
* Recall M3 diukur ulang sesudah perbaikan: **93,7%** pada 44 pasangan perubahan ↔ induk (target
  ≥ 70%), jadi perbaikan di PR #273 tidak menggeser ambang M3.
