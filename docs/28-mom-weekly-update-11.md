# MoM — Weekly Update #11 (Sprint 7 · Review UAT dan Tracking Fase)

**Tanggal:** Selasa, 1 Desember 2026 · ± 57 menit (14.00–15.00) · Zoom
**Hadir DPEA:** Pak Faris Budi (Product Owner), Pak Andika Prihandoko (Mentor — hadir di awal, lalu pamit karena ada panggilan)
**Hadir Tim:** Zaky (PM/BA), Ikhwan (Frontend), Rafli (Backend)
**Berhalangan:** Fathir (Data/ML) dan Hamdan (Infra/QA) — ada agenda; jawaban tertulis Fathir disampaikan Zaky
**Notulis:** Zaky
**Rekaman:** *(menyusul)*

> Weekly 24 November tidak berlangsung karena Zaky berhalangan (masih dalam pemulihan). Rapat ini sekaligus membahas hasil UAT dari DPEA yang dikirim pagi ini.

---

## 1. Ringkasan singkat

- Rapat pertama setelah jeda dua minggu. Pak Faris meminta pembahasan pelan-pelan sampai pukul 15.00 agar tidak ada miskomunikasi: posisi proyek per fase lebih dulu, lalu hasil UAT dicocokkan satu per satu dengan aplikasinya.
- **Posisi:** menurut jadwal seharusnya sudah Fase 4, tetapi Fase 1–3 masih punya item terbuka. Papan proyek belum diperbarui anggota sejak Sprint 6.
- **Target akhir aplikasi: 18 Desember 2026.** Minggu terakhir (sampai 24 Des) hanya untuk dokumentasi dan laporan.
- **UAT dipisah per fase** (tab Fase 1, 2, 3, 4) dengan skenario lengkap. UAT Fase 3 dan 4 dibahas bersama.
- **Disiplin fase:** idealnya sebuah fase diterima dulu sebelum fase berikutnya dimulai. Mengerjakan fase berikutnya lebih awal boleh, asal fase sebelumnya sudah selesai.
- **Temuan UAT utama:**
  - Unggahan untuk Analisa ikut masuk Knowledge Base, padahal seharusnya tidak.
  - Belum ada penolakan berkas yang tidak sesuai format.
  - Metadata masih diisi pengguna.
  - Pencarian belum menemukan kata di dalam isi dokumen.
  - Scraping URL dan sinkron folder belum jalan saat diuji.
- **Manajemen role dan login dipindah ke Fase 5.**
- **Format rapat berikutnya:** buka dengan *tracking* — posisi, target, fase yang terlambat beserta kendala, *workaround*, dan target selesainya.

---

## 2. Laporan progres per orang

