# Contoh Draft Tanggapan berbasis PoV — Unit Bisnis IT

*Tim Data/ML, 24 November 2026, diperbarui 11 Desember 2026, diperbarui 11 Desember 2026. Issue #77 (kelengkapan), #78 (narasi), #79 (pasal berdampak); kriteria US-54: draft tersusun untuk ≥ 3 draft peraturan uji.*

Keluaran di bawah **disusun otomatis (mode Deterministik, tanpa layanan AI)** dari teks draft, profil PoV `config/pov.yaml`, dan hasil harmonisasi. Statusnya **Draft**: analis wajib menelaah dan menyunting sebelum dikirim. Profil PoV dan template surat masih menunggu validasi pilot user (#29) dan contoh surat tanggapan resmi DPEA (#27).

**Validasi pilot user (M4):** `hero tanggapan lembar <doc_id…>` membuat lembar penilaian *buta* (semua pasal yang ditandai + sampel pasal tak ditandai); `hero tanggapan nilai <lembar…>` menghitung presisi/recall dan topik yang paling sering salah. Langkah di server: `RUNBOOK_SERVER_FASE3_4.md` §9.

**Susunan keluaran (11 Desember 2026):** Catatan Dinas: latar belakang → hal yang diatur → usulan tanggapan → persetujuan, lalu lampiran matriks (Batang Tubuh, Penjelasan, Tanggapan, Usulan Perubahan). Nilai khas satuan kerja diisi di `surat.local.yaml` (tidak di-commit). Di bawah ini tiap daftar dipotong pada 6 pasal; ekspor DOCX/PDF memuat semuanya.

Ulangi untuk draft mana pun: `hero tanggapan susun <doc_id|berkas.pdf> --md draft.md -o draft.json` atau `POST /tanggapan/{document_id}` di layanan analisa.

| Draft uji | Pasal | Berdampak (tinggi/sedang/rendah) | Wajib ditanggapi |
|---|---:|---|---:|
| Rancangan POJK Derivatif Keuangan (draft sungguhan di KB, bukan topik TI — kontrol) | 159 | 16 (1/12/3) | 14 |
| POJK 23/2025 perubahan atas POJK 27/2024 Aset Keuangan Digital (diperlakukan sebagai draft) | 53 | 43 (10/5/28) | 39 |
| POJK 38/POJK.03/2016 Manajemen Risiko TI Bank Umum (diperlakukan sebagai draft) | 44 | 38 (18/17/3) | 37 |
| POJK 57/POJK.04/2020 Urun Dana Berbasis TI (diperlakukan sebagai draft) | 92 | 20 (4/12/4) | 18 |

---

## Rancangan POJK Derivatif Keuangan (draft sungguhan di KB, bukan topik TI — kontrol)

**Yth.** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Usulan Tanggapan atas Peraturan Otoritas Jasa Keuangan tentang Derivatif Keuangan dengan Aset yang Mendasari berupa Efek  
**Tanggal** : (diisi manual)

Sehubungan dengan nota dinas [satuan kerja pengirim] nomor [nomor ND] tanggal [tanggal ND] hal Permintaan Tanggapan atas Peraturan Otoritas Jasa Keuangan tentang Derivatif Keuangan dengan Aset yang Mendasari berupa Efek, dapat kami sampaikan hal-hal sebagai berikut:

1. Melalui nota dinas dimaksud, [satuan kerja pengirim] menyampaikan Peraturan Otoritas Jasa Keuangan tentang Derivatif Keuangan dengan Aset yang Mendasari berupa Efek untuk mendapatkan tanggapan.

2. Adapun hal-hal yang diatur pada rancangan dimaksud adalah sebagai berikut:
   a. Ketentuan Umum
   b. Ruang Lingkup Pengaturan Dan Pengawasan
   c. Produk Derivatif Efek
   d. Pelaku Derivatif Efek
   e. Penyelenggara Infrastruktur Pasar
   f. Transaksi Derivatif Efek
   g. Perizinan
   h. Pelaporan
   i. Pengawasan
   j. Penerapan Pelindungan Konsumen,
   k. Mekanisme Pencabutan Persetujuan Produk Dan
   l. Ketentuan Peralihan
   m. Ketentuan Lain-Lain
   n. Ketentuan Penutup

3. Berdasarkan reviu yang telah dilakukan atas rancangan dimaksud, kami mengusulkan tanggapan sebagai berikut:
   a. Pada Pasal 9, Pasal 14, Pasal 15, Pasal 22, Pasal 28, Pasal 31, Pasal 65, Pasal 91 dan Pasal 119 diatur ketentuan terkait platform, basis data, kerahasiaan data. Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pada Pasal 92, Pasal 93 dan Pasal 95 diatur ketentuan terkait teknologi informasi. Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   c. Pada Pasal 100 disebutkan bahwa dalam hal Otoritas Jasa Keuangan telah menyediakan sistem elektronik, pemohon menyampaikan permohonan atau perubahan izin usaha Perusahaan Efek melalui sistem elektronik yang disediakan oleh Otoritas Jasa Keuangan. Substansinya hampir sama dengan Pasal 43 POJK Nomor 3 Tahun 2026 tentang Penyelenggaraan Kegiatan Usaha Perusahaan Efek yang Melakukan Kegiatan Usaha sebagai Penjamin Emisi Efek dan Perantara Pedagang Efek. Kami mengusulkan agar ketentuan ini cukup merujuk Pasal 43 POJK Nomor 3 Tahun 2026 tentang Penyelenggaraan Kegiatan Usaha Perusahaan Efek yang Melakukan Kegiatan Usaha sebagai Penjamin Emisi Efek dan Perantara Pedagang Efek untuk menghindari pengaturan ganda.
   d. Pada Pasal 102 ayat (3) disebutkan bahwa dalam hal sistem elektronik untuk pelaporan sebagaimana dimaksud pada ayat (2) belum tersedia, laporan wajib disampaikan secara langsung kepada Otoritas Jasa Keuangan atau melalui surat elektronik ke Otoritas Jasa Keuangan. Ketentuan tersebut berbeda dengan Pasal 16 POJK Nomor 8 Tahun 2022 tentang Pelaporan Perusahaan Efek yang Melakukan Kegiatan Usaha sebagai Penjamin Emisi Efek dan Perantara Pedagang Efek yang masih berlaku (ayat (3) ↔ ayat (2) — kebolehan menjadi kewajiban; ayat (4) ↔ ayat (3) — kebolehan menjadi kewajiban). Kami mengusulkan agar ketentuan ini diselaraskan dengan Pasal 16 POJK Nomor 8 Tahun 2022 tentang Pelaporan Perusahaan Efek yang Melakukan Kegiatan Usaha sebagai Penjamin Emisi Efek dan Perantara Pedagang Efek, atau hubungan keduanya dinyatakan secara tegas (mengubah atau mencabut) agar tidak terdapat dua ketentuan berbeda yang berlaku bersamaan.
   Detail tanggapan sebagaimana matriks terlampir.

4. Apabila Bapak/Ibu sependapat, terlampir kami sampaikan konsep Nota Dinas Bapak/Ibu untuk dapat ditandatangani.

**Lampiran — Matriks Tanggapan**

| Batang Tubuh | Penjelasan | Tanggapan | Usulan Perubahan |
| --- | --- | --- | --- |
| Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan: 1. Efek adalah surat berharga atau kontrak investasi baik dalam benptuk konvensional dan digital atau bentuk lain sesuai dengan perkembangan teknologi yang memberikan hak kepada pemiliknya untuk secara langsung maupun tidak langsung … | — | Pasal 1 memuat definisi istilah yang bersinggungan dengan lingkup Unit Bisnis IT, antara lain terkait sistem elektronik. | Kami mengusulkan agar definisi istilah tersebut diselaraskan dengan istilah yang sama dalam peraturan lain yang berlaku di bidang teknologi informasi. |
| Pasal 9: Penentuan referensi harga Underlying produk Derivatif Efek wajib mengacu pada sumber yang kredibel. (2) Sumber yang kredibel sebagaimana dimaksud pada ayat (1) antara lain: a. penyedia indeks utama; b. platform penyelenggara perdagangan; c. sarana pengelola informasi transaksi (trade repository); | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait platform. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 14: Perusahaan Efek yang melakukan kegiatan usaha sebagai Perantara Pedagang Efek dapat melakukan kegiatan sebagai PPE Derivatif Efek sesuai dengan ruang lingkup kegiatan usahanya sebagaimana dimaksud dalam Pasal 13 dengan memenuhi syarat sebagai berikut: | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 15: PPE Derivatif Efek wajib: a. menerapkan prinsip mengenal nasabah terhadap calon nasabah sesuai dengan ketentuan peraturan perundang-undangan di sektor pasar modal, keuangan derivatif, dan bursa karbon; b. melakukan edukasi dan sosialisasi atas setiap produk Derivatif Efek; | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini memerlukan sistem pelaporan atau pertukaran data elektronik, antara lain terkait pelaporan dan sistem elektronik pengawasan. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 22: Dalam menyelenggarakan kegiatan Derivatif Efek, PPE Derivatif Efek yang merupakan Perusahaan Efek wajib tunduk pada peraturan Otoritas Jasa Keuangan mengenai manajemen risiko, perilaku, dan pengendalian internal Perusahaan Efek. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 28: Penasihat Investasi Derivatif Efek yang menyelenggarakan kegiatan usaha sebagai expert advisor Derivatif Efek wajib memperoleh persetujuan kegiatan tambahan dari Otoritas Jasa Keuangan. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi, sistem informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| … 10 pasal lain | | | |

Demikian yang dapat kami sampaikan. Mohon persetujuan dan arahan Bapak/Ibu selanjutnya. Atas perhatian dan persetujuan Bapak/Ibu, kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 14 dari 14 pasal wajib belum ditanggapi: Pasal 9, Pasal 14, Pasal 15, Pasal 22, Pasal 28, Pasal 31, Pasal 65, Pasal 91, Pasal 92, Pasal 93, Pasal 95, Pasal 100, Pasal 102, Pasal 119. Pasal berdampak: 16 dari 159 (tinggi 1, sedang 12, rendah 3).

---

## POJK 23/2025 perubahan atas POJK 27/2024 Aset Keuangan Digital (diperlakukan sebagai draft)

**Yth.** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Usulan Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 23 Tahun 2025 tentang Perubahan atas Peraturan Otoritas Jasa Keuangan Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto  
**Tanggal** : (diisi manual)

Sehubungan dengan nota dinas [satuan kerja pengirim] nomor [nomor ND] tanggal [tanggal ND] hal Permintaan Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 23 Tahun 2025 tentang Perubahan atas Peraturan Otoritas Jasa Keuangan Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto, dapat kami sampaikan hal-hal sebagai berikut:

1. Melalui nota dinas dimaksud, [satuan kerja pengirim] menyampaikan Peraturan Otoritas Jasa Keuangan Nomor 23 Tahun 2025 tentang Perubahan atas Peraturan Otoritas Jasa Keuangan Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto untuk mendapatkan tanggapan.

2. Adapun hal-hal yang diatur pada rancangan dimaksud adalah sebagai berikut:
   a. Aktivitas Pendukung

3. Berdasarkan reviu yang telah dilakukan atas rancangan dimaksud, kami mengusulkan tanggapan sebagai berikut:
   a. Pada Pasal 4 ayat (1) disebutkan bahwa Aset Keuangan Digital yang diperdagangkan di Pasar Aset Keuangan Digital harus memenuhi kriteria: a. diterbitkan, disimpan, ditransfer, dan/atau diperdagangkan dengan: 1. menggunakan teknologi buku besar terdistribusi atau teknologi lainnya; atau 2.. Ketentuan ini menggantikan Pasal 4 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pada Pasal 9 ayat (1) disebutkan bahwa Bursa menetapkan Daftar Aset Keuangan Digital. Ketentuan ini menggantikan Pasal 9 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. Kami mengusulkan agar cakupan larangan ini dirumuskan secara jelas, termasuk pengecualian yang diperlukan bagi kebutuhan operasional sistem.
   c. Pada Pasal 10 ayat (1) disebutkan bahwa dalam menetapkan Daftar Aset Keuangan Digital sebagaimana dimaksud dalam Pasal 9 ayat (1), Bursa wajib melakukan analisis terhadap setiap Aset Keuangan Digital sebelum ditetapkan dalam Daftar Aset Keuangan Digital dengan memenuhi kriteria sebagaimana dimaksud dalam Pasal 4 ayat (1) dan Pasal 8 ayat …. Ketentuan ini menggantikan Pasal 10 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. Mengingat ketentuan ini menetapkan jangka waktu (1 hari), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   d. Pada Pasal 11 ayat (1) disebutkan bahwa Pedagang dapat menyampaikan usulan penambahan dan/atau penghapusan Aset Keuangan Digital dalam Daftar Aset Keuangan Digital kepada Bursa untuk ditetapkan dalam Daftar Aset Keuangan Digital. Ketentuan ini menggantikan Pasal 11 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   e. Pada Pasal 13 ayat (1) disebutkan bahwa Bursa wajib melakukan evaluasi atas Aset Keuangan Digital dalam Daftar Aset Keuangan Digital yang telah ditetapkan paling sedikit 1 (satu) kali dalam 3 (tiga) bulan dan sewaktu-waktu apabila diperlukan. Ketentuan ini menggantikan Pasal 13 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. Mengingat ketentuan ini menetapkan jangka waktu (5 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   f. Pada Pasal 14 ayat (1) disebutkan bahwa Otoritas Jasa Keuangan berwenang melakukan evaluasi atas Aset Keuangan Digital dalam Daftar Aset Keuangan Digital. Ketentuan ini menggantikan Pasal 5 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   g. … 32 butir pasal lain (lihat keluaran JSON).
   Detail tanggapan sebagaimana matriks terlampir.

4. Apabila Bapak/Ibu sependapat, terlampir kami sampaikan konsep Nota Dinas Bapak/Ibu untuk dapat ditandatangani.

**Lampiran — Matriks Tanggapan**

| Batang Tubuh | Penjelasan | Tanggapan | Usulan Perubahan |
| --- | --- | --- | --- |
| Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan: 1. Inovasi Teknologi Sektor Keuangan yang selanjutnya disingkat ITSK adalah inovasi berbasis teknologi yang berdampak pada produk, aktivitas, layanan, dan model bisnis dalam ekosistem keuangan digital. 2. | — | Pasal 1 memuat definisi istilah yang bersinggungan dengan lingkup Unit Bisnis IT, antara lain terkait inovasi teknologi, aset keuangan digital, aset kripto. | Kami mengusulkan agar definisi istilah tersebut diselaraskan dengan istilah yang sama dalam peraturan lain yang berlaku di bidang teknologi informasi. |
| Pasal 3A: Aset Keuangan Digital terdiri atas: a. Aset Kripto; dan b. Aset Keuangan Digital lainnya; (2) Aset Keuangan Digital lainnya sebagaimana dimaksud pada ayat (1) huruf b termasuk derivatif Aset Keuangan Digital. 3 | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital, aset kripto. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan. |
| Pasal 4: Aset Keuangan Digital yang diperdagangkan di Pasar Aset Keuangan Digital harus memenuhi kriteria: a. diterbitkan, disimpan, ditransfer, dan/atau diperdagangkan dengan: 1. menggunakan teknologi buku besar terdistribusi atau teknologi lainnya; atau 2. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit serta memerlukan sistem pelaporan atau pertukaran data elektronik, antara lain terkait aset keuangan digital, aset kripto. Ketentuan ini menggantikan Pasal 4 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 9: Bursa menetapkan Daftar Aset Keuangan Digital. (2) Daftar Aset Keuangan Digital sebagaimana dimaksud pada ayat (1) meliputi: a. daftar Aset Kripto; dan b. daftar Aset Keuangan Digital lainnya. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital, aset kripto. Ketentuan ini menggantikan Pasal 9 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. | Kami mengusulkan agar cakupan larangan ini dirumuskan secara jelas, termasuk pengecualian yang diperlukan bagi kebutuhan operasional sistem. |
| Pasal 10: Dalam menetapkan Daftar Aset Keuangan Digital sebagaimana dimaksud dalam Pasal 9 ayat (1), Bursa wajib melakukan analisis terhadap setiap Aset Keuangan Digital sebelum ditetapkan dalam Daftar Aset Keuangan Digital dengan memenuhi kriteria sebagaimana dimaksud dalam Pasal 4 ayat (1) dan Pasal 8 ayat … | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital. Ketentuan ini menggantikan Pasal 10 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. | Mengingat ketentuan ini menetapkan jangka waktu (1 hari), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan. |
| Pasal 11: Pedagang dapat menyampaikan usulan penambahan dan/atau penghapusan Aset Keuangan Digital dalam Daftar Aset Keuangan Digital kepada Bursa untuk ditetapkan dalam Daftar Aset Keuangan Digital. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital. Ketentuan ini menggantikan Pasal 11 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| … 37 pasal lain | | | |

Demikian yang dapat kami sampaikan. Mohon persetujuan dan arahan Bapak/Ibu selanjutnya. Atas perhatian dan persetujuan Bapak/Ibu, kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 39 dari 39 pasal wajib belum ditanggapi: Pasal 4, Pasal 9, Pasal 10, Pasal 11, Pasal 13, Pasal 14, Pasal 15, Pasal 16, Pasal 20, Pasal 22, Pasal 26, Pasal 26A, Pasal 28, Pasal 30, Pasal 34 …. Pasal berdampak: 43 dari 53 (tinggi 10, sedang 5, rendah 28).

---

## POJK 38/POJK.03/2016 Manajemen Risiko TI Bank Umum (diperlakukan sebagai draft)

**Yth.** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Usulan Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 38/POJK.03/2016 tentang Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi oleh Bank Umum  
**Tanggal** : (diisi manual)

Sehubungan dengan nota dinas [satuan kerja pengirim] nomor [nomor ND] tanggal [tanggal ND] hal Permintaan Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 38/POJK.03/2016 tentang Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi oleh Bank Umum, dapat kami sampaikan hal-hal sebagai berikut:

1. Melalui nota dinas dimaksud, [satuan kerja pengirim] menyampaikan Peraturan Otoritas Jasa Keuangan Nomor 38/POJK.03/2016 tentang Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi oleh Bank Umum untuk mendapatkan tanggapan.

2. Adapun hal-hal yang diatur pada rancangan dimaksud adalah sebagai berikut:
   a. Ketentuan Umum
   b. Ruang Lingkup Manajemen Risiko Teknologi Informasi
   c. Penerapan Manajemen Risiko Teknologi Informasi
   d. Penyelenggaraan Teknologi Informasi Oleh Bank Dan/Atau Pihak Penyedia Jasa Teknologi Informasi
   e. Layanan Perbankan Elektronik
   f. Pelaporan
   g. Lain-Lain
   h. Sanksi
   i. Ketentuan Peralihan
   j. Ketentuan Penutup

3. Berdasarkan reviu yang telah dilakukan atas rancangan dimaksud, kami mengusulkan tanggapan sebagai berikut:
   a. Pada Pasal 2, Pasal 3, Pasal 4, Pasal 7, Pasal 8, Pasal 9, Pasal 10, Pasal 11, Pasal 12, Pasal 13, Pasal 15, Pasal 16, Pasal 17, Pasal 18, Pasal 19, Pasal 21, Pasal 22, Pasal 23, Pasal 25, Pasal 27, Pasal 28, Pasal 29, Pasal 35 dan Pasal 41 diatur ketentuan terkait sistem elektronik, teknologi informasi, rencana pemulihan bencana, pusat data, pusat pemulihan bencana. Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pada Pasal 5, Pasal 6, Pasal 26, Pasal 34 dan Pasal 42 diatur ketentuan terkait teknologi informasi, ketersediaan sistem, penyedia jasa teknologi. Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   c. Pada Pasal 20 ayat (3) disebutkan bahwa dalam hal penyelenggaraan Teknologi Informasi Bank dilakukan oleh pihak penyedia jasa Teknologi Informasi sebagaimana dimaksud pada ayat (2), Bank wajib: a. bertanggung jawab atas penerapan manajemen risiko; b. memiliki satuan kerja Teknologi Informasi;. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (3 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   d. Pada Pasal 24 ayat (1) disebutkan bahwa Bank wajib memuat rencana penggunaan pihak penyedia jasa Teknologi Informasi dalam penyelenggaraan Pusat Data, Pusat Pemulihan Bencana, dan/atau Pemrosesan Transaksi Berbasis Teknologi Informasi dalam Rencana Strategis Teknologi Informasi dan rencana bisnis Bank. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (2 bulan, 3 bulan, 1 bulan), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   e. Pada Pasal 30 ayat (7) disebutkan bahwa Bank wajib melaporkan hasil audit Teknologi Informasi paling lambat 2 (dua) bulan setelah audit selesai dilakukan. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (1 bulan, 2 bulan), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   f. Pada Pasal 31 ayat (1) disebutkan bahwa Bank wajib melaporkan kejadian kritis, penyalahgunaan, dan/atau kejahatan dalam penyelenggaraaan Teknologi Informasi yang dapat dan/atau telah mengakibatkan kerugian keuangan yang signifikan dan/atau mengganggu kelancaran operasional Bank. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (7 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   g. … 4 butir pasal lain (lihat keluaran JSON).
   h. Rancangan merujuk UU 25 1992 yang telah dicabut; kami mengusulkan rujukan disesuaikan dengan peraturan penggantinya.
   Detail tanggapan sebagaimana matriks terlampir.

4. Apabila Bapak/Ibu sependapat, terlampir kami sampaikan konsep Nota Dinas Bapak/Ibu untuk dapat ditandatangani.

**Lampiran — Matriks Tanggapan**

| Batang Tubuh | Penjelasan | Tanggapan | Usulan Perubahan |
| --- | --- | --- | --- |
| Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan: 1. Bank adalah Bank Umum sebagaimana dimaksud dalam Undang-Undang Nomor 7 Tahun 1992 tentang Perbankan sebagaimana telah diubah dengan Undang-Undang Nomor 10 Tahun 1998, termasuk kantor cabang dari bank yang berkedudukan di luar … | — | Pasal 1 memuat definisi istilah yang bersinggungan dengan lingkup Unit Bisnis IT, antara lain terkait teknologi informasi, sistem elektronik, perangkat keras, perangkat lunak, aplikasi. | Kami mengusulkan agar definisi istilah tersebut diselaraskan dengan istilah yang sama dalam peraturan lain yang berlaku di bidang teknologi informasi. |
| Pasal 2: Bank wajib menerapkan manajemen risiko secara efektif dalam penggunaan Teknologi Informasi. (2) Penerapan manajemen risiko sebagaimana dimaksud pada ayat (1) paling sedikit mencakup: a. pengawasan aktif Direksi dan Dewan Komisaris; | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini selaras dengan dan melengkapi Pasal 11 POJK Nomor 9 Tahun 2016 tentang Prinsip Kehati-hatian bagi Bank Umum yang Melakukan Penyerahan Sebagian Pelaksanaan Pekerjaan. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 3: Penerapan manajemen risiko dalam penggunaan Teknologi Informasi oleh Bank sebagaimana dimaksud dalam Pasal 2 wajib disesuaikan dengan tujuan, kebijakan usaha, ukuran dan kompleksitas usaha Bank | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 4: Bank wajib menetapkan wewenang dan tanggung jawab yang jelas dari Direksi, Dewan Komisaris, dan pejabat pada setiap jenjang jabatan yang terkait dengan penggunaan Teknologi Informasi | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 5: Wewenang dan tanggung jawab Direksi sebagaimana dimaksud dalam Pasal 4 paling sedikit mencakup: a. menetapkan Rencana Strategis Teknologi Informasi dan kebijakan Bank terkait penggunaan Teknologi Informasi; | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi serta menyangkut ketersediaan layanan dan kesiapan pemulihan sistem, antara lain terkait teknologi informasi, ketersediaan sistem. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan. |
| Pasal 6: Wewenang dan tanggung jawab Dewan Komisaris sebagaimana dimaksud dalam Pasal 4 paling sedikit mencakup: a. mengevaluasi, mengarahkan, dan memantau Rencana Strategis Teknologi Informasi dan kebijakan Bank terkait penggunaan Teknologi Informasi; | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan. |
| … 32 pasal lain | | | |

Demikian yang dapat kami sampaikan. Mohon persetujuan dan arahan Bapak/Ibu selanjutnya. Atas perhatian dan persetujuan Bapak/Ibu, kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 37 dari 37 pasal wajib belum ditanggapi: Pasal 2, Pasal 3, Pasal 4, Pasal 5, Pasal 6, Pasal 7, Pasal 8, Pasal 9, Pasal 10, Pasal 11, Pasal 12, Pasal 13, Pasal 15, Pasal 16, Pasal 17 …. Pasal berdampak: 38 dari 44 (tinggi 18, sedang 17, rendah 3).

---

## POJK 57/POJK.04/2020 Urun Dana Berbasis TI (diperlakukan sebagai draft)

**Yth.** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Usulan Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 57/POJK.04/2020 tentang Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi  
**Tanggal** : (diisi manual)

Sehubungan dengan nota dinas [satuan kerja pengirim] nomor [nomor ND] tanggal [tanggal ND] hal Permintaan Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 57/POJK.04/2020 tentang Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi, dapat kami sampaikan hal-hal sebagai berikut:

1. Melalui nota dinas dimaksud, [satuan kerja pengirim] menyampaikan Peraturan Otoritas Jasa Keuangan Nomor 57/POJK.04/2020 tentang Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi untuk mendapatkan tanggapan.

2. Adapun hal-hal yang diatur pada rancangan dimaksud adalah sebagai berikut:
   a. Ketentuan Umum
   b. Penyelenggara Layanan Urun Dana
   c. Layanan Urun Dana
   d. Pengguna Jasa Layanan Urun Dana
   e. Perjanjian Layanan Urun Dana
   f. Mitigasi Risiko
   g. Tata Kelola Sistem Teknologi Informasi Penyelenggaraan Layanan Urun Dana
   h. Edukasi Dan Perlindungan Pengguna Layanan Urun Dana
   i. Prinsip Mengenal Nasabah
   j. Ketentuan Lain-Lain
   k. Sanksi Administratif
   l. Ketentuan Peralihan
   m. Ketentuan Penutup

3. Berdasarkan reviu yang telah dilakukan atas rancangan dimaksud, kami mengusulkan tanggapan sebagai berikut:
   a. Pada Pasal 6, Pasal 12, Pasal 24, Pasal 64, Pasal 67, Pasal 68, Pasal 69, Pasal 70 dan Pasal 71 diatur ketentuan terkait sistem elektronik, teknologi informasi, data pribadi, kerahasiaan data, pusat data. Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pada Pasal 7 dan Pasal 65 diatur ketentuan terkait sistem elektronik, tanda tangan elektronik. Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   c. Pada Pasal 13 ayat (1) disebutkan bahwa Permohonan perizinan Penyelenggara sebagaimana dimaksud dalam Pasal disampaikan oleh Penyelenggara kepada Kepala Eksekutif Pengawas Pasar Modal sesuai dengan format Permohonan Perizinan Penyelenggara tercantum dalam Lampiran yang merupakan bagian tidak terpisahkan dari Peraturan Otoritas Jasa …. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (90 hari, 20 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   d. Pada Pasal 16 ayat (1) disebutkan bahwa Penyelenggara wajib: a. melaksanakan penelaahan terhadap Penerbit, paling sedikit: 1. pendirian badan hukum atau dokumen yang membuktikan keabsahan pendirian badan usaha; 2. organ atau pengurus badan hukum atau badan usaha; 3. aspek hukum permodalan; 4. batasan Penerbit; 5.. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (2 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   e. Pada Pasal 20 ayat (1) disebutkan bahwa dalam hal Penyelenggara melakukan perubahan Sistem Elektronik untuk pengembangan, Penyelenggara wajib menyampaikan laporan kepada Otoritas Jasa Keuangan paling lambat 10 (sepuluh) hari kerja sebelum perubahan tersebut. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. Mengingat ketentuan ini menetapkan jangka waktu (10 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   f. Pada Pasal 21 dan Pasal 81 diatur ketentuan terkait teknologi informasi. Kami mengusulkan agar cakupan larangan ini dirumuskan secara jelas, termasuk pengecualian yang diperlukan bagi kebutuhan operasional sistem.
   g. … 2 butir pasal lain (lihat keluaran JSON).
   Detail tanggapan sebagaimana matriks terlampir.

4. Apabila Bapak/Ibu sependapat, terlampir kami sampaikan konsep Nota Dinas Bapak/Ibu untuk dapat ditandatangani.

**Lampiran — Matriks Tanggapan**

| Batang Tubuh | Penjelasan | Tanggapan | Usulan Perubahan |
| --- | --- | --- | --- |
| Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan: 1. Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi yang selanjutnya disebut Layanan Urun Dana adalah penyelenggaraan layanan penawaran efek yang dilakukan oleh penerbit untuk menjual efek secara langsung kepada … | — | Pasal 1 memuat definisi istilah yang bersinggungan dengan lingkup Unit Bisnis IT, antara lain terkait teknologi informasi, sistem elektronik, jaringan. | Kami mengusulkan agar definisi istilah tersebut diselaraskan dengan istilah yang sama dalam peraturan lain yang berlaku di bidang teknologi informasi. |
| Pasal 6: Penyelenggara sebagaimana dimaksud dalam Pasal 5 harus terdaftar sebagai Penyelenggara Sistem Elektronik pada kementerian yang menyelenggarakan urusan pemerintahan di bidang komunikasi dan informatika | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem elektronik. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 7: Dalam melaksanakan kegiatan sebagai Penyelenggara, Penyelenggara dapat bekerja sama dengan penyelenggara layanan jasa keuangan berbasis Teknologi Informasi | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan. |
| Pasal 12: Penyelenggara wajib memiliki: a. sumber daya manusia yang memiliki keahlian dan/atau latar belakang di bidang Teknologi Informasi; dan b. sumber daya manusia yang memiliki keahlian untuk melakukan penelaahan terhadap Penerbit. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten. |
| Pasal 13: Permohonan perizinan Penyelenggara sebagaimana dimaksud dalam Pasal disampaikan oleh Penyelenggara kepada Kepala Eksekutif Pengawas Pasar Modal sesuai dengan format Permohonan Perizinan Penyelenggara tercantum dalam Lampiran yang merupakan bagian tidak terpisahkan dari Peraturan Otoritas Jasa … | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem elektronik, teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Mengingat ketentuan ini menetapkan jangka waktu (90 hari, 20 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan. |
| Pasal 14: Penyampaian permohonan perizinan Penyelenggara kepada Otoritas Jasa Keuangan sebagaimana dimaksud dalam Pasal 13 dapat dilakukan secara elektronik melalui sistem perizinan Otoritas Jasa Keuangan. | — | Dari sudut pandang Unit Bisnis IT, ketentuan ini memerlukan sistem pelaporan atau pertukaran data elektronik, antara lain terkait pelaporan dan sistem elektronik pengawasan. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. | Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan. |
| … 14 pasal lain | | | |

Demikian yang dapat kami sampaikan. Mohon persetujuan dan arahan Bapak/Ibu selanjutnya. Atas perhatian dan persetujuan Bapak/Ibu, kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 18 dari 18 pasal wajib belum ditanggapi: Pasal 6, Pasal 7, Pasal 12, Pasal 13, Pasal 16, Pasal 20, Pasal 21, Pasal 24, Pasal 64, Pasal 65, Pasal 67, Pasal 68, Pasal 69, Pasal 70, Pasal 71 …. Pasal berdampak: 20 dari 92 (tinggi 4, sedang 12, rendah 4).
