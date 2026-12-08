# Kontrak & Spesifikasi Ekspor Catatan Dinas Harmonisasi

Dokumentasi endpoint ekspor format Catatan Dinas (DOCX dan PDF) sesuai keputusan **Weekly Update #10** dan **Backlog #76**.

---

## Endpoint API

- **Method:** `POST`
- **URL Path:** `/api/v1/documents/{document_id}/harmonisasi/ekspor/catatan-dinas`
- **Otorisasi / Izin:** Memerlukan izin `ANALISA_EKSPOR` (peran `analis`, `admin_kb`, atau `admin_sistem`).
- **Target Dokumen:** Hanya berlaku untuk dokumen bertipe `draft_kajian` yang telah memiliki hasil harmonisasi tersimpan.

---

## Skema Permintaan (Request Body)

Format: `application/json` (seluruh field bersifat opsional; jika kosong atau omit, backend menggunakan nilai bawaan kop baku).

| Field | Tipe | Maks Karakter | Nilai Bawaan (Default) | Keterangan |
|---|---|---|---|---|
| `format` | string | - | `"docx"` | Pilihan: `"docx"` atau `"pdf"`. |
| `run_id` | integer | - | `null` | Opsional: ID riwayat eksekusi harmonisasi spesifik. |
| `pakai_ai` | boolean | - | `false` | `true` untuk mengaktifkan narasi AI pada Butir 1 (Latar Belakang). |
| `nomor_cd` | string | 60 | `"CD-xx/…/xxxx"` | Nomor Catatan Dinas (dapat dikonfigurasi via `CD_PLACEHOLDER_NOMOR_CD`). |
| `yth` | string | 200 | `"Kepala Departemen"` | Kepada / Yth. (Baku Weekly #10; dikonfigurasi via `CD_DEFAULT_YTH`). |
| `dari` | string | 200 | `"Analis Eksekutif"` | Dari (Baku Weekly #10; dikonfigurasi via `CD_DEFAULT_DARI`). |
| `sifat` | string | 60 | `"Biasa"` | Sifat naskah dinas (dikonfigurasi via `CD_DEFAULT_SIFAT`). |
| `lampiran` | string | 120 | `"-"` | Lampiran surat (dikonfigurasi via `CD_DEFAULT_LAMPIRAN`). |
| `hal` | string | 300 | `"Tanggapan atas <judul draf>"` | Perihal (Otomatis dicegah agar tidak menduplikasi jika judul draf sudah diawali kata tersebut; pola diatur via `CD_DEFAULT_HAL_TEMPLATE`). |
| `tanggal` | date (YYYY-MM-DD) | - | `"…"` | Tanggal Catatan Dinas diisi manual oleh pengguna. Bila kosong, menampilkan placeholder `"…"`, **bukan** tanggal hari ini. Bila diisi, diformat misal: `13 November 2026`. |
| `unit_peminta` | string | 200 | `"…"` | Unit kerja peminta nota dinas. |
| `nomor_nd` | string | 60 | `"ND-xx/…/xxxx"` | Nomor Nota Dinas permintaan. |
| `tanggal_nd` | date (YYYY-MM-DD) | - | `"…"` | Tanggal Nota Dinas permintaan. Bila diisi, diformat misal: `25 Oktober 2026`. |
| `hal_nd` | string | 300 | `"…"` | Perihal Nota Dinas permintaan. |
| `catatan_tambahan`| string | 4000 | `null` | Catatan tambahan untuk Butir 4. Jika kosong/omit, Butir 4 dilewati dan penomoran butir berikutnya otomatis menyesuaikan. |
| `penandatangan_jabatan` | string | 200 | `"…"` | Jabatan penandatangan. |
| `penandatangan_nama` | string | 200 | `"…"` | Nama penandatangan. |
| `penandatangan_nip` | string | 30 | `"…"` | NIP penandatangan. |

---

## Konfigurasi Tanpa Ubah Kode (Backlog #76)

Nilai bawaan kop dan placeholder dapat diatur tanpa mengubah kode sumber melalui environment variables atau berkas `.env`:

```env
# Nilai bawaan kop Catatan Dinas
CD_DEFAULT_YTH="Kepala Departemen"
CD_DEFAULT_DARI="Analis Eksekutif"
CD_DEFAULT_SIFAT="Biasa"
CD_DEFAULT_LAMPIRAN="-"
CD_DEFAULT_HAL_TEMPLATE="Tanggapan atas {judul}"

# Placeholder isian yang diisi manual atau belum ditentukan
CD_PLACEHOLDER_TANGGAL="…"
CD_PLACEHOLDER_NOMOR_CD="CD-xx/…/xxxx"
CD_PLACEHOLDER_NOMOR_ND="ND-xx/…/xxxx"
CD_PLACEHOLDER_UNIT_PEMINTA="…"
CD_PLACEHOLDER_HAL_ND="…"
```

---

## Contoh Body Permintaan Minimal (Untuk Frontend / Ikhwan)

### Permintaan Minimal (Hanya Format)
```json
{
  "format": "docx"
}
```
*(atau `{"format": "pdf"}` untuk keluaran PDF)*

### Hasil Keluaran Bawaan pada Dokumen:
1. **Nomor:** `NOMOR CD-xx/…/xxxx`
2. **Kop Identitas:**
   - **Yth.:** `Kepala Departemen`
   - **Dari:** `Analis Eksekutif`
   - **Sifat:** `Biasa`
   - **Lampiran:** `-`
   - **Hal:** `Tanggapan atas Rancangan Peraturan Otoritas Jasa Keuangan tentang Tata Kelola BPR`
   - **Tanggal:** `…` *(placeholder, tanggal tidak diisi otomatis)*
3. **Kalimat Pembuka:**
   `Sehubungan dengan nota dinas … nomor ND-xx/…/xxxx tanggal … hal …, dapat kami sampaikan hal-hal sebagai berikut:`
4. **Butir-butir Naskah:**
   - **1.** Latar belakang regulasi (jumlah bab, pasal, dan pokok pengaturan).
   - **2.** Riwayat permintaan tanggapan.
   - **3.** Tanggapan atas seluruh temuan harmonisasi (dikelompokkan per pasal draf).
   - **4.** *(Butir Catatan Tambahan otomatis dilewati karena kosong).*
   - **4.** `Apabila Bapak/Ibu sependapat, terlampir konsep nota dinas tanggapan untuk ditindaklanjuti.` *(penomoran otomatis bergeser ke 4).*
   - Butir 3 diawali rekap penilaian analis (lihat "Penanda dan Rekap" di bawah).
5. **Kalimat Penutup:**
   `Demikian kami sampaikan, atas perhatian Bapak/Ibu kami ucapkan terima kasih.`
6. **Blok Penandatangan:**
   - Jabatan: `…`
   - Nama: `…`
   - NIP: `…`

---

## Header Respons

- **DOCX:**
  - `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document`
  - `Content-Disposition`: `attachment; filename="catatan_dinas_<slug>_<id>.docx"; filename*="UTF-8''..."`
- **PDF:**
  - `Content-Type`: `application/pdf`
  - `Content-Disposition`: `attachment; filename="catatan_dinas_<slug>_<id>.pdf"; filename*="UTF-8''..."`
- **Status AI (saat `pakai_ai: true`):**
  - `X-Catatan-Dinas-AI`: `"dipakai"` | `"tidak_tersedia"`

---

## Penanda, Rekap, dan Pemotongan Kutipan (Temuan UAT Fase 3-4 No 3–6)

Berlaku untuk ekspor Catatan Dinas harmonisasi (endpoint di atas) dan ekspor Draft Tanggapan PoV
(`POST /api/v1/ml/tanggapan/{document_id}/ekspor`, KONTRAK 11.11), DOCX maupun PDF. Yang ditambahkan backend hanya
penanda, ringkasan/rekap, dan pernyataan di bawah ini; teks bebas dari layanan analisa (pembuka, narasi, usulan)
tidak diubah isinya.

### Pernyataan "Draft / Rekomendasi" (No 4)
- Ditulis miring di bawah blok identitas, sebelum kalimat pembuka, **selain** catatan kaki
  `Keputusan final tetap kewenangan Pengawas / unit terkait.` yang tetap ada.
- Teks sama dengan layar:
  - Catatan Dinas: `catatan` hasil harmonisasi tersimpan (layar Harmonisasi); bila tidak ada / tidak berlabel
    "Draft / Rekomendasi": `Draft / Rekomendasi — keluaran sistem bukan keputusan. Keputusan final tetap kewenangan Pengawas / unit terkait DPEA.`
  - Draft Tanggapan PoV: `catatan` laporan tanggapan (layar Draft Tanggapan); cadangan:
    `Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.`

### Rekap penilaian temuan — Catatan Dinas (No 4)
- Paragraf miring tepat sesudah kalimat pengantar Butir 3, sebelum pasal pertama:
  `Rekap penilaian analis: Valid: x · Tidak Relevan: y · Belum Dinilai: z (total n temuan).`
- Dihitung dari butir temuan yang ditulis di dokumen (data yang sama dengan "Penilaian analis" per temuan).
  Temuan yang disaring karena pembandingnya tidak dapat diakses **tidak** dihitung (sudah dinyatakan terpisah dalam
  kalimat `<n> temuan tidak ditampilkan …`). Tanpa temuan: rekap tidak ditulis.

### Penanda usulan sistem — Draft Tanggapan PoV (No 3)
- Pasal yang tidak diisi analis (tidak ada di `sudah` dari body / versi yang diekspor) tetap diekspor dengan usulan
  sistem, dan diberi baris miring abu-abu tepat di bawah paragraf pasal: `[Usulan sistem — belum ditinjau analis]`.
  Pasal yang diisi analis tidak diberi penanda.
- Butir "Pokok Tanggapan" diawali ringkasan miring (di bawah judul butir, sebelum kalimat pembuka layanan analisa):
  - sebagian: `N dari M pasal telah ditanggapi analis. Pasal lainnya berisi usulan sistem yang belum ditinjau dan wajib ditelaah sebelum dokumen digunakan.`
  - semua: `Seluruh M pasal telah ditanggapi analis.` (tanpa penanda)
  - bila ada isian `sudah` tidak kosong yang tidak tertulis ke berkas (kunci tidak cocok dengan pasal mana pun,
    kunci ganda, atau isi tanpa kata ≥ 3 karakter), ditambah: `Sebanyak K isian tanggapan analis tidak dimuat karena tidak cocok dengan pasal pada draft tanggapan ini atau isinya belum memadai.`
- `N` = pasal yang memuat teks analis; `M` = seluruh pasal pada butir berdaftar pasal (wajib + tambahan analis).
  Untuk ekspor `?versi=n`, `N + K` sama dengan `jumlah_pasal` ("N pasal ditanggapi") versi itu bila semua isian
  versi tidak kosong (perilaku editor).

### Pemotongan kutipan (No 5)
- Kutipan pasal draft dan alasan (uraian) temuan Catatan Dinas: batas **600** karakter (sebelumnya 300).
- Teks ≤ 600 ditulis utuh tanpa `…`. Teks lebih panjang dipotong pada akhir kalimat/butir terakhir sebelum batas
  (`. `, `;`, `:` diikuti spasi, atau tepat sebelum butir bernomor `(2)`, `3.`, `b.`), tanda baca akhir
  dipertahankan, lalu diberi ` …`. Titik sesudah penomoran `a.`/`1.` dan angka `Rp1.000` bukan akhir kalimat;
  `;` dan `:` selalu akhir butir (`… pada huruf a;`, `… angka 1;`). Nomor yang didahului `,` atau kata rujukan/sambung
  (`ayat`, `huruf`, `angka`, `pasal`, `butir`, `dan`, `atau`, `serta`, `dengan`, `pada`, `dalam`; tanpa peduli huruf
  besar) adalah rujukan di tengah kalimat, bukan awal butir (mis. `sebagaimana dimaksud pada ayat (1)`). Batas kalimat
  terakhir dipakai walaupun letaknya dini (kutipan menjadi lebih pendek tetapi utuh per kalimat); hanya bila tidak
  ada batas kalimat sama sekali sebelum karakter ke-600, dipotong di batas kata (`kata…`).
- Kutipan/alasan yang sudah terpotong oleh layanan analisa (berakhir `…` atau `...`, mis. `… sesuai dengan …`) dirapikan
  lebih dulu: elipsis akhir dibuang, teks dipotong mundur ke akhir kalimat/butir terakhir dengan aturan yang sama, lalu
  diberi ` …`; bila tidak ada batas kalimat sama sekali, teks dibiarkan apa adanya. Ekspor lain (XLSX harmonisasi,
  Draft Tanggapan PoV) tidak merapikan teks ini.
- Draft Tanggapan PoV tidak memotong apa pun di backend; kutipan dalam narasi dipotong oleh layanan analisa.

### Rujukan pembanding (No 6)
- Catatan Dinas menulis pasal pembanding dengan kata "Pasal": `1` → `Pasal 1`, `12A` → `Pasal 12A`,
  `pasal 1 ayat (2)` → `Pasal 1 ayat (2)`, `Pasal 1` tetap (tidak menjadi `Pasal Pasal 1`). Nilai lain
  (`Lampiran I`, `Penjelasan Pasal 3`) apa adanya. Contoh: `POJK … (Nomor 50/POJK.04/2020), Pasal 1`.
- Kolom pembanding ekspor XLSX harmonisasi **tidak** berubah.

### Pemecahan halaman (No 6)
- PDF: setiap butir temuan (baris temuan + pembanding + uraian + penilaian analis) dibungkus `KeepTogether`;
  paragraf pasal ikut satu `KeepTogether` dengan butir temuan pertamanya (atau penanda usulan sistem) sehingga
  tidak tertinggal sendirian di akhir halaman.
- DOCX: paragraf pasal `keep_together` + `keep_with_next` (bila diikuti temuan/penanda); paragraf temuan dan
  penanda `keep_together`; rekap Butir 3 `keep_with_next`.

### Nomor halaman
- Setiap halaman PDF dan DOCX (Catatan Dinas dan Draft Tanggapan PoV) memuat "Halaman N dari M" rata tengah di kaki halaman (8,5 pt, abu-abu; DOCX memakai field `PAGE`/`NUMPAGES`), sedangkan kalimat `FOOTER_URD` tetap satu kali di akhir isi.
