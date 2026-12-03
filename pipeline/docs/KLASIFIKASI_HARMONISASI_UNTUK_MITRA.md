# Rumusan Label Klasifikasi Harmonisasi — untuk persetujuan mitra

*Tim Data/ML · 3 Desember 2026 · menjawab #54 (US-64) dan ISU-06 (#28)*

Pak Faris meminta aturan klasifikasi yang **disepakati lebih dulu dan bisa dijelaskan**, bukan
*magic number*. Dokumen ini satu halaman: lima label, kapan masing-masing dipakai, contohnya, dan
dari mana angkanya berasal. Mohon dikoreksi di kolom terakhir atau langsung dicoret.

Setiap pasal rancangan dibandingkan dengan pasal peraturan di Knowledge Base yang paling dekat,
lalu diberi **satu** label. Keluarannya berstatus **Draft / Rekomendasi** — keputusan tetap
kewenangan Pengawas.

## Lima label

| Label tampilan | Dipakai bila | Contoh | Setuju? |
|---|---|---|---|
| **Pasal Baru** | Objek yang diatur belum ada di Knowledge Base untuk pihak yang diatur rancangan. Juga dipakai bila rancangan sendiri menyatakan pasal itu *disisipkan*. | Rancangan mengatur denda keterlambatan yang sebelumnya tidak diatur | |
| **Menggantikan** | Rancangan **mencabut atau mengubah** peraturan pembandingnya, dan hal itu dinyatakan di naskahnya (judul "Perubahan atas …", pasal penutup "dicabut dan dinyatakan tidak berlaku"). Perbedaan isinya adalah penggantian, **bukan** konflik. | "Ketentuan Pasal 5 diubah" → denda 1% flat menjadi per hari | |
| **Kontradiktif** | Kedua pasal **sama-sama berlaku**, tetapi bertentangan ayat lawan ayat: angka, batas waktu, nilai rupiah, persentase, atau modalitas (wajib / dilarang / dapat) berbeda. | Pasal lama "paling lambat 10 hari kerja", rancangan "15 hari kerja", tanpa pernyataan mencabut | |
| **Tumpang Tindih** | Substansi hampir sama, hanya berbeda redaksi — ketentuan yang sama diatur dua kali. | Dua pasal mewajibkan pencatatan di Sistem Registri Nasional dengan kata berbeda | |
| **Selaras / Melengkapi** | Topik sama, tidak bertentangan, dan tidak mengulang: rancangan memerinci atau mengatur aspek lain. | Pasal lama mewajibkan laporan; rancangan menambah format dan tata caranya | |

Perbedaan pokok yang perlu disepakati: **Menggantikan vs Kontradiktif**. Keduanya berisi
pertentangan isi; yang membedakan hanya apakah rancangan **menyatakan** mencabut/mengubah
peraturan itu. Kalau menyatakan → Menggantikan (normal, memang niatnya). Kalau tidak → Kontradiktif
(dua aturan berbeda berlaku bersamaan — ini yang perlu perhatian Pengawas).

## Dari mana angka ambangnya

Sebuah pasal dianggap "mengatur objek yang sama" bila kemiripannya melewati ambang. Ambang itu
**tidak dikarang**: ia diturunkan dari 44 pasangan peraturan perubahan ↔ induknya, yang teksnya
sendiri menyebut pasal mana yang diubah — jadi jawaban benarnya sudah diketahui tanpa anotasi
manual.

| Ukuran | Nilai | Dasar |
|---|---:|---|
| Objek sama | 0,62 | Titik pemisah terbaik pada 44 pasangan (AUC 0,93) |
| Tumpang tindih beda redaksi | 0,88 | Diuji pada 15 pasang parafrase buatan |
| Hampir identik (Tumpang Tindih kuat) | 0,95 | Kesamaan redaksi |
| Topik sama tetapi redaksi jauh | 0,90 | Sengaja ketat: di bawah ini hampir selalu klausul templat |

Tiap padanan juga diberi **tingkat kelayakan**, dari presisi empiris di rentang kemiripannya:

| Mode pembandingan | Layak ditampilkan (presisi ≥ 75%) | "Pertimbangkan" (50–75%) | Di bawahnya |
|---|---:|---:|---|
| Terarah (rancangan menyebut peraturan yang diubah) | ≥ 0,70 | ≥ 0,60 | tidak dikutip |
| Seluruh Knowledge Base (rancangan peraturan baru) | ≥ 0,85 | ≥ 0,70 | tidak dikutip |

Mode seluruh KB lebih ketat karena Knowledge Base memuat pasal kembar di peraturan bersaudara.
Yang di bawah ambang kutip **tidak dimunculkan** — menjawab keluhan Weekly #10 bahwa padanan
berpresisi di bawah 50% tidak layak dikutip.

Semua angka ini ada di `pipeline/config/harmonisasi.yaml` dan dapat diubah **tanpa mengubah kode**.

## Hal-hal yang sengaja dibuat tidak mengagetkan

* **Klausul templat** (sanksi, definisi, penutup, pendelegasian) yang redaksinya serupa di banyak
  peraturan diberi keyakinan lebih rendah dan diberi catatan, supaya tidak dilaporkan sebagai
  tumpang tindih palsu.
* **Peraturan yang sudah dicabut** tidak dipakai sebagai pembanding — kecuali rancangan justru
  mencabutnya, karena saat itu keduanya memang harus disandingkan.
* **Pihak yang diatur** ikut diperiksa: ketentuan serupa untuk pihak lain (mis. Bank vs Perusahaan
  Efek) tidak disebut konflik.
* Setiap temuan membawa **kutipan pasal apa adanya**, bukan parafrase, beserta tautan ke PDF asli
  pada halaman yang tepat.

## Yang kami minta dari mitra

1. **Setuju / koreksi lima definisi di atas** (kolom terakhir tabel pertama).
2. Kalau ada label yang kurang — Pak Faris pernah menyebut "mencabut sebagian" — mohon disebutkan.
   Pencabutan sebagian sudah dibaca mesin sebagai relasi (pasal mana yang gugur, pasal lain tetap
   berlaku), tetapi belum menjadi label temuan tersendiri.
3. Istilah tampilannya sudah memakai kosakata rapat ("Kontradiktif", "Tumpang Tindih", "Selaras /
   Melengkapi"). Bila DPEA memakai istilah lain di catatan dinas, mohon disesuaikan sekarang —
   mengubahnya nanti berarti mengubah laporan yang sudah diekspor.