### Zaky — PM / BA
- **VPS:** biaya Hostinger cukup mahal, sehingga tim sedang menjajaki platform lain. Masih tahap pembicaraan, belum ada tindak lanjut.
- **Tindak lanjut Weekly #10:** sebagian sudah dikerjakan, sebagian masih berjalan.
- **Jawaban tertulis Fathir** atas poin UAT 1.2 dan 1.3 (pencarian dan scraping) baru dikirim pagi ini.
- Menunggu hasil UAT untuk tahu apa yang perlu diperbaiki, sehingga tim memutuskan lanjut ke fase berikutnya sambil mengoptimalkan Analisa. Item tanggapan PoV sudah mulai dikerjakan sebagai bagian dari harmonisasi; semuanya masih *in progress*.
- **Papan proyek Sprint 6** belum diperbarui anggota meski sudah diingatkan beberapa kali. Papan ini langsung dipakai dosen untuk penilaian.
- **Status Fase 1** (dari papan):
  - PRD dan dokumen sprint review Sprint 2 sudah selesai.
  - Item *ground truth* per situs menurut Zaky mungkin tidak diperlukan lagi, karena jumlah dokumennya terus bertambah.
  - Sisa satu: bug API tanpa login (#113). Rancangan awal memakai login dan role, lalu dirombak agar bisa diakses tanpa login; Hamdan menemukan bug-nya. Kemungkinan sudah diperbaiki, tetapi perlu konfirmasi Hamdan.
- **Status Fase 2** (dijawab bersama Rafli dan Ikhwan):

  | Item | Status |
  | --- | --- |
  | OCR PDF hasil pindai vs PDF digital | Selesai — sudah ditangani Fathir |
  | Status keberlakuan dokumen | Selesai |
  | Ringkasan (Summary) | Selesai, sesuai kesepakatan tim |
  | Key Takeaways bertautan pasal | Selesai (Fathir) |
  | Lompat dari poin ke teks pasal (*pop-up*) | Selesai |
  | Topik / klausul utama | Selesai |
  | Waktu proses < 5 menit | Ikhwan: sudah di bawah 5 menit; Rafli: masih dicek ke Fathir |
  | Menyambungkan layar Analisa | Selesai |
  | Rumusan aturan klasifikasi (menggantikan / menambahkan, dst.) | Belum final — label mana yang dipakai belum disepakati |
  | *Toggle* Deterministik / AI | Sudah berjalan dan bisa didemokan, tetapi di papan belum dipindahkan |
  | Manajemen role per pengguna | Dipindah ke Fase 5 |

- **Status Fase 3:**
  - Klasifikasi harmonisasi masih *in progress* dan menunggu konfirmasi mitra.
  - Harmonisasi draft terhadap Knowledge Base sudah selesai, tinggal ditandai *Done*.
  - Penandaan valid / tidak relevan dan buka PDF sudah ada; tinggal diuji tim dan DPEA.

### Ikhwan — Frontend
- Menjawab poin UAT dari sisi tampilan:
  - **Sort berdasarkan kategori vs jenis regulasi:** fungsinya mirip dan cenderung redundan; akan dirundingkan apakah salah satunya dihapus.
  - **Pencarian "Waterfall":** seharusnya bisa; sejauh ini uji Hamdan menunjukkan pencarian aman. Penyebabnya belum dicek.
  - **Unggah rancangan peraturan:** belum ada penanganan untuk berkas yang tidak sesuai format, sehingga berkas acak tetap diproses. Penanganannya akan ditambahkan setelah dibahas dengan tim.
  - **Ringkasan eksekutif:** berkas acak memunculkan peringatan; akan diperbaiki.
  - **Penamaan dan mulai analisa** sudah otomatis setelah unggah.
  - **Layar naskah** seharusnya sudah bisa, lewat tombol untuk menampilkan naskah.
- **Analisa:** dokumen yang diuji Pak Faris dan Pak Andika tampaknya tidak terbaca sistem (tampilan naskahnya tidak semestinya). Saat demo, server analisa sempat error; setelah di-*refresh*, ringkasan bisa tampil lagi.
- **Fitur draft tanggapan** sudah dikerjakan di sisi frontend; kelanjutannya dijelaskan Rafli.

### Rafli — Backend
- Menjawab poin UAT:
  - **Pencarian:** vektor sudah bisa membaca sampai isi dokumen, tetapi pencarian di web saat ini masih berdasarkan judul. Kemungkinannya akan ditanyakan ke Fathir.
  - **Sinkron OneDrive dan folder lokal** berkaitan dengan scraper Fathir. Sebelumnya sudah berhasil diuji; kemungkinan terganggu karena pergantian server. Akan dikoordinasikan dengan Fathir setelah rapat dan dikabari di WhatsApp.
- **Fase 3 — Harmonisasi:**
  - Hasil analisa memakai temuan dari Summary dan Key Takeaways. Contohnya Pasal 24 berstatus konflik, dengan perbandingan teks pasal (kalau tidak ada pembanding, tidak ditampilkan).
  - PDF bisa dibuka lewat filter.
  - Setiap temuan bisa ditandai relevan atau tidak relevan, dengan catatan validasi.
  - Setelah semua temuan direview (contohnya 44 temuan), hasilnya bisa diekspor menjadi **draft catatan dinas**, dengan isian nomor, tanggal, tujuan, dan pengirim. Isinya per pasal: deskripsi, penilaian valid / tidak valid, dan ada / tidak ada tanggapan.
  - Template catatan dinas perlu direview OJK.
- **Draft tanggapan PoV (Fase 4):** tampilan dan keluarannya masih dicoba. Fathir sudah membuat contoh template, tetapi tim belum menyetujuinya.

### Fathir — Data / ML *(berhalangan; jawaban tertulis disampaikan Zaky)*
- Jawaban atas poin UAT 1.2 dan 1.3 dikirim pagi ini, mencakup pencarian di Knowledge Base dan pola alamat scraping.
- Menurut Ikhwan, *worker* scraper sempat *down* saat DPEA menguji, lalu sudah di-*restart* Fathir.

### Hamdan — Infra / QA *(berhalangan)*
- Diminta menjawab status bug API tanpa login paling lambat pukul 15.00 hari ini.

---

## 3. Feedback dari mitra

### Dari Pak Faris

**Untuk Zaky — peran PM dan cara melapor:**
- Salah satu tugas PM adalah menjembatani DPEA sebagai pengguna dengan tim teknis.
- Setelah jeda dua minggu, DPEA ingin tahu dulu posisi per hari ini: mana yang sesuai jadwal, terlambat, atau lebih cepat. Baru setelah itu memastikan masukan UAT — yang ditulis dengan bahasa DPEA — sudah dipahami tim.
- **Cara mengecek posisi:** filter papan berdasarkan *milestone* Fase 1, 2, dan 3, lalu lihat mana yang belum selesai dan perlu dijadwalkan ulang.
- **Sudah Desember**, jadi sepakati tanggal selesai lalu tarik mundur: fase mana yang belum selesai dan kapan diselesaikan.
- Item yang sudah berjalan ditandai selesai; yang masih *backlog* dipindah ke sprint berikutnya.
- **Disiplin fase:** idealnya fase 1 selesai dan diterima sebelum fase 2 dimulai. Kalau sebuah fase sudah selesai lalu tim maju lebih cepat ke fase berikutnya, tidak apa-apa, asal fase sebelumnya benar-benar selesai.
- Ke depan DPEA fokus pada yang belum siap. Sampaikan: berapa yang tertunda, seharusnya selesai di fase berapa, kenapa tertunda, dijadwalkan ulang ke kapan, dan alasannya.
- PM bukan atasan tim. Tugasnya membantu mengelola proyek — siapa mengerjakan apa dan kapan selesai — agar tim teknis fokus menyelesaikan sesuai rencana. PM boleh bertanya dan membantu mengisi, yang penting semuanya terlacak dan disampaikan di setiap rapat.
- **Pertanyaan teknis harus ditanyakan ke tim sendiri, bukan ke DPEA.** Contoh: apakah dokumen uji adalah PDF hasil pindai — DPEA hanya tahu skenario UAT, dan pengujian di luar skenario akan dicatat di log.

**Hasil UAT — cara membaca:**
- Penilaiannya **berhasil / tidak berhasil**, ditambah **catatan**. "Berhasil" berarti sudah jalan sesuai skenario, tetapi bisa tetap ada catatan yang perlu diklarifikasi.

**1.1 Dashboard — berhasil, dengan catatan:**
- Sort berdasarkan kategori dan jenis regulasi terlihat mirip.
- Kalau harus memilih, pakai **jenis regulasi** yang diurutkan berdasarkan **hierarki peraturan**, dari tertinggi ke terendah. Peraturan yang lebih tinggi dan masih berlaku menjadi rujukan; peraturan di bawahnya yang bertentangan otomatis mengikuti yang lebih tinggi.
- Sorting lain, misalnya berdasarkan jumlah peraturan di Knowledge Base, boleh saja asal relevan dengan kategori di dashboard.

**1.2 Pencarian Knowledge Base:**
- Kata "Waterfall" tidak ada di judul regulasi mana pun, tetapi ada di dalam isi peraturan. Hasil pencariannya kosong.
- Pertanyaannya: apakah pencarian hanya berdasarkan judul, atau mengindeks seluruh isi? Pencarian isi sangat berguna — misalnya ingin tahu pasal tertentu ada di mana tanpa hafal judul peraturannya.
- Secara logika, kalau PDF sudah di-OCR dan dipecah menjadi potongan, isinya sudah terindeks; kecepatannya bergantung pada algoritma. Konfirmasi ke Fathir.

**1.3 Sumber dan scraping:**
- Saat diuji, alamat yang dipakai `…/regulasi/default.aspx` tanpa `/*`. Padahal setiap peraturan di situs OJK punya URL berbeda (`…/regulasi/Pages/…`). Dengan alamat `default.aspx`, sedalam apa pun scraping tidak akan menemukan semuanya.
- Dengan `…/regulasi/*`, semua yang ada di belakangnya ikut terambil.
- Ada situs yang strukturnya bertingkat lurus, ada yang URL-nya berbeda dan mengarah ke tempat lain. Tidak harus dijawab sekarang, yang penting tim memahaminya.
- Scraping URL dan sinkron folder lokal belum jalan saat diuji.

**1.4 Unggah berkas ke Knowledge Base:**
- Prinsipnya, Knowledge Base harus berisi data bersih — hanya peraturan resmi. Peraturan hasil scraping dari situs repositori resmi sudah pasti sah, tetapi unggahan manual harus dijaga. Jangan sampai bon belanja atau invoice Shopee ikut masuk dan mencemari database.
- Draft peraturan baru seharusnya masuk lewat Analisa; Ingest hanya untuk peraturan.

**2.1–2.2 Unggah untuk Analisa — berhasil, dengan catatan:**
- Perlu pengecekan format yang disepakati. Kalau tidak sesuai, munculkan pesan — misalnya untuk gambar atau PDF kosong.
- Metadata harus terindeks otomatis, bukan input pengguna. Dari pengecekan DPEA, masih input pengguna.
- **Dokumen yang diunggah untuk Analisa tidak perlu masuk Knowledge Base.** Knowledge Base adalah *ground truth* yang sudah final; dokumen yang dicek cukup dipindai dan dibandingkan. Ikhwan mengecek saat rapat: hasil analisa ternyata otomatis masuk, dan akan diperbaiki.

**Pemeriksaan naskah dan PDF:**
- Panel naskah harus ditutup ke atas dulu sebelum bisa dibuka lagi. Ikhwan akan menambahkan *header* yang menempel dan tombol tutup untuk tampilan naskah.

**Analisa — penilaian valid / tidak relevan:**
- Minta Hamdan menyusun skenario pengujian yang detail khusus untuk alur ini. DPEA akan mengikuti alur baru tersebut.
- Dokumen lama (poin 2.7) sempat menampilkan "layanan analisa tidak tersedia"; dicoba ulang setelah server pulih.

**UAT berikutnya:**
- Jawab poin UAT yang belum dijawab atau belum dijelaskan.
- Pisahkan UAT per fase dalam tab tersendiri (1, 2, 3, 4) dengan skenario lengkap; DPEA akan mengisinya.
- Harmonisasi (Fase 3) dan PoV (Fase 4) dibahas bersama karena saling terkait, tetapi tab-nya tetap dipisah.

**Jadwal:**
- Laporan final masuk 24 Desember; kalender akademik selesai 23 Desember.
- **Target maksimal aplikasi 18 Desember.** Sisa minggu setelahnya untuk dokumentasi.

**Format rapat berikutnya:**
- Seperti hari ini, diawali *tracking*: posisi proyek, target akhir, kapan seharusnya "Go", dan fase mana yang belum selesai.
- Terlambat tidak apa-apa, asal jelas kendalanya, *workaround*-nya, dan target penyelesaiannya. Ini lebih penting daripada sekadar update.
- Setelah itu baru masuk ke klarifikasi dan progres per fase.
- PR hari ini dan skenario uji yang diperbarui dikirim ke grup WhatsApp.

---

## 4. Keputusan

1. Target akhir aplikasi **18 Desember 2026**; 19–24 Desember untuk dokumentasi dan laporan.
2. UAT dipisah per fase (tab 1–4) dengan skenario lengkap. UAT Fase 3 dan 4 dibahas bersama.
3. Manajemen role dan login dipindah ke Fase 5.
4. Item yang sudah berjalan ditandai *Done*; *backlog* dipindah ke sprint berikutnya.
5. Dokumen untuk Analisa tidak masuk Knowledge Base. Knowledge Base hanya berisi peraturan resmi.
6. Unggahan di Ingest dan Analisa wajib menolak berkas di luar format yang disepakati.
7. Metadata unggahan terindeks otomatis, bukan diisi pengguna.
8. Sort dashboard memakai jenis regulasi berurutan hierarki; sorting tambahan boleh asal relevan.
9. Setiap rapat dibuka dengan *tracking* posisi, kendala, *workaround*, dan target per fase.

---

## 5. Action item

### Zaky
- [ ] *Tracking* per fase: filter papan per *milestone* Fase 1–3, jadwalkan ulang item yang terbuka, dan perbarui statusnya bersama tiap anggota
- [ ] Pisahkan lembar UAT per fase (tab 1–4) dan lengkapi skenarionya bersama Hamdan
- [ ] Kirim daftar PR hari ini ke grup WhatsApp
- [ ] Konfirmasi ke PO apakah item *ground truth* (#87) boleh ditutup
- [ ] Putuskan pengganti VPS Hostinger
- [ ] Siapkan pembuka rapat berikutnya: posisi, target 18 Des, fase terlambat, kendala, *workaround*, target selesai

### Ikhwan
- [ ] Penolakan berkas tidak sesuai format (gambar, PDF kosong, berkas acak) di Ingest dan Analisa
- [ ] Pastikan unggahan Analisa tidak masuk Knowledge Base
- [ ] Pastikan metadata terisi otomatis
- [ ] Sort jenis regulasi berdasarkan hierarki; putuskan nasib sort kategori yang redundan
- [ ] *Header* menempel dan tombol tutup untuk panel naskah
- [ ] Perbaiki peringatan ringkasan eksekutif untuk berkas acak

### Rafli
- [ ] Konfirmasi ke Fathir: pencarian sampai isi dokumen
- [ ] Koordinasi dengan Fathir soal sinkron OneDrive dan folder lokal setelah rapat; kabari hasilnya di grup
- [ ] Siapkan template catatan dinas untuk direview OJK
- [ ] Sepakati keluaran draft tanggapan PoV bersama tim

### Fathir *(tidak hadir — disampaikan lewat Zaky)*
- [ ] Pencarian Knowledge Base sampai isi dokumen
- [ ] Pola alamat scraping (`/*`) dan stabilitas *worker* scraper
- [ ] Rumusan label klasifikasi harmonisasi
- [ ] Konfirmasi waktu proses Summary < 5 menit
- [ ] Finalisasi template draft tanggapan PoV bersama Rafli

### Hamdan *(tidak hadir — disampaikan lewat Zaky)*
- [ ] Jawab status bug API tanpa login (#113) — paling lambat 1 Des pukul 15.00
- [ ] Susun skenario uji detail untuk alur penilaian valid / tidak relevan
- [ ] Lengkapi tab UAT per fase bersama Zaky

### Mitra
- [ ] Pak Faris / Pak Andika: uji tab UAT per fase setelah diperbarui
- [ ] Pak Faris: review template catatan dinas
- [ ] Pak Faris: konfirmasi rumusan klasifikasi harmonisasi yang sedang ditunggu tim

---

## 6. Catatan dari sisi PM

- **Target 18 Des sangat sempit.** Tinggal 17 hari. MVP 2 dan 3 belum diterima PO, Fase 4 (PoV) baru mulai, dan Fase 5 belum disentuh. Ditambah aturan disiplin fase dari Pak Faris, tim perlu memilah sekarang apa yang wajib ada pada 18 Des dan apa yang bisa dilepas — jangan menunggu rapat berikutnya.
- **Pencarian isi dokumen kemungkinan bukan fitur baru.** Indeks full-text backend sudah mencakup isi teks dokumen (300 ribu karakter pertama, lewat `search_vector`). Kalau "Waterfall" tidak ketemu, cek dulu apakah teks dokumen di staging sudah terisi dan apakah layar memakai mode pencarian judul saja.
- **Scraping situs OJK sebenarnya punya adapter khusus.** Adapter `sharepoint_postback` menelusuri paging `default.aspx` dan mengindeks 1.577 regulasi pada benchmark 3 Okt. Kegagalan saat UAT lebih mungkin karena *worker* sedang *down* atau sumber terdaftar memakai adapter generik — bukan karena pola `/*`. Perlu dicek sebelum menjawab DPEA.
- **Unggahan Analisa masuk Knowledge Base adalah regresi.** Unggahan Analisa sudah memakai peran `draft_kajian` (US-15a) agar tidak menjadi pembanding. Kalau sekarang ikut masuk, ada perubahan yang merusak perilaku itu. QA perlu menambahkan uji regresi untuk kasus ini.
- **Papan proyek adalah bahan nilai, jadi jangan bergantung pada inisiatif anggota.** Usul: cek status singkat 10 menit setiap Senin, dipimpin PM, langsung memperbarui papan sebelum rapat Selasa.
- **Item *ground truth* (#87) tidak bisa dihapus diam-diam.** Item itu bagian dari kriteria penerimaan M1. Kalau dianggap tidak perlu, minta persetujuan PO dan catat alasannya.
- **Pak Faris menegaskan peran PM sebagai jembatan untuk ketiga kalinya** (Weekly #8, #9, dan #11). Masukan ini konsisten dan sebaiknya ditanggapi dengan perubahan cara kerja yang terlihat di rapat berikutnya.
