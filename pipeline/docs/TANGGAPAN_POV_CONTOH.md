# Contoh Draft Tanggapan berbasis PoV — Unit Bisnis IT

*Tim Data/ML, 24 November 2026. Issue #77 (kelengkapan), #78 (narasi), #79 (pasal berdampak); kriteria US-54: draft tersusun untuk ≥ 3 draft peraturan uji.*

Keluaran di bawah **disusun otomatis (mode Deterministik, tanpa layanan AI)** dari teks draft, profil PoV `config/pov.yaml`, dan hasil harmonisasi. Statusnya **Draft**: analis wajib menelaah dan menyunting sebelum dikirim. Profil PoV dan template surat masih menunggu validasi pilot user (#29) dan contoh surat tanggapan resmi DPEA (#27).

**Validasi pilot user (M4):** `hero tanggapan lembar <doc_id…>` membuat lembar penilaian *buta* (semua pasal yang ditandai + sampel pasal tak ditandai); `hero tanggapan nilai <lembar…>` menghitung presisi/recall dan topik yang paling sering salah. Langkah di server: `RUNBOOK_SERVER_FASE3_4.md` §9.

**Susunan keluaran (pembaruan 11 Desember 2026).** Atas permintaan mitra, draft tanggapan kini disusun sebagai **kop → Pembahasan → Usulan Tanggapan → lampiran matriks per pasal**: pembahasan pasal dan usulan tanggapannya dipisah menjadi dua butir, dan rincian per pasal (pembahasan, temuan harmonisasi, usulan) ikut sebagai halaman lampiran berbentuk tabel pada ekspor DOCX/PDF. Contoh di bawah dibuat sebelum perubahan itu, sehingga masih memakai butir "Latar Belakang" dan "Pokok Tanggapan"; isi narasi dan usulan per pasal tidak berubah.

Ulangi untuk draft mana pun: `hero tanggapan susun <doc_id|berkas.pdf> --md draft.md -o draft.json` atau `POST /tanggapan/{document_id}` di layanan analisa.

| Draft uji | Pasal | Berdampak (tinggi/sedang/rendah) | Wajib ditanggapi | Waktu |
|---|---:|---|---:|---:|
| Rancangan POJK Derivatif Keuangan (draft sungguhan di KB, bukan topik TI — kontrol) | 159 | 16 (1/12/3) | 14 | 1.5 dtk |
| POJK 23/2025 perubahan atas POJK 27/2024 Aset Keuangan Digital (diperlakukan sebagai draft) | 53 | 43 (10/5/28) | 38 | 0.1 dtk |
| POJK 38/POJK.03/2016 Manajemen Risiko TI Bank Umum (diperlakukan sebagai draft) | 44 | 38 (18/17/3) | 37 | 0.8 dtk |
| POJK 57/POJK.04/2020 Urun Dana Berbasis TI (diperlakukan sebagai draft) | 92 | 20 (4/12/4) | 18 | 0.8 dtk |

---

## Rancangan POJK Derivatif Keuangan (draft sungguhan di KB, bukan topik TI — kontrol)

**Kepada** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Tanggapan atas Peraturan Otoritas Jasa Keuangan tentang Derivatif Keuangan dengan Aset yang Mendasari berupa Efek  
**Tanggal** : (diisi manual)

Sehubungan dengan permintaan tanggapan atas Peraturan Otoritas Jasa Keuangan tentang Derivatif Keuangan dengan Aset yang Mendasari berupa Efek, bersama ini kami sampaikan tanggapan dari sudut pandang Unit Bisnis IT sebagai berikut:

1. **Latar Belakang**  
   Draft mengatur tentang Derivatif Keuangan dengan Aset yang Mendasari berupa Efek dan terdiri atas 159 pasal yang terbaca. Penelaahan difokuskan pada pasal yang berdampak pada tugas Unit Bisnis IT, yaitu menyusun kebijakan, mengawasi, dan menilai penerapan teknologi informasi, keamanan siber, pelindungan data, serta layanan keuangan digital di sektor jasa keuangan.

2. **Pokok Tanggapan**  
   Berdasarkan penelaahan dari sudut pandang Unit Bisnis IT, terdapat 14 pasal yang perlu mendapat tanggapan, yaitu:
   a. Pasal 9 ayat (2) mengatur bahwa Sumber yang kredibel sebagaimana dimaksud pada ayat (1) antara lain: a. penyedia indeks utama; b. platform penyelenggara perdagangan; c. sarana pengelola informasi transaksi (trade repository); dan/atau d. lembaga penilaian harga Efek. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait platform. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pasal 14 ayat (2) mengatur bahwa Pihak yang melakukan kegiatan sebagai Pedagang Derivatif Efek harus memenuhi persyaratan: a. memenuhi ketentuan permodalan yang berlaku bagi Perusahaan Efek yang melakukan kegiatan usaha sebagai Perantara Pedagang Efek yang merupakan PEKU 3; b. memenuhi …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   c. Pasal 15 ayat (1) mengatur bahwa PPE Derivatif Efek wajib: a. menerapkan prinsip mengenal nasabah terhadap calon nasabah sesuai dengan ketentuan peraturan perundang-undangan di sektor pasar modal, keuangan derivatif, dan bursa karbon; b. melakukan edukasi dan sosialisasi atas setiap produk …. Dari sudut pandang Unit Bisnis IT, ketentuan ini memerlukan sistem pelaporan atau pertukaran data elektronik, antara lain terkait melalui sistem. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   d. Pasal 22 ayat (2) mengatur bahwa PPE Derivatif Efek yang merupakan Pedagang Derivatif Efek atau Pialang Derivatif Efek wajib menerapkan manajemen risiko secara efektif paling sedikit mencakup: a. pengawasan aktif direksi dan dewan komisaris; b. kecukupan kebijakan dan prosedur manajemen …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem informasi. Ketentuan ini selaras dengan dan melengkapi Pasal 5 POJK Nomor 12 Tahun 2025 tentang Penerapan Manajemen Risiko dan Penilaian Tingkat Kesehatan Manajer Investasi. *(temuan harmonisasi: Selaras / Melengkapi)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   e. Pasal 28 ayat (2) mengatur bahwa Penasihat Investasi Derivatif Efek yang menyelenggarakan yang menyelenggarakan kegiatan usaha sebagai expert advisor Derivatif Efek harus memenuhi persyaratan: a. memiliki fungsi teknologi informasi beserta penanggung jawab yang memiliki keahlian di bidang …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi, sistem informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   f. Pasal 31 ayat (2) mengatur bahwa Penasihat Derivatif Efek sebagaimana dimaksud dalam Pasal 12 huruf b angka 2 wajib menerapkan manajemen risiko secara efektif paling sedikit mencakup: a. pengawasan aktif direksi dan dewan komisaris; b. kecukupan kebijakan dan prosedur manajemen risiko serta …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem informasi. Ketentuan ini selaras dengan dan melengkapi Pasal 5 POJK Nomor 12 Tahun 2025 tentang Penerapan Manajemen Risiko dan Penilaian Tingkat Kesehatan Manajer Investasi. *(temuan harmonisasi: Selaras / Melengkapi)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   … 8 pasal lain (lihat keluaran JSON).

Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 14 dari 14 pasal wajib belum ditanggapi: Pasal 9, Pasal 14, Pasal 15, Pasal 22, Pasal 28, Pasal 31, Pasal 65, Pasal 91, Pasal 92, Pasal 93, Pasal 95, Pasal 100, Pasal 102, Pasal 119. Pasal berdampak: 16 dari 159 (tinggi 1, sedang 12, rendah 3).

---

## POJK 23/2025 perubahan atas POJK 27/2024 Aset Keuangan Digital (diperlakukan sebagai draft)

**Kepada** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 23 Tahun 2025 tentang Perubahan atas Peraturan Otoritas Jasa Keuangan Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto  
**Tanggal** : (diisi manual)

Sehubungan dengan permintaan tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 23 Tahun 2025 tentang Perubahan atas Peraturan Otoritas Jasa Keuangan Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto, bersama ini kami sampaikan tanggapan dari sudut pandang Unit Bisnis IT sebagai berikut:

1. **Latar Belakang**  
   Draft mengatur tentang Perubahan atas Peraturan Otoritas Jasa Keuangan Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto dan terdiri atas 53 pasal yang terbaca. Penelaahan difokuskan pada pasal yang berdampak pada tugas Unit Bisnis IT, yaitu menyusun kebijakan, mengawasi, dan menilai penerapan teknologi informasi, keamanan siber, pelindungan data, serta layanan keuangan digital di sektor jasa keuangan.

2. **Pokok Tanggapan**  
   Berdasarkan penelaahan dari sudut pandang Unit Bisnis IT, terdapat 38 pasal yang perlu mendapat tanggapan, yaitu:
   a. Pasal 4 ayat (1) mengatur bahwa Aset Keuangan Digital yang diperdagangkan di Pasar Aset Keuangan Digital harus memenuhi kriteria: a. diterbitkan, disimpan, ditransfer, dan/atau diperdagangkan dengan: 1. menggunakan teknologi buku besar terdistribusi atau teknologi lainnya; atau 2. mengacu …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit serta memerlukan sistem pelaporan atau pertukaran data elektronik, antara lain terkait aset keuangan digital, aset kripto, secara elektronik. Ketentuan ini selaras dengan dan melengkapi Pasal 4 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. *(temuan harmonisasi: Selaras / Melengkapi)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pasal 9 ayat (1) mengatur bahwa Bursa menetapkan Daftar Aset Keuangan Digital. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital, aset kripto. Ketentuan ini selaras dengan dan melengkapi Pasal 9 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. *(temuan harmonisasi: Selaras / Melengkapi)* Kami mengusulkan agar cakupan larangan ini dirumuskan secara jelas, termasuk pengecualian yang diperlukan bagi kebutuhan operasional sistem.
   c. Pasal 10 ayat (1) mengatur bahwa dalam menetapkan Daftar Aset Keuangan Digital sebagaimana dimaksud dalam Pasal 9 ayat (1), Bursa wajib melakukan analisis terhadap setiap Aset Keuangan Digital sebelum ditetapkan dalam Daftar Aset Keuangan Digital dengan memenuhi kriteria sebagaimana dimaksud …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital. Ketentuan ini selaras dengan dan melengkapi Pasal 10 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. *(temuan harmonisasi: Selaras / Melengkapi)* Mengingat ketentuan ini menetapkan jangka waktu (1 hari), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   d. Pasal 11 ayat (1) mengatur bahwa Pedagang dapat menyampaikan usulan penambahan dan/atau penghapusan Aset Keuangan Digital dalam Daftar Aset Keuangan Digital kepada Bursa untuk ditetapkan dalam Daftar Aset Keuangan Digital. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital. Ketentuan ini menggantikan Pasal 11 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. *(temuan harmonisasi: Menggantikan)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   e. Pasal 13 ayat (1) mengatur bahwa Bursa wajib melakukan evaluasi atas Aset Keuangan Digital dalam Daftar Aset Keuangan Digital yang telah ditetapkan paling sedikit 1 (satu) kali dalam 3 (tiga) bulan dan sewaktu-waktu apabila diperlukan. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital. Ketentuan ini selaras dengan dan melengkapi Pasal 13 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. *(temuan harmonisasi: Selaras / Melengkapi)* Mengingat ketentuan ini menetapkan jangka waktu (5 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   f. Pasal 15 ayat (1) mengatur bahwa Pedagang wajib menghentikan perdagangan Aset Keuangan Digital tertentu yang: a. dihapus dari Daftar Aset Keuangan Digital sebagaimana dimaksud dalam Pasal 13 ayat (5); atau b. diperintahkan untuk dihentikan perdagangannya oleh Otoritas Jasa Keuangan …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur layanan atau inovasi keuangan digital yang menjadi perhatian unit, antara lain terkait aset keuangan digital. Ketentuan ini selaras dengan dan melengkapi Pasal 6 POJK Nomor 27 Tahun 2024 tentang Penyelenggaraan Perdagangan Aset Keuangan Digital termasuk Aset Kripto. *(temuan harmonisasi: Selaras / Melengkapi)* Mengingat ketentuan ini menetapkan jangka waktu (3 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   … 32 pasal lain (lihat keluaran JSON).

Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 38 dari 38 pasal wajib belum ditanggapi: Pasal 4, Pasal 9, Pasal 10, Pasal 11, Pasal 13, Pasal 15, Pasal 16, Pasal 20, Pasal 22, Pasal 26, Pasal 26A, Pasal 28, Pasal 30, Pasal 34, Pasal 34A …. Pasal berdampak: 43 dari 53 (tinggi 10, sedang 5, rendah 28).

---

## POJK 38/POJK.03/2016 Manajemen Risiko TI Bank Umum (diperlakukan sebagai draft)

**Kepada** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 38/POJK.03/2016 tentang Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi oleh Bank Umum  
**Tanggal** : (diisi manual)

Sehubungan dengan permintaan tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 38/POJK.03/2016 tentang Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi oleh Bank Umum, bersama ini kami sampaikan tanggapan dari sudut pandang Unit Bisnis IT sebagai berikut:

1. **Latar Belakang**  
   Draft mengatur tentang Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi oleh Bank Umum dan terdiri atas 44 pasal yang terbaca. Penelaahan difokuskan pada pasal yang berdampak pada tugas Unit Bisnis IT, yaitu menyusun kebijakan, mengawasi, dan menilai penerapan teknologi informasi, keamanan siber, pelindungan data, serta layanan keuangan digital di sektor jasa keuangan.

2. **Pokok Tanggapan**  
   Berdasarkan penelaahan dari sudut pandang Unit Bisnis IT, terdapat 37 pasal yang perlu mendapat tanggapan, yaitu:
   a. Pasal 2 ayat (1) mengatur bahwa Bank wajib menerapkan manajemen risiko secara efektif dalam penggunaan Teknologi Informasi. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini menggantikan Pasal 11 POJK Nomor 9 Tahun 2016 tentang Prinsip Kehati-hatian bagi Bank Umum yang Melakukan Penyerahan Sebagian Pelaksanaan Pekerjaan. *(temuan harmonisasi: Menggantikan)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pasal 3 mengatur bahwa Penerapan manajemen risiko dalam penggunaan Teknologi Informasi oleh Bank sebagaimana dimaksud dalam Pasal 2 wajib disesuaikan dengan tujuan, kebijakan usaha, ukuran dan kompleksitas usaha Bank. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini menggantikan Pasal 50 POJK Nomor 30 Tahun 2014 tentang Tata Kelola Perusahaan yang Baik bagi Perusahaan Pembiayaan. *(temuan harmonisasi: Menggantikan)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   c. Pasal 4 mengatur bahwa Bank wajib menetapkan wewenang dan tanggung jawab yang jelas dari Direksi, Dewan Komisaris, dan pejabat pada setiap jenjang jabatan yang terkait dengan penggunaan Teknologi Informasi. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   d. Pasal 5 mengatur bahwa Wewenang dan tanggung jawab Direksi sebagaimana dimaksud dalam Pasal 4 paling sedikit mencakup: a. menetapkan Rencana Strategis Teknologi Informasi dan kebijakan Bank terkait penggunaan Teknologi Informasi; b. menetapkan kebijakan, standar, dan prosedur …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi serta menyangkut ketersediaan layanan dan kesiapan pemulihan sistem, antara lain terkait teknologi informasi, ketersediaan sistem. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   e. Pasal 6 mengatur bahwa Wewenang dan tanggung jawab Dewan Komisaris sebagaimana dimaksud dalam Pasal 4 paling sedikit mencakup: a. mengevaluasi, mengarahkan, dan memantau Rencana Strategis Teknologi Informasi dan kebijakan Bank terkait penggunaan Teknologi Informasi; dan b. …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   f. Pasal 7 ayat (1) mengatur bahwa Bank wajib memiliki komite pengarah Teknologi Informasi (Information Technology steering committe). Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi, sistem informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   … 31 pasal lain (lihat keluaran JSON).

3. **Hal Lain**  
   Draft merujuk UU 25 1992 yang telah dicabut; kami mengusulkan rujukan disesuaikan dengan peraturan penggantinya.

Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 37 dari 37 pasal wajib belum ditanggapi: Pasal 2, Pasal 3, Pasal 4, Pasal 5, Pasal 6, Pasal 7, Pasal 8, Pasal 9, Pasal 10, Pasal 11, Pasal 12, Pasal 13, Pasal 15, Pasal 16, Pasal 17 …. Pasal berdampak: 38 dari 44 (tinggi 18, sedang 17, rendah 3).

---

## POJK 57/POJK.04/2020 Urun Dana Berbasis TI (diperlakukan sebagai draft)

**Kepada** : Kepala Departemen  
**Dari** : Analis Eksekutif  
**Hal** : Tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 57/POJK.04/2020 tentang Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi  
**Tanggal** : (diisi manual)

Sehubungan dengan permintaan tanggapan atas Peraturan Otoritas Jasa Keuangan Nomor 57/POJK.04/2020 tentang Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi, bersama ini kami sampaikan tanggapan dari sudut pandang Unit Bisnis IT sebagai berikut:

1. **Latar Belakang**  
   Draft mengatur tentang Penawaran Efek melalui Layanan Urun Dana Berbasis Teknologi Informasi dan terdiri atas 92 pasal yang terbaca. Penelaahan difokuskan pada pasal yang berdampak pada tugas Unit Bisnis IT, yaitu menyusun kebijakan, mengawasi, dan menilai penerapan teknologi informasi, keamanan siber, pelindungan data, serta layanan keuangan digital di sektor jasa keuangan.

2. **Pokok Tanggapan**  
   Berdasarkan penelaahan dari sudut pandang Unit Bisnis IT, terdapat 18 pasal yang perlu mendapat tanggapan, yaitu:
   a. Pasal 6 mengatur bahwa Penyelenggara sebagaimana dimaksud dalam Pasal 5 harus terdaftar sebagai Penyelenggara Sistem Elektronik pada kementerian yang menyelenggarakan urusan pemerintahan di bidang komunikasi dan informatika. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem elektronik. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   b. Pasal 7 mengatur bahwa dalam melaksanakan kegiatan sebagai Penyelenggara, Penyelenggara dapat bekerja sama dengan penyelenggara layanan jasa keuangan berbasis Teknologi Informasi. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Pada prinsipnya kami dapat memahami ketentuan ini; penerapannya perlu menjadi perhatian dalam pengawasan.
   c. Pasal 12 ayat (1) mengatur bahwa Penyelenggara wajib memiliki: a. sumber daya manusia yang memiliki keahlian dan/atau latar belakang di bidang Teknologi Informasi; dan b. sumber daya manusia yang memiliki keahlian untuk melakukan penelaahan terhadap Penerbit. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Kami mengusulkan agar ketentuan teknis pelaksanaannya diatur lebih lanjut secara jelas sehingga dapat diterapkan dan diawasi secara konsisten.
   d. Pasal 13 ayat (1) mengatur bahwa Permohonan perizinan Penyelenggara sebagaimana dimaksud dalam Pasal disampaikan oleh Penyelenggara kepada Kepala Eksekutif Pengawas Pasar Modal sesuai dengan format Permohonan Perizinan Penyelenggara tercantum dalam Lampiran yang merupakan bagian tidak …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem elektronik, teknologi informasi. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Mengingat ketentuan ini menetapkan jangka waktu (90 hari, 20 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   e. Pasal 16 ayat (1) mengatur bahwa Penyelenggara wajib: a. melaksanakan penelaahan terhadap Penerbit, paling sedikit: 1. pendirian badan hukum atau dokumen yang membuktikan keabsahan pendirian badan usaha; 2. organ atau pengurus badan hukum atau badan usaha; 3. aspek hukum permodalan; 4. …. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi serta memerlukan sistem pelaporan atau pertukaran data elektronik, antara lain terkait sistem elektronik, secara daring. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Mengingat ketentuan ini menetapkan jangka waktu (2 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   f. Pasal 20 ayat (1) mengatur bahwa dalam hal Penyelenggara melakukan perubahan Sistem Elektronik untuk pengembangan, Penyelenggara wajib menyampaikan laporan kepada Otoritas Jasa Keuangan paling lambat 10 (sepuluh) hari kerja sebelum perubahan tersebut. Dari sudut pandang Unit Bisnis IT, ketentuan ini mengatur penyelenggaraan atau manajemen risiko teknologi informasi, antara lain terkait sistem elektronik. Ketentuan ini merupakan pengaturan baru yang belum diatur dalam peraturan di Knowledge Base. *(temuan harmonisasi: Pasal Baru)* Mengingat ketentuan ini menetapkan jangka waktu (10 hari kerja), kami mengusulkan agar jangka waktu tersebut mempertimbangkan kesiapan sistem dan infrastruktur teknologi informasi pelaku usaha jasa keuangan.
   … 12 pasal lain (lihat keluaran JSON).

Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.

> Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.

Kelengkapan: 18 dari 18 pasal wajib belum ditanggapi: Pasal 6, Pasal 7, Pasal 12, Pasal 13, Pasal 16, Pasal 20, Pasal 21, Pasal 24, Pasal 64, Pasal 65, Pasal 67, Pasal 68, Pasal 69, Pasal 70, Pasal 71 …. Pasal berdampak: 20 dari 92 (tinggi 4, sedang 12, rendah 4).
