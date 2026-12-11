# Laporan Bukti Milestone M3 — MVP Harmonisasi

*Tim Data/ML · 1 Desember 2026 · untuk PM, PO (Pak Faris, Pak Andika), dan tim*

## Ringkasan

| Indikator M3 (docs/07 §5) | Target | Hasil | Status |
|---|---|---|---|
| Pasangan dokumen dibandingkan | ≥ 5 | **44 pasangan** peraturan perubahan ↔ induk | ✅ Tercapai |
| Potensi konflik/duplikasi terdeteksi — mode terarah (draft menyebut peraturan yang diubah) | ≥ 70% | **92,8%** (442 dari 451 pasal diubah dipasangkan ke pasal induk yang benar) | ✅ Tercapai |
| Sama, mode seluruh KB (draft peraturan baru) | ≥ 70% | **86,0%** | ✅ Tercapai |
| Divalidasi manual | sampling DPEA | lembar sampling siap; menunggu isian DPEA | ⏳ Menunggu mitra |

Pengukuran otomatis memenuhi target dengan selisih lebar. Yang tersisa adalah **validasi manual
oleh DPEA**. Langkahnya ada di bagian 5.

## 1. Cara mengukur (tanpa anotasi manual)

Label kebenaran diambil dari **peraturan perubahan itu sendiri**. Teksnya menyebut pasal mana yang
diubah ("Ketentuan Pasal 5 diubah …") dan mana yang disisipkan ("di antara Pasal 7 dan Pasal 8
disisipkan Pasal 7A"). Mesin dinilai benar bila pasal yang diubah dipasangkan ke pasal induk
bernomor sama dan tidak dilabel "Pasal Baru".

Perintah ulang: `hero harmonisasi evaluasi -n 45` dan `hero harmonisasi evaluasi -n 45 --seluruh-kb`.
Laporan lengkap ada di `HARMONISASI_EVALUASI.md` dan `HARMONISASI_EVALUASI_SELURUH_KB.md`.

| | Terarah | Seluruh KB |
|---|---:|---:|
| Pasangan | 44 | 44 |
| Induk ditemukan lewat kata kunci relasi (Weekly #10 keputusan 3) | 44/44 | — (sengaja diabaikan) |
| Induk = kandidat pembanding #1 | 44/44 | 33/44 |
| Induk masuk 5 kandidat teratas | 44/44 | 35/44 |
| Recall deteksi | **92,8%** | **86,0%** |
| AUC pemisahan pasal diubah vs sisipan | 0,93 | 0,92 |
| Waktu per draft (median) | 0,05 dtk | 0,7 dtk |

*Diukur ulang 1 Des 2026 dengan kode `main` (pasca #233). Jumlah pasangan 44, bukan 45 seperti
24 Nov, karena satu pasangan tidak lagi lengkap di katalog uji. Recall tetap (92,9% → 92,8%).*

*Diukur ulang 11 Des 2026 sebelum dan sesudah #309 (rujukan antar-bagian tidak lagi memotong teks
pasal), pada katalog lokal yang sama: terarah **92,8%** dan seluruh KB **86,0%** di kedua versi.
Ambang tidak berubah.*

## 2. Ambang kemiripan (ISU-06, #28; Weekly #10 keputusan 5)

Pak Faris meminta ambang yang **disimulasikan dan bisa dijelaskan**, bukan *magic number*. Ambang
diturunkan dari presisi empiris per rentang kemiripan pada 44 pasangan di atas:

| Mode | Layak ditampilkan (presisi ≥ 75%) | Layak dikutip (presisi ≥ 50%) | Di bawahnya |
|---|---:|---:|---|
| Terarah | ≥ 0,70 | ≥ 0,60 | tidak dikutip |
| Seluruh KB | ≥ 0,85 | ≥ 0,70 | tidak dikutip |

Mode seluruh KB lebih ketat karena KB memuat pasal kembar di peraturan saudara. Penjelasan
untuk mitra ada di `HARMONISASI_AMBANG.md`, nilainya di `config/harmonisasi.yaml` (`tampil_hibrida`).
Ambang ini dikonfigurasi, jadi bisa diubah tanpa mengubah kode. Ini yang menjawab ISU-06.

## 3. Cakupan user story Fase 3

| Issue | Story | Bukti |
|---|---|---|
| #63 US-41 | Harmonisasi draft vs KB | `POST /harmonisasi/{id}` di layanan analisa; layar & ekspor Word/Excel/Catatan Dinas (#73) |
| #64 US-42 | Kandidat pembanding | kata kunci relasi dulu → terarah; kalau tidak ada, 5 kandidat + alasan pemilihan |
| #65 US-43 | Rujukan pasal eksplisit | `refs.explicit_references`, rujukan terbaca 98,3% (4.436/4.512) |
| #66 US-44 | Rujukan ke peraturan dicabut | temuan `rujukan_dicabut` dari graf relasi (909 MENCABUT, 109 MENGUBAH) |
| #67 US-45 | Kesesuaian makna | kemiripan hibrida TF-IDF + MiniLM lokal; set parafrase 14/15 dikenali (sebelumnya 0/15). **Aktif di server setelah langkah deploy** |
| #68 US-46 | Klasifikasi | Menggantikan / Selaras-Melengkapi / Pasal Baru / Tumpang Tindih / Kontradiktif sesuai definisi mitra |
| #69 US-47 | Atribut temuan | pasal, pembanding, jenis, keyakinan, kutipan apa adanya, tautan PDF `#page=N` |
| #70 US-48 | Ringkasan & rekomendasi | `ringkasan` + `rekomendasi[]` yang menunjuk buktinya |

Seluruhnya berjalan di **mode Deterministik tanpa layanan AI**. Model makna berjalan lokal di
server dan tidak mengirim teks ke luar.

## 4. Temuan audit 1 Des 2026: status keberlakuan (US-34, #53)

Saat menyiapkan laporan ini ditemukan **362 dokumen tampil "berlaku" padahal menurut riwayat JDIH
sudah dicabut (246), dicabut sebagian (78), atau diubah (38)**. Ini berdampak langsung pada
harmonisasi, karena peraturan yang sudah dicabut ikut menjadi pembanding. Sebabnya ada dua:
tanggal berlaku menimpa status dari JDIH, dan graf relasi tidak pernah dikirim ke backend.
Keduanya diperbaiki di PR #248.

| Status | Sebelum | Sesudah PR #248 (simulasi) |
|---|---:|---:|
| Berlaku | 1.280 | 954 |
| Dicabut | 27 | 277 |
| Diubah | 2 | 122 |
| Tidak diketahui | 212 | 170 |

## 5. Validasi manual DPEA — yang perlu dilakukan

1. Pilih **5–10 draft kajian** di HERO yang sudah dijalankan harmonisasinya (minimal 2–3 bertopik TI).
2. Buat lembar sampling di server (perintah ada di runbook `RUNBOOK_SERVER_FASE3_4.md`, langkah 6):
   3 temuan acak per draft, lengkap dengan kutipan dan tautan PDF.
3. DPEA menandai setiap temuan *Sesuai / Tidak sesuai / Ragu*, dan menuliskan contoh konflik
   yang terlewat bila ada.
4. Tim menghitung hasilnya dengan `hero harmonisasi nilai-sampling <lembar.xlsx> --md …`, lalu menambahkan contoh konflik nyata sebagai set uji kedua.
   Amandemen tidak pernah memuat "Kontradiktif", jadi contoh ini hanya bisa datang dari DPEA.

Kriteria lulus yang diusulkan: **≥ 70% temuan sampel dinilai Sesuai**, sejalan dengan FR-HRM-12.

## 6. Batasan yang diketahui

- Kemiripan makna belum aktif di server sampai `fastembed` dan modelnya dipasang. Sampai saat itu
  harmonisasi berjalan leksikal; recall terarah leksikal pada garis dasar 23 Nov adalah 91,8%.
- Label "Kontradiktif" belum punya data uji nyata (lihat 5.4).
- Tujuh dokumen di KB ternyata berkas pendamping (abstrak/FAQ), bukan naskah peraturan (#235).
  Naskah resminya perlu diunduh ulang.

> Draft / Rekomendasi — angka di atas adalah keluaran sistem; penerimaan M3 tetap kewenangan PO.
