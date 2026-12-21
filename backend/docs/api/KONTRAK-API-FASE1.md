# KONTRAK API HERO BACKEND — FASE 1 (MVP)

> **Untuk Tim Frontend**  
> **Status:** DRAF v0.9 — untuk disepakati Tim Frontend & Tim Backend (rapat internal 1 Okt 2026)  
> **Basis Implementasi:** FastAPI · PostgreSQL 15.4 · SQLAlchemy 2.x  
> **Artefak Pendamping:**
> - [Koleksi Request Siap Eksekusi (REST Client / VS Code)](hero-fase1.http)
> - [Snapshot Skema OpenAPI JSON untuk Type Generator](openapi-fase1.json)
> - [Catatan Perubahan Frontend Step 9](frontend-changes-step9.md)

### Tabel Persetujuan

| Nama / Peran | Tanggal | Catatan |
|---|---|---|
| Frontend Lead | - | Belum ditandatangani |
| Backend Lead / PM | - | Belum ditandatangani |

---

## DAFTAR ISI

1. [Konvensi Umum & Pola Komunikasi](#1-konvensi-umum--pola-komunikasi)
2. [Alur 1: Tambah & Kelola Sumber Dokumen](#2-alur-1-tambah--kelola-sumber-dokumen)
3. [Alur 2: Pemindaian Situs Web, Seleksi & Centang Kandidat](#3-alur-2-pemindaian-situs-web-seleksi--centang-kandidat)
4. [Alur 3: Pemilihan Format Penamaan Berkas Dinamis](#4-alur-3-pemilihan-format-penamaan-berkas-dinamis)
5. [Alur 4: Penarikan Berkas (Knowledge Base & Unduh ZIP)](#5-alur-4-penarikan-berkas-knowledge-base--unduh-zip)
6. [Alur 5: Unggah Berkas Manual & Sinkronisasi Folder Lokal](#6-alur-5-unggah-berkas-manual--sinkronisasi-folder-lokal)
7. [Alur 6: Eksplorasi Knowledge Base & Pencarian Regulasi](#7-alur-6-eksplorasi-knowledge-base--pencarian-regulasi)
8. [Alur 7: Detail Dokumen, Pembaca Teks & Penampil PDF](#8-alur-7-detail-dokumen-pembaca-teks--penampil-pdf)
   - [8.4 Riwayat Versi & Relasi Regulasi](#84-riwayat-versi--relasi-regulasi)
   - [8.5 Penautan Lampiran & Tanggal Berlaku Regulasi](#85-penautan-lampiran--tanggal-berlaku-regulasi)
   - [8.6 Perbandingan Hasil Analisa Deterministik vs AI (US-05)](#86-perbandingan-hasil-analisa-deterministik-vs-ai-us-05)
   - [8.7 Riwayat Eksekusi Analisa (US-10)](#87-riwayat-eksekusi-analisa-us-10)
   - [8.8 Ekspor Hasil Analisa (US-40)](#88-ekspor-hasil-analisa-us-40)
9. [Alur 8: Kurasi & Koreksi Metadata serta Antrean Penanganan Gagal](#9-alur-8-kurasi--koreksi-metadata-serta-antrean-penanganan-gagal)
10. [Alur 9: Dashboard Ringkasan Eksekutif](#10-alur-9-dashboard-ringkasan-eksekutif)
11. [Gerbang Analisa (`/api/v1/ml/*`)](#11-gerbang-analisa-apiv1ml)
12. [Tabel Referensi Enum & Label Bahasa Indonesia](#12-tabel-referensi-enum--label-bahasa-indonesia)
13. [Daftar Kode Galat HTTP & Penanganan di UI](#13-daftar-kode-galat-http--penanganan-di-ui)
14. [Catatan & Pertanyaan untuk Frontend](#14-catatan--pertanyaan-untuk-frontend)
15. [Layanan Internal Lapisan Data](#15-layanan-internal-lapisan-data)
   - [15.1 Sinkronisasi Relasi Antar Regulasi](#151-sinkronisasi-relasi-antar-regulasi)
   - [15.2 Menandai Cache Analisa Usang](#152-menandai-cache-analisa-usang)
   - [15.3 Komputasi Ulang Status Keberlakuan Regulasi](#153-komputasi-ulang-status-keberlakuan-regulasi)
16. [Peran & Hak Akses (US-01)](#16-peran--hak-akses-us-01)
   - [16.5 Jejak Audit Aktivitas (GET /api/v1/audit-logs/)](#165-jejak-audit-aktivitas-get-apiv1audit-logs)

---

## 1. KONVENSI UMUM & POLA KOMUNIKASI

### 1.1 Base URL & Prefix
- **Lokal (Pengembangan):** `http://localhost:8000` (atau `NEXT_PUBLIC_API_URL`)
- **Prefix Endpoint:** Semua rute API diawali dengan `/api/v1`.

### 1.2 Format Waktu & Paginasi
- **Format Tanggal:** ISO 8601 UTC (contoh: `2026-10-01T10:00:00Z`).
- **Paginasi Standar:** Menggunakan query parameter `skip` (offset, default `0`) dan `limit` (ukuran halaman, default `20` atau `50`).
- **Struktur Respons Daftar:**
  ```json
  {
    "total": 100,
    "items": [ ... ],
    "skip": 0,
    "limit": 20
  }
  ```

### 1.3 Dua Bentuk Format Galat (Error Response)
Frontend wajib menangani **2 format error**:

1. **Galat Logika Bisnis / HTTP 4xx (dari Backend Application):**
   ```json
   {
     "detail": "Pesan galat dalam bahasa Indonesia yang ramah pengguna."
   }
   ```
   *Contoh Riil 404 (Dokumen tidak ditemukan):*
<!-- AUTO:error_404_sample -->
```json
{
  "detail": "Dokumen tidak ditemukan"
}
```
<!-- /AUTO:error_404_sample -->

2. **Galat Validasi Schema (HTTP 422 dari FastAPI/Pydantic):**
   ```json
   {
     "detail": [
       {
         "loc": ["body", "naming_format", 1],
         "msg": "Komponen naming_format tidak valid: 'warna_invalid'. Komponen yang didukung: 'nama', 'nomor', 'tahun', 'jenis', 'bidang'.",
         "type": "value_error"
       }
     ]
   }
   ```
   *Contoh Riil 422:*
<!-- AUTO:error_422_sample -->
```json
{
  "detail": "Komponen naming_format tidak valid: 'warna_invalid'. Komponen yang didukung: 'nama', 'nomor', 'tahun', 'jenis', 'bidang'."
}
```
<!-- /AUTO:error_422_sample -->

### 1.4 Status Autentikasi, CORS & Dukungan Integrasi Frontend
- **`AUTH_ENABLED=false` (Default Fase 1):** Header `Authorization: Bearer <token>` **tidak wajib** disertakan pada seluruh endpoint publik/operasional.
- **CORS & Port Frontend yang Didukung:**
  - Vite React frontend: port `5173` (`http://localhost:5173`, `http://127.0.0.1:5173`) dengan base path `/hero/`.
  - Next.js / dev server alternatif: port `3000` (`http://localhost:3000`, `http://127.0.0.1:3000`).
  - Didefinisikan via `CORS_ORIGINS` di `.env` (contoh: `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000`).
- **Exposed Headers:** Backend mengekspos `Access-Control-Expose-Headers: Content-Disposition, Content-Length` agar client browser/JavaScript lintas-origin dapat membaca nama berkas asli dan ukuran berkas.
- **Cara Membaca Nama Berkas dari Header di Frontend:**
  Header `Content-Disposition` menyertakan parameter `filename*=UTF-8''<percent-encoded>` (RFC 5987) untuk mendukung karakter non-ASCII dan spasi secara aman, disertai fallback `filename="<ascii>"`.
  Contoh pembacaan di frontend (TypeScript/JavaScript):
  ```ts
  const disposition = response.headers.get("content-disposition") || "";
  let filename = "dokumen.pdf";
  const starMatch = disposition.match(/filename\*=UTF-8''([^;\s]+)/i);
  if (starMatch) {
    filename = decodeURIComponent(starMatch[1]);
  } else {
    const regularMatch = disposition.match(/filename="?([^";]+)"?/i);
    if (regularMatch) {
      filename = regularMatch[1];
    }
  }
  ```

### 1.5 Pola Operasi Panjang (Long-Running Operations)
Operasi penarikan berkas (`/pull`) dan pemindaian situs (`/scans/`) menggunakan pola polling:
1. Frontend mengirim request dengan query `wait=false` (default).
2. Backend merespons langsung dengan status `202 Accepted` (atau `200 OK`) berisi `job_id` atau `scan_id`.
3. Frontend melakukan polling `GET /api/v1/scans/{id}` atau `GET /api/v1/ingest/jobs/{job_id}` setiap 2 detik hingga mencapai **status final**: `selesai`, `gagal`, atau `dibatalkan`.

### 1.6 Konfigurasi Publik Aplikasi
- **Method & Path:** `GET /api/v1/konfigurasi`
- **Akses:** publik **tanpa token**, juga saat `AUTH_ENABLED=true` (frontend membutuhkannya sebelum login). Isinya hanya nilai yang aman dibuka; tidak ada URL internal, path, kunci, atau nama basis data.
- **Pemakaian:** dipanggil **sekali per sesi** lalu disimpan di memori frontend (`frontend/src/lib/configApi.ts`). Tanpa header cache khusus dan tanpa jejak audit.
- **Field Respons (`KonfigurasiResponse`):**
  - `unggah.max_upload_mb` (integer): batas ukuran per berkas unggah manual (MB) = `MAX_UPLOAD_MB`, nilai yang sama dengan validasi `POST /api/v1/ingest/upload-pdf` (berkas lebih besar ditolak `ukuran_melebihi_batas`).
  - `unggah.max_fetch_mb` (integer): batas ukuran per berkas yang ditarik dari sumber/pindai (MB) = `MAX_FETCH_MB`.
  - `unggah.format_diterima` (array string): ekstensi berkas tanpa titik yang diterima unggah manual, sama dengan validasi unggah (saat ini `["pdf"]`).
  - `auth_enabled` (boolean): `true` = login wajib (JWT Bearer); `false` = endpoint operasional terbuka tanpa login (lihat 1.4 dan catatan di 16).
  - `versi_api` (string): versi backend HERO (sama dengan `version` pada `GET /health`).
  - Batas jumlah berkas per unggah **tidak** disertakan karena backend tidak membatasinya.
- **Contoh Respons (200 OK, nilai bawaan):**
  ```json
  {
    "unggah": {"max_upload_mb": 25, "max_fetch_mb": 100, "format_diterima": ["pdf"]},
    "auth_enabled": false,
    "versi_api": "0.10.0"
  }
  ```

---

## 2. ALUR 1: TAMBAH & KELOLA SUMBER DOKUMEN

Mendukung pendaftaran situs web dan folder lokal sebagai sumber regulasi.

> [!NOTE]
> Contoh URL menggunakan `https://jdih.esdm.go.id` yang telah divalidasi dengan crawler standar (`SimpleHttpCrawler`). Dukungan untuk situs berbasis SPA (seperti JDIH OJK) dan integrasi Microsoft OneDrive sedang dikerjakan pada isu terpisah (#88, #30).

### 2.1 Tambah Sumber Situs Web
- **Method & Path:** `POST /api/v1/scraping-sources/`
- **Request Body:**
<!-- AUTO:source_create_web_request -->
```json
{
  "name": "JDIH ESDM",
  "url": "https://jdih.esdm.go.id",
  "source_type": "situs_web",
  "crawl_depth": 2,
  "default_access_classification": "publik",
  "default_document_role": "corpus_eksisting",
  "default_naming_format": [
    "nomor",
    "nama",
    "tahun"
  ],
  "default_naming_separator": " ",
  "is_active": true
}
```
<!-- /AUTO:source_create_web_request -->
- **Respons (201 Created):**
<!-- AUTO:source_create_web_response -->
```json
{
  "id": 1,
  "name": "JDIH ESDM",
  "url": "https://jdih.esdm.go.id",
  "address": "https://jdih.esdm.go.id",
  "source_type": "situs_web",
  "crawler_adapter": null,
  "crawl_depth": 2,
  "recursive": true,
  "default_access_classification": "publik",
  "default_document_role": "corpus_eksisting",
  "default_naming_format": [
    "nomor",
    "nama",
    "tahun"
  ],
  "default_naming_separator": " ",
  "is_active": true,
  "last_run_at": null,
  "last_run_status": null,
  "last_run_message": null,
  "last_job_id": null,
  "created_at": "2026-10-01T10:00:00Z",
  "updated_at": null
}
```
<!-- /AUTO:source_create_web_response -->
- **Normalisasi URL situs web** (berlaku juga untuk `PUT`/`PATCH /api/v1/scraping-sources/{id}`): sebelum disimpan, akhiran `*`/`/*` pada path dibuang (`https://contoh.go.id/dokumen/*` → `https://contoh.go.id/dokumen/`), dan halaman regulasi OJK `https://ojk.go.id/id/regulasi`, `/id/regulasi/`, `/id/regulasi/*` (juga `www.`, `http://`, huruf besar/kecil bebas) disimpan sebagai `https://ojk.go.id/id/regulasi/default.aspx` (halaman daftar yang dipahami adapter `sharepoint_postback`; halaman detail tiap regulasi ikut dibuka tanpa menaikkan kedalaman). URL lain (termasuk `default.aspx` dan halaman detail regulasi) tidak berubah. Respons `url` memuat hasil normalisasi; pemeriksaan duplikat memakai URL hasil normalisasi.
- **Alamat kembar (400):** bila URL hasil normalisasi sudah dipakai sumber lain, `POST` ditolak `400` dengan `detail` berupa string yang mengarahkan ke sumber yang sudah ada, contoh: `"Alamat 'https://ojk.go.id/id/regulasi/default.aspx' sudah terdaftar sebagai sumber ID 1 ('OJK'). Jalankan atau ubah sumber tersebut dari tab Scraping URL, tidak perlu menambah sumber baru."` Pesan selalu memuat frasa `sudah terdaftar` dan `ID <angka>` (ID sumber yang ada) sebelum nama sumber; klien boleh membaca keduanya.

### 2.2 Tambah Sumber Folder Lokal
- **Method & Path:** `POST /api/v1/scraping-sources/`
- **Respons (201 Created):**
<!-- AUTO:source_create_local_response -->
```json
{
  "id": 2,
  "name": "Folder Regulasi Lokal Perbankan",
  "url": "<backend>/sources",
  "address": "<backend>/sources",
  "source_type": "folder_lokal",
  "crawler_adapter": null,
  "crawl_depth": null,
  "recursive": true,
  "default_access_classification": "non_publik",
  "default_document_role": "corpus_eksisting",
  "default_naming_format": [
    "nama",
    "tahun",
    "bidang"
  ],
  "default_naming_separator": "_",
  "is_active": true,
  "last_run_at": null,
  "last_run_status": null,
  "last_run_message": null,
  "last_job_id": null,
  "created_at": "2026-10-01T10:00:00Z",
  "updated_at": null
}
```
<!-- /AUTO:source_create_local_response -->
- **Opsi folder (`GET /api/v1/scraping-sources/folder-options`):** `pdf_count` = jumlah PDF langsung di folder itu dengan aturan yang sama dengan pemindaian folder: ekstensi tanpa peduli huruf besar (`A.PDF` ikut dihitung), berkas tersembunyi (`.…`) dan sementara (`~$…`, `*.tmp`) diabaikan.

### 2.3 Daftar Sumber Dokumen
- **Method & Path:** `GET /api/v1/scraping-sources/`
- **Respons (200 OK):**
<!-- AUTO:source_list_response -->
```json
[
  {
    "id": 1,
    "name": "JDIH ESDM",
    "url": "https://jdih.esdm.go.id",
    "address": "https://jdih.esdm.go.id",
    "source_type": "situs_web",
    "crawler_adapter": null,
    "crawl_depth": 2,
    "recursive": true,
    "default_access_classification": "publik",
    "default_document_role": "corpus_eksisting",
    "default_naming_format": [
      "nomor",
      "nama",
      "tahun"
    ],
    "default_naming_separator": " ",
    "is_active": true,
    "last_run_at": null,
    "last_run_status": null,
    "last_run_message": null,
    "last_job_id": null,
    "created_at": "2026-10-01T10:00:00Z",
    "updated_at": null
  },
  {
    "id": 2,
    "name": "Folder Regulasi Lokal Perbankan",
    "url": "<backend>/sources",
    "address": "<backend>/sources",
    "source_type": "folder_lokal",
    "crawler_adapter": null,
    "crawl_depth": null,
    "recursive": true,
    "default_access_classification": "non_publik",
    "default_document_role": "corpus_eksisting",
    "default_naming_format": [
      "nama",
      "tahun",
      "bidang"
    ],
    "default_naming_separator": "_",
    "is_active": true,
    "last_run_at": null,
    "last_run_status": null,
    "last_run_message": null,
    "last_job_id": null,
    "created_at": "2026-10-01T10:00:00Z",
    "updated_at": null
  }
]
```
<!-- /AUTO:source_list_response -->

---

## 3. ALUR 2: PEMINDAIAN SITUS WEB, SELEKSI & CENTANG KANDIDAT

### 3.1 Memulai Sesi Pemindaian
- **Method & Path:** `POST /api/v1/scans/`
- **Request Body:**
<!-- AUTO:scan_create_request -->
```json
{
  "source_id": 1,
  "crawl_depth": 1,
  "max_pages": 10
}
```
<!-- /AUTO:scan_create_request -->
- **Respons (202 Accepted):**
<!-- AUTO:scan_create_response -->
```json
{
  "scan_id": 1,
  "status": "antrian",
  "message": "Sesi pemindaian #1 berhasil dijadwalkan."
}
```
<!-- /AUTO:scan_create_response -->

### 3.2 Memeriksa Detail & Status Sesi Pemindaian
- **Method & Path:** `GET /api/v1/scans/{scan_id}`
- **Respons (200 OK):**
<!-- AUTO:scan_detail_response -->
```json
{
  "id": 1,
  "source_id": 1,
  "start_url": "https://jdih.esdm.go.id",
  "crawl_depth": 1,
  "mode": "simple_http",
  "crawler_name": null,
  "crawler_adapter": null,
  "status": "siap_dipilih",
  "cancel_requested": false,
  "blocked": false,
  "pages_visited": 5,
  "candidates_summary": {
    "total": 2,
    "baru": 1,
    "sudah_ada": 1,
    "mungkin_ada": 0,
    "terpilih": 1
  },
  "candidates_total_live": 2,
  "truncated": false,
  "stats": {
    "max_pages": 10
  },
  "errors": [],
  "error_message": null,
  "destination": null,
  "naming_format": null,
  "naming_separator": null,
  "pull_job_id": null,
  "category_id": null,
  "pull_progress": null,
  "download_url": null,
  "claimed_at": null,
  "started_at": null,
  "scanned_at": null,
  "finished_at": null,
  "created_at": "2026-10-01T10:00:00Z",
  "updated_at": "2026-10-01T10:00:00Z"
}
```
<!-- /AUTO:scan_detail_response -->
- **URL yang dipindai:** saat sesi dimulai, URL sumber situs web dinormalisasi dengan aturan 2.1 (sumber lama yang tersimpan dengan `/id/regulasi/` ikut dipindai dari `default.aspx`). URL tersimpan di sumber **tidak** diubah; `start_url` sesi memuat URL yang benar-benar dipindai, dan `stats.catatan_url` memuat catatan normalisasi (mis. `"URL diarahkan ke halaman daftar regulasi (default.aspx)"`) bila ada. Catatan yang sama ditambahkan ke `last_run_message` sumber saat sesi dimulai.
- **Scan selesai dengan 0 kandidat:** status tetap `siap_dipilih`, tetapi `error_message` sesi dan `last_run_message` sumber berisi: `"Pemindaian selesai tetapi tidak menemukan dokumen PDF. Periksa alamat sumber (untuk regulasi OJK gunakan https://ojk.go.id/id/regulasi/default.aspx) atau naikkan kedalaman."`, ditambah `Catatan: …` bila URL dinormalisasi dan `Keterangan pemindai: …` (galat pertama dari `errors`, atau keterangan terblokir captcha/WAF) bila ada. `last_run_status` sumber tetap `"selesai"`. Scan dengan kandidat > 0 tidak berubah (`error_message: null`).
  - Kalimat pembuka sama untuk semua jenis sumber; saran di atas khusus **situs web**. Untuk jenis lain:
    - **folder lokal:** `"Pemindaian selesai tetapi tidak menemukan dokumen PDF. Folder '<nama relatif terhadap akar LOCAL_SOURCE_ROOTS>' tidak berisi berkas PDF. Tambahkan berkas PDF ke folder tersebut lalu pindai ulang."` + `"Ada N berkas non-PDF yang diabaikan."` bila ada (path absolut server tidak ditampilkan);
    - **OneDrive:** `"Pemindaian selesai tetapi tidak menemukan dokumen PDF. Tidak ditemukan PDF pada tautan OneDrive. Pastikan tautan dibagikan untuk 'Siapa pun yang memiliki tautan', dan bila PDF berada di subfolder, naikkan kedalaman pemindaian."` + `Keterangan pemindai: …`. Tautan yang dialihkan ke halaman masuk Microsoft dicatat di `errors` sebagai `"Tautan OneDrive tidak publik atau sudah kedaluwarsa (diarahkan ke halaman masuk Microsoft)."`.
  - **OneDrive — subfolder di luar kedalaman:** `stats.subfolder_tidak_ditelusuri` = jumlah subfolder pada batas kedalaman yang tidak dibuka isinya (`stats.kedalaman_maks` = kedalaman yang dipakai). Bila > 0: pada 0 kandidat ditambahkan ke pesan di atas `"Ada N subfolder yang tidak ditelusuri karena kedalaman = K."`; pada kandidat > 0 `error_message` tetap `null` dan kalimat yang sama hanya ditambahkan di akhir `last_run_message` sumber.
- **Pemulihan saat server dimulai ulang:** sesi `memindai`/`menarik` serta sesi `antrian` (kecuali mode `push`, yang menunggu diklaim crawler eksternal) ditandai `gagal` dengan `error_message` `"Dihentikan karena server dimulai ulang."`; sumbernya `last_run_status: "gagal"` dengan `last_run_message` yang sama. Pemulihan berkala (sesi tanpa aktivitas > `SCAN_STUCK_MINUTES`) hanya untuk `memindai`/`menarik`.
- **Perlindungan SSRF pada redirect:** crawler OneDrive, JDIH, dan regulasi OJK (SharePoint) memeriksa SETIAP permintaan keluar terhadap alamat terlarang (IP privat/lokal/link-local/metadata cloud, skema selain http/https) sebelum dikirim — termasuk setiap lompatan redirect, panggilan `_api` OneDrive ke host akhir tautan berbagi, probe ukuran PDF, dan unduhan saat tarik. Tautan OneDrive yang dialihkan ke alamat terlarang menghasilkan 0 kandidat dengan `errors` `"Tautan OneDrive dialihkan ke alamat yang tidak diizinkan (…)."` (masuk ke `Keterangan pemindai` pada pesan 0 kandidat); unduhan yang dialihkan ke alamat terlarang gagal per berkas (`pull_outcome: "gagal"`), tanpa permintaan ke alamat tersebut.
- **Scan gagal (`status: "gagal"`):** `error_message` dan `last_run_message` berisi kalimat untuk pengguna, mis. `"Pemindaian gagal: tidak dapat terhubung ke jdih.ojk.go.id. …"`, `"Pemindaian gagal: jdih.ojk.go.id tidak merespons dalam batas waktu. …"`, atau `"Pemindaian gagal karena kesalahan tak terduga … Detail teknis tercatat di log server."`. Traceback/pesan exception mentah hanya di log server. Rincian galat per halaman tetap di `errors[]`.

### 3.3 Mengambil Daftar Kandidat Berkas
- **Method & Path:** `GET /api/v1/scans/{scan_id}/candidates`
- **Query Params:** `match_status` (`baru`, `sudah_ada`, `mungkin_ada`), `selected` (`true`, `false`).
- **Respons (200 OK):**
<!-- AUTO:scan_candidates_response -->
```json
{
  "items": [
    {
      "id": 1,
      "scan_id": 1,
      "url": "https://jdih.esdm.go.id/docs/Permen_ESDM_16_2026.pdf",
      "filename": "Permen_ESDM_16_2026.pdf",
      "size_bytes": 1048576,
      "found_on_page": null,
      "document_title": null,
      "detail_url": null,
      "final_url": null,
      "doc_kind": "utama",
      "regulation_number": null,
      "regulation_type": null,
      "bidang": null,
      "sub_bidang": null,
      "release_date": null,
      "effective_date": null,
      "regulation_year": null,
      "match_warning": null,
      "status_keberlakuan": "tidak_diketahui",
      "size_source": "unknown",
      "source_path": null,
      "depth": 1,
      "match_status": "baru",
      "match_reason": null,
      "match_document_id": null,
      "match_document": null,
      "selected": true,
      "pull_outcome": null,
      "document_id": null,
      "failure_id": null,
      "export_path": null,
      "message": null
    },
    {
      "id": 2,
      "scan_id": 1,
      "url": "https://jdih.esdm.go.id/docs/Kepmen_05_2025.pdf",
      "filename": "Kepmen_05_2025.pdf",
      "size_bytes": 524288,
      "found_on_page": null,
      "document_title": null,
      "detail_url": null,
      "final_url": null,
      "doc_kind": "utama",
      "regulation_number": null,
      "regulation_type": null,
      "bidang": null,
      "sub_bidang": null,
      "release_date": null,
      "effective_date": null,
      "regulation_year": null,
      "match_warning": null,
      "status_keberlakuan": "tidak_diketahui",
      "size_source": "unknown",
      "source_path": null,
      "depth": 1,
      "match_status": "sudah_ada",
      "match_reason": "url_sama",
      "match_document_id": null,
      "match_document": null,
      "selected": false,
      "pull_outcome": null,
      "document_id": null,
      "failure_id": null,
      "export_path": null,
      "message": null
    }
  ],
  "total": 2,
  "skip": 0,
  "limit": 50
}
```
<!-- /AUTO:scan_candidates_response -->
- **`match_document` (kandidat `sudah_ada`/`mungkin_ada`):** ringkasan dokumen KB yang cocok, `null` bila tidak ada kecocokan. Field: `id`, `title`, `regulation_number`, `is_active`, `access_classification`, `document_role`, serta (opsional, bawaan `null`) `regulation_type`, `bidang`, `release_date` (`YYYY-MM-DD`), `regulation_year`, `status_keberlakuan`. Nilai ini milik **dokumen KB**, bukan kandidat: field kandidat sendiri (`regulation_number`, `bidang`, dll.) tidak berubah. Berguna untuk baris "Sudah Ada" dari folder lokal/OneDrive yang metadatanya hanya dibaca dari nama berkas. Contoh:
  ```json
  "match_document": {
    "id": 2015, "title": "POJK tentang …", "regulation_number": "POJK 11 Tahun 2022", "is_active": true,
    "access_classification": "non_publik", "document_role": "corpus_eksisting",
    "regulation_type": "POJK", "bidang": "Perbankan", "release_date": "2022-07-07",
    "regulation_year": 2022, "status_keberlakuan": "berlaku"
  }
  ```
  Akses sama dengan field `match_document` lain: endpoint dijaga izin `SUMBER_KELOLA`, tanpa penyaringan tambahan per klasifikasi akses.

### 3.4 Mengubah Pilihan Centang Berkas (Selection)
- **Method & Path:** `PATCH /api/v1/scans/{scan_id}/selection`
- **Aksi yang Didukung:**
  - `select_all_new`: Centang semua berkas yang berstatus `baru` dan ber-`doc_kind` `utama` (abstrak/FAQ/lampiran/non-regulasi tidak ikut). Kandidat `mungkin_ada` dan `sudah_ada` tidak dicentang oleh aksi ini (UAT 1.8); `mungkin_ada` tetap bisa dicentang manual lewat `set`.
  - `select_none`: Hapus semua centangan.
  - `set`: Atur centang berkas tertentu berdasarkan daftar `candidate_ids`.
- **Pencentangan awal (setelah pindai/perbandingan KB, Temuan UAT No 36):** kandidat `baru` dicentang otomatis HANYA bila `doc_kind` = `utama` (atau kosong). Kandidat `abstrak`, `faq`, `lampiran`, dan `non_regulasi` tidak dicentang otomatis — sama dengan aksi `select_all_new` — tetapi tetap bisa dicentang manual lewat `set`. Berlaku untuk pindai situs/JDIH/OneDrive, mode push, dan folder lokal.
- **Respons (200 OK):**
<!-- AUTO:scan_selection_response -->
```json
{
  "scan_id": 1,
  "summary": {
    "total": 2,
    "baru": 0,
    "sudah_ada": 0,
    "mungkin_ada": 0,
    "terpilih": 1
  },
  "rejected_ids": []
}
```
<!-- /AUTO:scan_selection_response -->

---

## 4. ALUR 3: PEMILIHAN FORMAT PENAMAAN BERKAS DINAMIS

Mendukung personalisasi nama berkas sesuai urutan tombol di UI (`nama`, `tahun`, `jenis`, `bidang`, `nomor`).

### 4.1 Mendapatkan Komponen & Aturan Penamaan
- **Method & Path:** `GET /api/v1/naming/components`
- **Respons (200 OK):**
<!-- AUTO:naming_components_response -->
```json
{
  "components": [
    {
      "key": "nama",
      "label": "Nama"
    },
    {
      "key": "tahun",
      "label": "Tahun"
    },
    {
      "key": "jenis",
      "label": "Jenis"
    },
    {
      "key": "bidang",
      "label": "Bidang"
    },
    {
      "key": "nomor",
      "label": "Nomor"
    }
  ],
  "separators": [
    " ",
    "_",
    "-"
  ],
  "wildcard": "NA",
  "default_format": [
    "nomor",
    "nama",
    "tahun"
  ],
  "max_components": 8
}
```
<!-- /AUTO:naming_components_response -->

### 4.2 Pratinjau Live Penamaan Berkas
- **Method & Path:** `POST /api/v1/naming/preview`
- **Respons Contoh Bawaan (Default Sample):**
<!-- AUTO:naming_preview_default_response -->
```json
{
  "filename": "Penyelenggaraan Bursa Mineral dan Komoditas Strategis POJK 2026.pdf",
  "missing_components": []
}
```
<!-- /AUTO:naming_preview_default_response -->
- **Respons Contoh Kustom (Custom Sample):**
<!-- AUTO:naming_preview_custom_response -->
```json
{
  "filename": "POJK 12-POJK.03-2025_Kesehatan Bank Perkreditan Rakyat_2025_Perbankan.pdf",
  "missing_components": []
}
```
<!-- /AUTO:naming_preview_custom_response -->

---

## 5. ALUR 4: PENARIKAN BERKAS (KNOWLEDGE BASE & UNDUH ZIP)

### 5.1 Tarik ke Knowledge Base (Asinkron)
- **Method & Path:** `POST /api/v1/scans/{scan_id}/pull`
- **Abstrak/FAQ/Lampiran menjadi LAMPIRAN dokumen induk** (lihat [8.5 B](#85-penautan-lampiran--tanggal-berlaku-regulasi)): kandidat ber-`doc_kind` `abstrak`, `faq`, atau `lampiran` disimpan dengan `is_attachment = true`, `attachment_label` = `"Abstrak"` / `"FAQ"` / label lampiran (`"Lampiran II"` bila terbaca dari judul/nama berkas, selain itu `"Lampiran"`), `parent_identity_key` = kunci induk dari jenis/nomor/tahun kandidat, dan `identity_key = null`; lalu ditautkan ke induk (`link_attachment`, atau `link_pending_children` saat induk menyusul). Akibatnya mereka tidak ikut cek duplikat identitas dan tidak menonaktifkan dokumen utama. `non_regulasi` tetap seperti sebelumnya (dokumen biasa). Unggah manual dan sinkron folder tanpa `doc_kind` tetap memakai heuristik judul/nama berkas yang diawali `LAMPIRAN`.
- **Respons (202 Accepted):**
<!-- AUTO:scan_pull_kb_response -->
```json
{
  "job_id": 1,
  "status": "antrian",
  "message": "Penarikan 1 berkas untuk sesi #1 ke 'knowledge_base' berhasil dijadwalkan."
}
```
<!-- /AUTO:scan_pull_kb_response -->

### 5.2 Tarik ke Folder Unduhan (Arsip ZIP)
- **Method & Path:** `POST /api/v1/scans/{scan_id}/pull`
- **Respons (202 Accepted):**
<!-- AUTO:scan_pull_zip_response -->
```json
{
  "job_id": 2,
  "status": "antrian",
  "message": "Penarikan 1 berkas untuk sesi #1 ke 'unduh_folder' berhasil dijadwalkan."
}
```
<!-- /AUTO:scan_pull_zip_response -->
- **Unduh ZIP:** `GET /api/v1/scans/{scan_id}/download` setelah status sesi `selesai`.
- **Pesan sumber setelah penarikan (5.1 & 5.2):** `last_run_message` sumber memuat rincian pindai sesi yang sama **dan** ringkasan tarik, mis. `"Dipindai: 2 halaman, 57 PDF (baru 40, sudah ada 15, mungkin ada 2). Ditarik (knowledge_base): 2 berhasil, 0 duplikat, 0 gagal."` Tujuan ditulis dengan nilai mentah `destination` (`knowledge_base` / `unduh_folder`, label UI di [12.6](#126-tujuan-penarikan-berkas-tujuantarik)).

---

## 6. ALUR 5: UNGGAH BERKAS MANUAL & SINKRONISASI FOLDER LOKAL

### 6.1 Unggah Berkas PDF (Multipart Form Data)
- **Method & Path:** `POST /api/v1/ingest/upload-pdf`
- **Form Data:**
  - `files`: File PDF tunggal atau jamak.
  - `access_classification`: `publik` | `non_publik` (Wajib).
  - `document_role`: `corpus_eksisting` | `draft_kajian` (Wajib).
  - `naming_format`: String dipisah koma (contoh: `"nama,jenis,tahun,bidang"`).
  - `naming_separator`: `" "` | `"_"` | `"-"`.
  - `bidang`: Sektor regulasi. Disimpan sebagai **kode kategori baku** (lihat [12.14](#1214-kode-bidang--sektor-bidang)): `"Perbankan"` → `perbankan`, `"Asuransi"` → `iknb`; nilai yang tidak dikenali disimpan apa adanya.
- **Respons (200 OK):**
<!-- AUTO:upload_pdf_response -->
```json
{
  "message": "Proses unggah selesai: 1 berhasil, 0 duplikat, 0 gagal dari total 1 file.",
  "job_id": 3,
  "job_status": "selesai",
  "total_files": 1,
  "success_count": 1,
  "duplicate_count": 0,
  "duplikat_identitas_count": 0,
  "failed_count": 0,
  "details": [
    {
      "filename": "POJK 10 Tahun 2026 Bank Umum.pdf",
      "status": "success",
      "document_id": 1,
      "duplicate_of_document_id": null,
      "failure_id": null,
      "title": "POJK 10 Tahun 2026 Bank Umum",
      "regulation_number": null,
      "file_size_bytes": 754,
      "file_hash": "2df8e641bbc42600c3546af4f941782fd956cb7fc91e56753f41dfd6a471468d",
      "message": null,
      "error": null,
      "reason_code": null,
      "label_alasan": null,
      "placement": {
        "placed": false,
        "reason": "metadata_belum_cukup",
        "category_path": null,
        "standardized_filename": "POJK 10 Tahun 2026 Bank Umum_NA_2026_perbankan.pdf"
      },
      "peringatan": {
        "kode": "teks_tidak_terbaca",
        "pesan": "Teks berkas tidak terbaca (kemungkinan hasil pindaian). Metadata dan analisa mungkin tidak lengkap."
      }
    }
  ]
}
```
<!-- /AUTO:upload_pdf_response -->
- **Validasi isi berkas** (env `VALIDASI_ISI_REGULASI`, bawaan `true`; `false` = tidak diperiksa): berlaku untuk unggahan manual (`job_type=unggah_manual`, bawaan), untuk `corpus_eksisting` maupun `draft_kajian`. Berkas dari scraping/sinkron/tarik tidak diperiksa. Yang dinilai adalah teks 5 halaman awal + halaman terakhir:
  - **Teks tidak terbaca** (kurang dari 20 kata, mis. hasil pindaian, atau huruf hasil pemetaan font yang rusak): berkas **diterima** (`status: "success"`) dengan `peringatan: {"kode": "teks_tidak_terbaca", "pesan": "Teks berkas tidak terbaca (kemungkinan hasil pindaian). Metadata dan analisa mungkin tidak lengkap."}`.
  - **Lolos** (`peringatan: null`) bila memenuhi salah satu: (A) frasa jenis (PERATURAN, SURAT EDARAN, KEPUTUSAN, UNDANG-UNDANG, …) atau nomor regulasi, **dan** penanda struktur (`Pasal N`, `BAB` romawi, Menimbang, Mengingat, Memutuskan, butir romawi `I. …`); (B) jenis regulasi spesifik (mis. "Peraturan Otoritas Jasa Keuangan") **dan** nomor regulasi (abstrak/FAQ resmi tanpa Pasal); (C) Catatan Dinas/Nota Dinas: frasa "CATATAN DINAS"/"NOTA DINAS" atau nomor `CD-…/…/YYYY`/`ND-…/…/YYYY` (mis. `CD-250/MS.141/2024`), **dan** penanda kop (Yth, Dari, Hal, Perihal, Sifat, Lampiran).
  - **Selain itu ditolak** per berkas: `status: "failed"`, `reason_code: "bukan_dokumen_regulasi"`, `label_alasan: "Bukan dokumen peraturan"`, `error` berisi penyebab dan solusi. Bentuk respons, HTTP 200, dan catatan `ingest_failures` sama dengan `pdf_rusak` (tidak bisa diulang, tanpa karantina); isi berkas tidak dicatat.
- **Duplikat berkas (hash SHA-256 + ukuran sama) per peran dan status.** Satu berkas hanya boleh ada satu baris di `documents` (constraint `uq_documents_hash_size`, global lintas peran dan status aktif), sehingga berkas yang sama tidak pernah dibuat ulang. Hasilnya selalu `status: "duplicate"` dengan `duplicate_of_document_id` = dokumen yang sudah ada; yang berbeda adalah pesan dan tindakan:

  | Unggah sebagai | Dokumen yang sudah ada | Tindakan | `message` (ringkas) |
  |---|---|---|---|
  | `draft_kajian` | draf aktif | tidak ada (perilaku lama) | `Berkas ini sama persis dengan Draft #N (judul) yang sudah ada. Buka draft tersebut untuk melihat hasil analisanya.` |
  | `draft_kajian` | draf **nonaktif**, `duplicate_of_id` kosong | **diaktifkan kembali otomatis** (hanya `job_type=unggah_manual`) | `Berkas ini sama dengan Draft #N yang sebelumnya dinonaktifkan. Draft tersebut diaktifkan kembali; buka hasilnya untuk melanjutkan.` |
  | `draft_kajian` | draf nonaktif karena duplikat identitas (`duplicate_of_id` terisi) | tidak diaktifkan | `… dinonaktifkan karena terdeteksi duplikat identitas dari dokumen #M. Draft tersebut tidak diaktifkan otomatis; …` |
  | `draft_kajian` | dokumen KB (`corpus_eksisting`) | ditolak | `Berkas ini sudah ada di Knowledge Base sebagai dokumen #N (judul). Untuk menganalisanya, buka dokumen tersebut dari Knowledge Base.` (bila nonaktif: `… yang dinonaktifkan (alasan: …). Aktifkan kembali dari Knowledge Base bila diperlukan, …`) |
  | `corpus_eksisting` | draf (`draft_kajian`) | ditolak | `Berkas ini sudah ada sebagai Draft Analisa #N (judul); tidak bisa sekaligus dimasukkan ke Knowledge Base. …` |
  | `corpus_eksisting` | dokumen KB aktif | tidak ada (perilaku lama) | `Dokumen duplikat: hash SHA-256 dan ukuran … sama dengan dokumen ID N (…).` |
  | `corpus_eksisting` | dokumen KB **nonaktif** | **tidak** diaktifkan (keputusan kurasi) | `Berkas ini sama dengan dokumen #N (judul) di Knowledge Base yang dinonaktifkan (alasan: …). Dokumen tersebut tidak diaktifkan otomatis; aktifkan kembali dari Knowledge Base bila diperlukan.` |

  - **Field aditif per berkas** (hanya terisi untuk `status: "duplicate"`, `null` untuk status lain): `duplikat_peran` (`draft_kajian` \| `corpus_eksisting`, peran dokumen yang sudah ada), `duplikat_aktif` (bool, status aktif dokumen itu **sesudah** aktivasi otomatis bila terjadi), `diaktifkan_kembali` (bool, `true` hanya bila unggahan ini mengaktifkan kembali draf). Field lama tidak berubah.
  - **Aktivasi otomatis draf** memakai mekanisme yang sama dengan `PUT /api/v1/documents/{id}/active` (`activate_document`): `is_active=true`, `deactivated_at`/`deactivated_reason`/`deactivated_by` dikosongkan, audit `ACTIVATE_DOCUMENT` dengan `reason: "diaktifkan kembali otomatis karena berkas yang sama diunggah ulang sebagai draf"`, `before`/`after`, plus `otomatis: true`, `pemicu: "unggah_ulang_draf"`, `alasan_nonaktif_sebelumnya`, `nama_berkas_asli`, `job_id`. Sesudahnya `GET /documents/{id}/analisa/riwayat` dan endpoint analisa lain untuk draf itu kembali bisa dibuka.
  - Aktivasi otomatis **hanya** untuk unggah manual draf (`POST /ingest/upload-pdf` dengan `job_type=unggah_manual`). Sinkron folder, tarik kandidat, scraping, dan coba ulang kegagalan memakai aturan pesan yang sama tetapi tidak pernah mengaktifkan dokumen.
  - Aturan yang sama dipakai pada cek ulang race condition (pesan perilaku lama diberi sisipan `(race condition)`).
  - Contoh draf nonaktif yang diaktifkan kembali (`details[0]`):
```json
{
  "filename": "Agustus_03_in.pdf",
  "status": "duplicate",
  "document_id": 1,
  "duplicate_of_document_id": 1,
  "failure_id": 1,
  "title": null,
  "regulation_number": null,
  "file_size_bytes": 437,
  "file_hash": "350a42bdab5cc336ebaf0e0213378dbbddb79984be6ca9c453436cb869cb3bfc",
  "message": "Berkas ini sama dengan Draft #1 yang sebelumnya dinonaktifkan. Draft tersebut diaktifkan kembali; buka hasilnya untuk melanjutkan.",
  "error": null,
  "reason_code": "duplikat",
  "label_alasan": null,
  "placement": null,
  "peringatan": null,
  "duplikat_peran": "draft_kajian",
  "duplikat_aktif": true,
  "diaktifkan_kembali": true
}
```
- **Pratinjau metadata** (`POST /api/v1/documents/extract-metadata`, alias `/api/v1/ingest/extract-metadata`): tidak menolak karena isi; field `bidang` berisi kode kategori baku hasil deteksi sektor (`perbankan`, `pasar-modal`, `iknb`, `teknologi-informasi`, atau `null`); field tambahan `peringatan_isi` = `"bukan_dokumen_regulasi"` | `"teks_tidak_terbaca"` | `null` (tidak ada peringatan, atau validasi isi nonaktif).

### 6.2 Sinkronisasi Folder Lokal
- **Method & Path:** `POST /api/v1/scraping-sources/{source_id}/run`
- **Respons (202 Accepted):**
<!-- AUTO:source_run_response -->
```json
{
  "job_id": 4,
  "status": "antrian",
  "message": "Job sinkronisasi folder ID 4 telah dijadwalkan."
}
```
<!-- /AUTO:source_run_response -->

### 6.3 Daftar Berkas Sumber Folder
- **Method & Path:** `GET /api/v1/scraping-sources/{source_id}/files`
- **Respons (200 OK):**
<!-- AUTO:source_files_response -->
```json
{
  "total": 0,
  "items": []
}
```
<!-- /AUTO:source_files_response -->

---

## 7. ALUR 6: EKSPLORASI KNOWLEDGE BASE & PENCARIAN REGULASI

Pencarian regulasi pada MVP Fase 1 menggunakan **PostgreSQL Full-Text Search** berbasis `tsvector` dan `tsquery` berbobot (`title` [A], `regulation_number` [A], `articles.content_text` [B], `full_text` [C]) serta pencocokan nomor regulasi via indeks trigram GIN. Belum ada pencarian berbasis model vektor atau embedding pada Fase 1.

### 7.1 Daftar, Filter & Pencarian Dokumen KB
- **Method & Path:** `GET /api/v1/documents/`
- **Query Params:**
  - `q` (string, opsional): Kata kunci / frasa teks hukum (contoh: `modal inti bank umum`). Field `highlight` pada respons otomatis terisi cuplikan teks dengan tag `<mark>…</mark>` apabila parameter `q` diisi.
  - `mode` (string, opsional): Mode full-text PostgreSQL: `phrase` (default, frasa berurutan) | `all` (semua kata) | `web` (boolean websearch).
  - `regulation_number` (string, opsional): Pencocokan nomor regulasi via trigram (contoh: `POJK 10/POJK.03/2026`).
  - `regulation_type` (string, opsional): Filter jenis regulasi (contoh: `POJK`, `SEOJK`, `UU`, `PP`).
  - `category_id` (integer, opsional): Filter ID kategori folder KB.
  - `include_subcategories` (boolean, opsional): Sertakan subkategori jika `category_id` diisi (default `true`).
  - `status_keberlakuan` (string / array, opsional): Filter status keberlakuan: `berlaku`, `dicabut`, `diubah`, `tidak_diketahui`.
  - `document_role` (string, opsional): Filter peran dokumen: `corpus_eksisting`, `draft_kajian`.
  - `access_classification` (string, opsional): Filter klasifikasi akses: `publik`, `non_publik`.
  - `processing_status` (string, opsional): Filter status pemrosesan dokumen: `diterima`, `diproses`, `perlu_koreksi`, `terindeks`, `gagal`, `ditolak`.
  - `date_from` (string/date ISO `YYYY-MM-DD`, opsional): Filter tanggal rilis awal inklusif.
  - `date_to` (string/date ISO `YYYY-MM-DD`, opsional): Filter tanggal rilis akhir inklusif.
  - `year` (integer, opsional): Filter tahun rilis regulasi (contoh: `2026`).
  - `bidang` (string, opsional): Filter sektor regulasi, pencocokan sebagian tanpa membedakan huruf besar/kecil (contoh: `perbankan`, `pasar-modal`, `iknb`). Dokumen baru menyimpan kode kategori baku (lihat [12.14](#1214-kode-bidang--sektor-bidang)); data lama yang belum dinormalkan bisa masih berisi label. Label lama juga dicocokkan ke kodenya: `bidang=Pasar Modal` menemukan dokumen ber-`pasar-modal` **dan** dokumen lama ber-"Pasar Modal"; nilai yang tidak dikenali hanya dicocokkan sebagian.
  - `sort` (string, opsional): Pengurutan hasil pencarian: `relevance` (default bila `q` terisi), `release_date_desc` (default bila `q` kosong), `release_date_asc`, `created_desc` (waktu masuk KB terbaru), `created_asc` (waktu masuk KB terlama), `title_asc`.
  - `skip` (integer, opsional): Offset paginasi (default `0`, min `0`).
  - `limit` (integer, opsional): Batas dokumen per halaman (default `20`, min `1`, max `100`).

#### Contoh A: Daftar & Filter Dokumen (Tanpa Parameter `q`)
*Request:* `GET /api/v1/documents/?bidang=Perbankan&skip=0&limit=10`
- **Respons (200 OK):**
<!-- AUTO:documents_list_response -->
```json
{
  "total": 1,
  "items": [
    {
      "id": 1,
      "title": "Penyelenggaraan Usaha Bank Umum",
      "regulation_number": "POJK 10/POJK.03/2026",
      "regulation_type": "POJK",
      "release_date": "2026-03-15",
      "regulation_year": 2026,
      "bidang": "perbankan",
      "access_classification": "publik",
      "document_role": "corpus_eksisting",
      "category_id": 8,
      "category_path": [
        "POJK",
        "2026"
      ],
      "kategori_manual": false,
      "status_keberlakuan": "tidak_diketahui",
      "status_source": null,
      "processing_status": "terindeks",
      "extraction_method": "teks_langsung",
      "file_path_pdf": "kb/POJK/2026/Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
      "file_hash": "2df8e641bbc42600c3546af4f941782fd956cb7fc91e56753f41dfd6a471468d",
      "file_size_bytes": 754,
      "standardized_filename": "Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
      "source_url": null,
      "is_placed": true,
      "is_active": true,
      "deactivated_at": null,
      "deactivated_reason": null,
      "identity_key": null,
      "page_count": 1,
      "duplicate_of_id": null,
      "effective_date": null,
      "is_attachment": false,
      "parent_document_id": null,
      "attachment_label": null,
      "pdf_url": "/api/v1/documents/1/pdf",
      "restricted": false,
      "rank": null,
      "highlight": null,
      "created_at": "2026-10-01T10:00:00Z",
      "updated_at": "2026-10-01T10:00:00Z",
      "persetujuan_publik": null
    }
  ],
  "query": {
    "q": null,
    "mode": "phrase",
    "regulation_number": null,
    "regulation_type": null,
    "category_id": null,
    "include_subcategories": true,
    "status_keberlakuan": null,
    "document_role": null,
    "access_classification": null,
    "processing_status": null,
    "date_from": null,
    "date_to": null,
    "year": null,
    "bidang": "Perbankan",
    "sort": "release_date_desc",
    "include_inactive": false,
    "duplikat": null,
    "lampiran": null,
    "skip": 0,
    "limit": 10
  }
}
```
<!-- /AUTO:documents_list_response -->

#### Contoh B: Pencarian Full-Text & Highlight (Dengan Parameter `q`)
*Request:* `GET /api/v1/documents/?q=modal+inti&bidang=Perbankan`
- **Respons (200 OK):**
<!-- AUTO:documents_search_response -->
```json
{
  "total": 1,
  "items": [
    {
      "id": 1,
      "title": "Penyelenggaraan Usaha Bank Umum",
      "regulation_number": "POJK 10/POJK.03/2026",
      "regulation_type": "POJK",
      "release_date": "2026-03-15",
      "regulation_year": 2026,
      "bidang": "perbankan",
      "access_classification": "publik",
      "document_role": "corpus_eksisting",
      "category_id": 8,
      "category_path": [
        "POJK",
        "2026"
      ],
      "kategori_manual": false,
      "status_keberlakuan": "tidak_diketahui",
      "status_source": null,
      "processing_status": "terindeks",
      "extraction_method": "teks_langsung",
      "file_path_pdf": "kb/POJK/2026/Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
      "file_hash": "2df8e641bbc42600c3546af4f941782fd956cb7fc91e56753f41dfd6a471468d",
      "file_size_bytes": 754,
      "standardized_filename": "Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
      "source_url": null,
      "is_placed": true,
      "is_active": true,
      "deactivated_at": null,
      "deactivated_reason": null,
      "identity_key": null,
      "page_count": 1,
      "duplicate_of_id": null,
      "effective_date": null,
      "is_attachment": false,
      "parent_document_id": null,
      "attachment_label": null,
      "pdf_url": "/api/v1/documents/1/pdf",
      "restricted": false,
      "rank": 0.4,
      "highlight": "Bank Umum adalah bank konvensional dan syariah. BAB II <mark>MODAL</mark> <mark>INTI</mark> Pasal 2: <mark>Modal</mark> <mark>inti</mark> minimum bagi Bank Umum ditetapkan sebesar Rp3.000.000.000.000 (tiga triliun rupiah",
      "created_at": "2026-10-01T10:00:00Z",
      "updated_at": "2026-10-01T10:00:00Z",
      "persetujuan_publik": null
    }
  ],
  "query": {
    "q": "modal inti",
    "mode": "phrase",
    "regulation_number": null,
    "regulation_type": null,
    "category_id": null,
    "include_subcategories": true,
    "status_keberlakuan": null,
    "document_role": null,
    "access_classification": null,
    "processing_status": null,
    "date_from": null,
    "date_to": null,
    "year": null,
    "bidang": "Perbankan",
    "sort": "relevance",
    "include_inactive": false,
    "duplikat": null,
    "lampiran": null,
    "skip": 0,
    "limit": 20
  }
}
```
<!-- /AUTO:documents_search_response -->

---

## 8. ALUR 7: DETAIL DOKUMEN, PEMBACA TEKS & PENAMPIL PDF

### 8.1 Detail Lengkap Dokumen
- **Method & Path:** `GET /api/v1/documents/{document_id}`
- **Respons (200 OK):**
<!-- AUTO:document_detail_response -->
```json
{
  "id": 1,
  "title": "Penyelenggaraan Usaha Bank Umum",
  "regulation_number": "POJK 10/POJK.03/2026",
  "regulation_type": "POJK",
  "release_date": "2026-03-15",
  "effective_date": null,
  "regulation_year": 2026,
  "bidang": "perbankan",
  "naming_format": [
    "nama",
    "jenis",
    "tahun",
    "bidang"
  ],
  "naming_separator": "_",
  "source_url": null,
  "original_filename": "POJK 10 Tahun 2026 Bank Umum.pdf",
  "file_path_pdf": "kb/POJK/2026/Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
  "standardized_filename": "Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
  "access_classification": "publik",
  "document_role": "corpus_eksisting",
  "status_keberlakuan": "tidak_diketahui",
  "status_source": null,
  "is_attachment": false,
  "parent_document_id": null,
  "parent_identity_key": null,
  "attachment_label": null,
  "lampiran": [],
  "induk": null,
  "processing_status": "terindeks",
  "extraction_method": "teks_langsung",
  "extraction_engine": null,
  "category_id": 8,
  "category_path": [
    "POJK",
    "2026"
  ],
  "kategori_manual": false,
  "is_placed": true,
  "job_id": 3,
  "pdf_url": "/api/v1/documents/1/pdf",
  "text_url": "/api/v1/documents/1/text",
  "full_text_length": 338,
  "extraction_confidence": {
    "title": 0.98,
    "bidang": 0.92,
    "release_date": 0.9,
    "regulation_type": 0.95,
    "regulation_number": 0.96
  },
  "low_confidence_fields": [],
  "metadata_corrected_at": null,
  "extracted_at": "2026-10-01T10:00:00Z",
  "created_at": "2026-10-01T10:00:00Z",
  "updated_at": "2026-10-01T10:00:00Z",
  "is_active": true,
  "deactivated_at": null,
  "deactivated_reason": null,
  "identity_key": null,
  "page_count": 1,
  "duplicate_of_id": null,
  "articles": [
    {
      "id": 1,
      "level": "pasal",
      "chapter_title": "BAB I KETENTUAN UMUM",
      "article_number": "Pasal 1",
      "content_text": "Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan Bank Umum adalah bank yang melaksanakan kegiatan usaha secara konvensional dan atau berdasarkan prinsip syariah yang dalam kegiatannya memberikan jasa dalam lalu lintas pembayaran.",
      "order_index": 1,
      "page": null
    },
    {
      "id": 2,
      "level": "pasal",
      "chapter_title": "BAB II MODAL INTI",
      "article_number": "Pasal 2",
      "content_text": "Modal inti minimum bagi Bank Umum ditetapkan paling sedikit sebesar Rp3.000.000.000.000 (tiga triliun rupiah) yang wajib dipenuhi oleh setiap entitas perbankan.",
      "order_index": 2,
      "page": null
    }
  ],
  "legal_references": [],
  "persetujuan_publik": null
}
```
<!-- /AUTO:document_detail_response -->

### 8.2 Membaca Teks Mentah Dokumen
- **Method & Path:** `GET /api/v1/documents/{document_id}/text`
- **Query Params:** `offset` (karakter awal, default `0`), `limit` (panjang karakter, default `20000`, maks `100000`).
- **Respons (200 OK):**
<!-- AUTO:document_text_response -->
```json
{
  "document_id": 1,
  "total_length": 338,
  "offset": 0,
  "limit": 20000,
  "text": "Peraturan Otoritas Jasa Keuangan tentang Penyelenggaraan Usaha Bank Umum. BAB I KETENTUAN UMUM Pasal 1: Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan Bank Umum adalah bank konvensional dan syariah. BAB II MODAL INTI Pasal 2: Modal inti minimum bagi Bank Umum ditetapkan sebesar Rp3.000.000.000.000 (tiga triliun rupiah).",
  "extraction_method": "teks_langsung",
  "extraction_engine": null,
  "extracted_at": "2026-10-01T10:00:00Z"
}
```
<!-- /AUTO:document_text_response -->

### 8.3 Menampilkan Berkas PDF Asli di Browser
- **Method & Path:** `GET /api/v1/documents/{document_id}/pdf`
- **Query Parameter:** `download` (boolean, opsional, default `false`). Jika `true`, header `Content-Disposition` bernilai `attachment` (memicu download berkas langsung). Jika `false`, bernilai `inline` (untuk pratinjau browser).
- **Header Respons:**
  - `Content-Type: application/pdf`
  - `Content-Disposition: inline; filename="Nama Standar.pdf"; filename*=UTF-8''Nama%20Standar.pdf` (atau `attachment; ...` bila `download=true`)
  - `Access-Control-Expose-Headers: Content-Disposition, Content-Length` (dapat diakses frontend via CORS)
- **Integrasi Frontend & Pratinjau:**
  - Dapat langsung dimuat dalam tag `<iframe>`, `<embed>`, `<object>`, atau library PDF viewer seperti `pdf.js` / `@react-pdf-viewer`.
  - Contoh tag HTML:
    ```html
    <iframe src="http://localhost:8000/api/v1/documents/1/pdf" width="100%" height="800px" />
    ```
  - **Membaca Nama Berkas Asli:** Gunakan parsing parameter `filename*` dari header `Content-Disposition` (lihat contoh kode di §1.4).
### 8.4 Riwayat Versi & Relasi Regulasi
- **Method & Path:** `GET /api/v1/documents/{document_id}/versi`
- **Tujuan:** Menampilkan silsilah riwayat versi peraturan (regulasi induk yang diubah, daftar regulasi pengubah terurut kronologis, regulasi pencabut, dan regulasi lain yang dicabut).
- **Proteksi Akses:**
  - Jika dokumen pemanggil berstatus `non_publik` dan autentikasi dinonaktifkan (`auth_enabled=false` dan `protect_non_public_when_auth_disabled=true`), endpoint langsung mengembalikan galat `403 Forbidden`.
  - Jika terdapat dokumen target/relasi yang berstatus `non_publik` di dalam pohon riwayat versi, entri tersebut disamarkan (`document_id: null, judul: null, restricted: true`).
- **Respons (200 OK):**
```json
{
  "document_id": 1,
  "identity_key": "POJK|10|2026",
  "status_keberlakuan": "diubah",
  "status_source": "relasi",
  "induk": [
    {
      "key": "POJK|1|2020",
      "relasi": "mengubah",
      "sebagian": false,
      "perubahan_ke": 2,
      "document_id": 4,
      "judul": "Peraturan Otoritas Jasa Keuangan Nomor 1/POJK.03/2020",
      "pasal_terkait": null
    }
  ],
  "diubah_oleh": [
    {
      "key": "POJK|15|2027",
      "relasi": "mengubah",
      "sebagian": true,
      "perubahan_ke": 1,
      "document_id": 12,
      "judul": "Peraturan Otoritas Jasa Keuangan Nomor 15/POJK.03/2027",
      "pasal_terkait": "Pasal 5"
    }
  ],
  "dicabut_oleh": [],
  "mencabut": [],
  "catatan": "Draft / Rekomendasi — status dihitung dari relasi antarperaturan; periksa teks resmi."
}
```
- **Keterangan Field:**
  - `identity_key`: Kunci kanonik identitas regulasi (`JENIS|NOMOR|TAHUN`, lihat [9.5](#95-deteksi-duplikat-identitas-regulasi-langkah-17)). Bernilai `null` jika nomor dokumen kosong atau tidak terbaca, atau dokumen berupa lampiran.
  - `status_source`: Asal penetapan status keberlakuan (`manual` | `relasi` | `lapisan_data` | `tanggal_berlaku` | `sumber` | `null`). Catatan: status "dihitung dari relasi" hanya berlaku bila status_source = "relasi", dan relasi bergantung pada sinkron dari lapisan data (POST /internal/relations).
  - `status_keterangan`: Kalimat penjelas singkat dalam bahasa Indonesia sesuai status_source.
  - `jumlah_relasi`: Total relasi masuk dan keluar yang ditemukan untuk identity_key dokumen.
  - `identity_key_kosong`: Bernilai true bila dokumen belum memiliki identity_key (relasi tidak dapat dicocokkan).
  - `induk`: Regulasi induk yang diubah oleh dokumen ini (bila dokumen ini merupakan regulasi perubahan).
  - `diubah_oleh`: Seluruh regulasi yang mengubah dokumen ini, terurut kronologis dari yang terlama.
  - `dicabut_oleh`: Seluruh regulasi yang mencabut dokumen ini.
  - `mencabut`: Seluruh regulasi terdahulu yang dicabut oleh dokumen ini.
  - `perubahan_ke`: Urutan perubahan regulasi secara kronologis (`1` untuk perubahan pertama, `2` untuk perubahan kedua, dst).

### 8.5 Penautan Lampiran & Tanggal Berlaku Regulasi

#### A. Tanggal Mulai Berlaku (`effective_date`)
- **Format:** `YYYY-MM-DD` (ISO Date) atau `null`.
- **Aturan Status Otomatis (Aturan 5a):**
  - Jika suatu dokumen tidak memiliki relasi pencabutan/pengubahan aktif, berstatus sumber `relasi`, `tanggal_berlaku`, atau belum ditentukan (`null`):
    - Bila `effective_date > hari ini` (tanggal berlaku di masa depan): sistem menetapkan `status_keberlakuan = "belum_berlaku"` dengan `status_source = "tanggal_berlaku"` dan `rule = "belum_berlaku"`.
    - Bila `effective_date <= hari ini`: sistem menetapkan `status_keberlakuan = "berlaku"` dengan `status_source = "tanggal_berlaku"`.
  - Jika terdapat relasi masuk yang cocok (misalnya dicabut atau diubah oleh regulasi lain), aturan relasi tetap diutamakan (menang atas tanggal berlaku).
- Dokumen dengan status manual (`status_source = "manual"`) atau berasal dari lapisan data (`status_source = "lapisan_data"`) tidak akan ditimpa oleh aturan ini.
- `recompute_status` dieksekusi secara otomatis saat `effective_date` diperbarui lewat PATCH extraction worker maupun koreksi metadata pengguna.

#### B. Dokumen Lampiran (`is_attachment`)
- **Karakteristik Lampiran:**
  - `is_attachment = true`.
  - Tidak memiliki `identity_key` sendiri (`identity_key = null`) untuk mencegah tabrakan identitas dengan regulasi induk yang bernomor sama.
  - Diabaikan dari pemeriksaan duplikasi regulasi (`check_identity_duplicate`).
  - `parent_identity_key`: Kunci identitas regulasi induk (misal: `"POJK|91|2026"`). Digunakan untuk penautan otomatis saat dokumen induk masuk kemudian (`link_pending_children`).
  - `parent_document_id`: ID dokumen regulasi induk di Knowledge Base jika sudah tertaut.
  - `attachment_label`: Label penanda lampiran, misal `"Lampiran I"`, `"Lampiran II"`, `"Abstrak"`, `"FAQ"`.
- **Sumber penanda lampiran:** `doc_kind` kandidat saat tarik ke KB (`abstrak`/`faq`/`lampiran`, lihat 5.1), heuristik judul/nama berkas yang diawali `LAMPIRAN` (unggah manual, sinkron folder), `lampiran_dari` dari lapisan data, atau koreksi metadata manual.
- **Pemulihan data lama (`scripts/pulihkan_lampiran_duplikat.py`):** abstrak/FAQ/lampiran yang dulu dinonaktifkan sebagai `duplikat_identitas` dipulihkan menjadi lampiran pemenangnya. Bawaan **dry-run** (transaksi READ ONLY, hanya mencetak rencana per kelompok = id dokumen pemenang). Mengubah data hanya dengan `--terapkan`, dan **hanya setelah disetujui**; batasi dengan `--kelompok <id pemenang>` (alias `--id-induk`); `--csv <path>` menulis daftar yang sama ke CSV. Daftar per kelompok (id pemenang, kunci identitas) lalu per dokumen: id, judul (80 karakter), halaman, hash pendek, `doc_kind` asal, dan rencana `PULIHKAN sebagai Abstrak/FAQ/Lampiran …`, `MANUAL`, atau `BIARKAN` (salinan identik, hash sama dengan pemenang). Yang dipulihkan otomatis hanya sasaran ber-`doc_kind` abstrak/faq/lampiran dengan pemenang dokumen utama; kelompok dengan lebih dari satu dokumen utama, pemenang non-utama, atau `doc_kind` tidak diketahui hanya dilaporkan untuk diputuskan manual. Sebagai pengaman, sasaran abstrak/faq/lampiran yang judulnya tidak mirip judul pemenang (kemiripan < 0.85, `AMBANG_JUDUL`) menjadi `MANUAL` dengan keterangan "judul berbeda dari pemenang (kemiripan x.xx); periksa metadata nomor/jenis", bukan dipulihkan otomatis. Setiap pemulihan dicatat di audit `ACTIVATE_DOCUMENT`; berkas PDF tidak dipindah. Skrip hanya memakai modul yang sudah ada sebelum perubahan ini, sehingga bisa disalin ke container backend versi lama dan dijalankan sebelum deploy.
- **Hierarki pada Respons `GET /api/v1/documents/{id}`:**
  - **Dokumen Induk:** Menyertakan array `lampiran`:
    ```json
    "lampiran": [
      {
        "document_id": 88,
        "title": "LAMPIRAN I PERATURAN OTORITAS JASA KEUANGAN NOMOR 91/POJK.03/2026 ...",
        "attachment_label": "Lampiran I"
      }
    ]
    ```
  - **Dokumen Lampiran:** Menyertakan objek `induk`:
    ```json
    "induk": {
      "document_id": 71,
      "title": "Peraturan Otoritas Jasa Keuangan Nomor 91/POJK.03/2026 ...",
      "status_keberlakuan": "berlaku"
    }
    ```
    *(Bernilai `null` jika bukan lampiran, induk belum terdaftar di KB, atau induk berklasifikasi non-publik saat mode lindung aktif).*
- **Filter Pencarian:**
  - `GET /api/v1/documents/?lampiran=true` untuk menampilkan hanya dokumen lampiran.
### 8.6 Perbandingan Hasil Analisa Deterministik vs AI (US-05)
- **Method & Path:** `GET /api/v1/documents/{document_id}/analisa/banding`
- **Tujuan:** Menampilkan hasil analisa deterministik dan hasil AI secara berdampingan untuk perbandingan komparatif (US-05 #49).
- **Perilaku Endpoint:**
  - Data **hanya dibaca dari penyimpanan lokal** (tabel `analysis_results`), tanpa memicu panggilan kalkulasi ke layanan ML.
  - Bila salah satu atau kedua mode belum pernah dianalisa, nilai slot tersebut adalah `null`.
  - Tanda `"basi": true` otomatis disematkan jika sidik jari dokumen (`file_hash` atau `extracted_at`) telah berubah sejak analisa tersebut disimpan.
  - Hasil analisa tersimpan selalu melewati penyaringan rujukan dinamis (`saring_rujukan`), sehingga rujukan ke dokumen yang kemudian dinonaktifkan tidak akan bocor.
- **Proteksi Akses:**
  - Mengembalikan `404` jika dokumen tidak ditemukan atau berstatus nonaktif.
  - Mengembalikan `403` jika dokumen berklasifikasi `non_publik` saat mode lindung aktif tanpa login.
- **Respons (200 OK):**
```json
{
  "document_id": 71,
  "deterministik": {
    "dibuat": "2026-10-17T10:00:00Z",
    "basi": false,
    "ml_version": "v1.2.0",
    "hasil": {
      "mode_dipakai": "deterministik",
      "ringkasan": "Ringkasan regulasi berbasis pola deterministik...",
      "poin_kunci": [
        "Kewajiban pelaporan berkala perbankan",
        "Batas waktu penyampaian laporan"
      ],
      "rujukan_hukum": [
        {
          "teks": "Pasal 5 POJK 1/2020",
          "document_id": 12,
          "judul": "POJK Nomor 1 Tahun 2020"
        }
      ]
    }
  },
  "ai": null,
  "catatan": "Draft / Rekomendasi — hasil AI tidak menggantikan hasil deterministik; bandingkan keduanya."
}
```

### 8.7 Riwayat Eksekusi Analisa (US-10)

Mendukung penelusuran riwayat analisa dan harmonisasi dokumen (US-10 #56). Setiap eksekusi yang lolos pemeriksaan akses tercatat secara *append-only* (input, mode diminta/dipakai, versi aturan/ML, status HTTP, durasi, dan output).

#### 8.7.1 Daftar Riwayat Eksekusi Analisa
- **Method & Path:** `GET /api/v1/documents/{document_id}/analisa/riwayat`
- **Query Parameters:**
  - `kind` (opsional): Filter jenis analisa (`analisa` atau `harmonisasi`).
  - `mode` (opsional): Filter mode yang dipakai (`deterministik` atau `ai`).
  - `skip` (opsional, default: `0`): Offset paginasi.
  - `limit` (opsional, default: `20`, maks: `100`): Batas jumlah item per halaman.
- **Urutan:** Terbaru dahulu berdasarkan urutan pembuatan (`id DESC`). `dibuat` (`created_at`) adalah waktu awal transaksi penyimpanan, sehingga run yang menunggu layanan analisa bisa bercap waktu sedikit lebih awal daripada run sebelumnya; urutan tetap mengikuti urutan pembuatan.
- **Proteksi Akses:**
  - `404 Not Found`: Dokumen tidak ditemukan atau berstatus nonaktif.
  - `403 Forbidden`: Dokumen non-publik saat mode lindung aktif tanpa login.
- **Respons (200 OK):**
```json
{
  "document_id": 12,
  "total": 3,
  "items": [
    {
      "run_id": 45,
      "kind": "analisa",
      "dibuat": "2026-10-18T02:00:00Z",
      "oleh": "analis_hukum",
      "mode_diminta": "ai",
      "mode_dipakai": "deterministik",
      "sumber": "ml",
      "segar": true,
      "http_status": 200,
      "error_code": null,
      "ml_version": "v1.2.0-rules",
      "params": {
        "mode": "ai"
      },
      "result_hash": "a1b2c3d4e5f67890abcdef1234567890abcdef1234567890abcdef1234567890",
      "ringkasan_output": {
        "jumlah_poin": 12,
        "kata_ringkasan": 150,
        "waktu_ms": 1830
      },
      "duration_ms": 1830,
      "fingerprint_sama_dengan_sekarang": true
    }
  ],
  "catatan": "Draft / Rekomendasi — riwayat eksekusi analisa untuk penelusuran."
}
```

#### 8.7.2 Detail Riwayat Eksekusi Analisa
- **Method & Path:** `GET /api/v1/documents/{document_id}/analisa/riwayat/{run_id}`
- **Perilaku Endpoint:**
  - Menampilkan seluruh atribut eksekusi beserta output lengkap (`hasil`).
  - Bila eksekusi bersumber dari cache (`sumber = "cache"` atau `"cache_basi"`), isi `hasil` otomatis diresolusi dari eksekusi `sumber = "ml"` paling awal yang memiliki `result_hash` yang sama.
  - Field `hasil` selalu disaring melalui `saring_rujukan` menggunakan himpunan dokumen yang diizinkan saat ini.
  - Menyertakan field petunjuk `cara_ulang` agar pengguna dapat mengulang eksekusi tersebut dengan mudah di antarmuka frontend.
- **Proteksi Akses:**
  - `404 Not Found`: Dokumen tidak ditemukan, nonaktif, atau `run_id` tidak valid / bukan milik dokumen tersebut.
  - `403 Forbidden`: Dokumen non-publik saat mode lindung aktif tanpa login.
- **Respons (200 OK):**
```json
{
  "run_id": 45,
  "kind": "analisa",
  "dibuat": "2026-10-18T02:00:00Z",
  "oleh": "analis_hukum",
  "mode_diminta": "ai",
  "mode_dipakai": "deterministik",
  "sumber": "ml",
  "segar": true,
  "http_status": 200,
  "error_code": null,
  "ml_version": "v1.2.0-rules",
  "params": {
    "mode": "ai"
  },
  "result_hash": "a1b2c3d4e5f67890abcdef1234567890abcdef1234567890abcdef1234567890",
  "ringkasan_output": {
    "jumlah_poin": 12,
    "kata_ringkasan": 150,
    "waktu_ms": 1830
  },
  "duration_ms": 1830,
  "fingerprint_sama_dengan_sekarang": true,
  "hasil": {
    "mode_dipakai": "deterministik",
    "ringkasan": "Ringkasan dokumen regulasi...",
    "poin_kunci": ["Poin 1", "Poin 2"],
    "disaring_backend": 0
  },
  "cara_ulang": "GET /api/v1/ml/analisa/12?mode=ai&segar=true",
  "catatan": "Draft / Rekomendasi — riwayat eksekusi analisa untuk penelusuran."
}
```

### 8.8 Ekspor Hasil Analisa (US-40)

- **Method & Path:** `GET /api/v1/documents/{document_id}/analisa/ekspor`
- **Tujuan:** Mengekspor hasil analisa regulasi (summary, Key Takeaways, rujukan pasal, metadata) ke berkas DOCX, CSV, atau JSON langsung dari data lokal tanpa memanggil layanan ML (US-40 #62).
- **Query Parameters:**
  - `format` (opsional, default: `docx`): Format berkas ekspor (`docx`, `csv`, atau `json`).
  - `mode` (opsional, default: `deterministik`): Mode analisa (`deterministik` atau `ai`). Digunakan bila `run_id` tidak diisi.
  - `run_id` (opsional): ID eksekusi tertentu dari riwayat analisa (`analysis_runs`). Bila diisi, hasil diambil dari eksekusi tersebut (mendukung resolusi cache lewat `result_hash`).
- **Proteksi Akses:**
  - `404 Not Found`: Dokumen tidak ditemukan atau berstatus nonaktif.
  - `403 Forbidden`: Dokumen non-publik saat mode lindung aktif tanpa login.
  - `404 Not Found` dengan `{"code": "belum_dianalisa"}`: Dokumen belum pernah dianalisa pada mode tersebut (bila `run_id` tidak diisi).
  - `404 Not Found` dengan `{"code": "hasil_tidak_tersedia"}`: Run ID yang diminta berstatus gagal atau output tidak tersedia.
- **Nama Berkas & Header:**
  - Format nama: `analisa_{jenis}_{nomor}_{tahun}_{mode}.{ext}` (dari identitas dokumen). Bila kosong, fallback ke `analisa_dokumen_{document_id}_{mode}.{ext}`.
  - Dikirim melalui header `Content-Disposition` dengan format RFC 5987 (`filename="..."` dan `filename*=UTF-8''...`).
- **Audit:**
  - Mencatat aksi audit `EXPORT_ANALYSIS` dengan detail `{"format", "mode", "run_id", "basi"}`.
- **Format Respons:**
  - `docx`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document` (memuat label draf, tabel identitas, tabel eksekusi, ringkasan, Key Takeaways, dasar hukum, sanksi, dan catatan kaki).
  - `csv`: `text/csv; charset=utf-8` dengan UTF-8 BOM (`bagian,urutan,kategori,pasal_rujukan,halaman,teks,parafrase`).
  - `json`: `application/json` (`{"label": "Draft / Rekomendasi", "document_id": ..., "mode_dipakai": "...", "run_id": ..., "basi": ..., "dibuat": "...", "diekspor": "...", "hasil": { ... }}`).

---

### 8.6 Kemiripan Draft Berulang & Perbandingan Per Pasal (Langkah 30)
- **Method & Path:** `GET /api/v1/documents/{document_id}/kemiripan-draft`
- **Tujuan:** Mendeteksi draft kajian sebelumnya yang mirip dengan draf yang sedang dikaji, mengukur persentase kemiripan, dan membandingkan perbedaan per pasal antara versi draf terbaru dan draf terdahulu (Weekly #7 Keputusan No. 6).
- **Parameter Query:**
  - `ambang` (opsional, float 0–100): Ambang batas kemiripan (persen). Default diambil dari konfigurasi backend (`settings.draft_kemiripan_ambang = 80.0`). Ambang ini dapat diatur sesuai kebutuhan UI/pengguna.
  - `limit` (opsional, int 1–20, default: 5): Jumlah maksimal draft mirip yang dikembalikan dalam daftar `draft_mirip`.
- **Hak Akses & Izin:**
  - Memerlukan izin `KB_BACA` (peran `analis` atau `admin_kb`).
  - Dokumen target divalidasi dengan `check_non_public_access`. Dokumen non-publik memerlukan otentikasi login aktif (`403 Forbidden`).
  - Read-only: tidak mengubah basis data dan tidak mencatat entri audit log.
- **Validasi Dokumen:**
  - `404 Not Found`: Dokumen tidak ditemukan.
  - `422 Unprocessable Entity`: Dokumen bukan berperan sebagai `draft_kajian` (`"Kemiripan draft hanya untuk dokumen draft kajian"`).
  - `409 Conflict`: Dokumen draf belum selesai diekstraksi (`full_text` null atau kosong, `"Draft belum selesai diekstraksi"`).
- **Cara Perhitungan Kemiripan:**
  1. **Kandidat Pembanding:** Disaring dari dokumen aktif lain dengan `document_role = draft_kajian` yang memiliki `full_text`, disaring sesuai hak akses pengguna (`allowed_document_ids` / klasifikasi akses publik/non-publik), dan dibatasi maksimal 200 dokumen draf terbaru menurut `created_at`. Dokumen non-publik tidak akan bocor ke pengguna tanpa hak akses.
  2. **Batas Atas Cepat (Length Pruning):** Dihitung min(|A|,|B|) / max(|A|,|B|) * 100. Bila batas atas teoretis ini kurang dari `ambang`, perhitungan penuh Jaccard shingle dilewati demi efisiensi query dan CPU.
  3. **Jaccard Shingling (5-gram):** Teks dinormalisasi (huruf kecil, nomor halaman mandiri dibuang, tanda baca dihilangkan, spasi dirapikan). Kata-kata di-hash ke 5-gram `crc32` (atau himpunan kata bila < 5 kata). Kemiripan dihitung:
     persen = (|A ∩ B| / |A ∪ B|) * 100%
     dibulatkan ke 1 desimal.
- **Arti Status Kemiripan:**
  - `identik`: Persentase kemiripan >= 99.5%.
  - `sangat_mirip`: Persentase kemiripan >= ambang (default 80.0%).
- **Perilaku Berkas Byte-Identik (Duplikasi SHA-256):**
  - Berkas PDF yang byte-nya identik (SHA-256 dan ukuran sama) tetap ditolak pada saat unggah (`duplicate_count = 1`), membawa `duplicate_of_document_id`. Frontend diarahkan membuka analisa draf sebelumnya lewat `duplicate_of_document_id` tersebut.
  - Bila draf sebelumnya **nonaktif** (bukan karena duplikat identitas), unggah manual draf mengaktifkannya kembali otomatis (`diaktifkan_kembali: true`) sehingga analisa draf itu bisa langsung dibuka. Bila berkas sudah ada sebagai dokumen Knowledge Base, `duplikat_peran = "corpus_eksisting"`: dokumen itu bukan draf, buka dari Knowledge Base. Rincian lihat [6.1](#61-unggah-berkas-pdf-multipart-form-data).
  - Endpoint `kemiripan-draft` menangani kasus draf berulang yang teksnya telah mengalami revisi (byte PDF berbeda namun isi substansinya mirip/berkesinambungan).
- **Kandidat Terdekat & Perbandingan Per Pasal:**
  - `terdekat`: Selalu memuat kandidat dengan persentase tertinggi (walaupun < ambang) agar UI dapat menginformasikan "paling mirip X%". Bernilai `null` hanya jika tidak ada draf lain sama sekali.
  - `per_pasal`: Dihitung otomatis terhadap draf `terdekat` apabila persentase kemiripan `terdekat` >= ambang.
  - Menggunakan tabel `articles` tingkat pasal (`parent_id IS NULL`). Status per pasal:
    - `sama`: Nomor pasal sama, teks ternormalisasi identik.
    - `berubah`: Nomor pasal sama, teks berbeda (disertai `persen` kemiripan pasal).
    - `baru`: Pasal hanya ada di draf baru.
    - `dihapus`: Pasal hanya ada di draf lama.
  - Jika salah satu draf belum memiliki ekstraksi pasal di tabel `articles`, field `per_pasal` bernilai `null` disertai `catatan: "perbandingan per pasal belum tersedia (pasal belum dipecah)"`.
- **Contoh Respons (200 OK):**
```json
{
  "document_id": 210,
  "ambang": 80.0,
  "dibandingkan": 37,
  "draft_mirip": [
    {
      "document_id": 198,
      "judul": "RPOJK Penyelenggaraan Usaha Bank Syariah V1",
      "diunggah": "2026-10-29T09:12:00Z",
      "persen": 93.4,
      "status": "sangat_mirip"
    }
  ],
  "terdekat": {
    "document_id": 198,
    "persen": 93.4
  },
  "per_pasal": {
    "dibanding_dengan": 198,
    "ringkas": {
      "sama": 30,
      "berubah": 5,
      "baru": 2,
      "dihapus": 1
    },
    "pasal": [
      {
        "pasal": "Pasal 1",
        "status": "sama"
      },
      {
        "pasal": "Pasal 2",
        "status": "berubah",
        "persen": 71.2
      },
      {
        "pasal": "Pasal 3",
        "status": "dihapus"
      },
      {
        "pasal": "Pasal 5",
        "status": "baru"
      }
    ]
  },
  "catatan": null
}
```

---

## 9. ALUR 8: KURASI & KOREKSI METADATA SERTA ANTREAN PENANGANAN GAGAL

### 9.1 Koreksi Metadata Dokumen
- **Method & Path:** `PATCH /api/v1/documents/{document_id}/metadata`
- **Body:** Mendukung pembaruan `title`, `regulation_number`, `regulation_type`, `release_date`, `effective_date`, `bidang`, `category_id`, `status_keberlakuan`, `access_classification`, `document_role`, `is_attachment`, `parent_document_id`, `attachment_label`.
- **`bidang`:** dinormalkan ke kode kategori baku (lihat [12.14](#1214-kode-bidang--sektor-bidang)); bila nilai tersimpan sudah berupa kode, mengirim labelnya (`"IKNB"` untuk `iknb`) tidak tercatat sebagai perubahan. String kosong/spasi disimpan `null`.
- **Identitas, status, dan relasi dihitung ulang:** bila `regulation_type`, `regulation_number`, atau `regulation_year` berubah, `identity_key` dibentuk ulang dengan aturan kanonik (lihat [9.5](#95-deteksi-duplikat-identitas-regulasi-langkah-17)) untuk SEMUA jenis (bukan hanya OJK). Sesudah itu cek duplikat identitas dijalankan, `status_keberlakuan` dihitung ulang dari relasi yang menunjuk kunci baru, dan `GET /documents/{id}/versi` langsung memuat relasinya (`identity_key_kosong: false`). Perubahan `identity_key` (termasuk dari/ke `null`) dicatat di audit `UPDATE_METADATA` (`detail.before.identity_key` / `detail.after.identity_key`) dan log INFO `[Identitas]`; `identity_key` tidak masuk `changed_fields`.
- **Validasi Khusus Lampiran:**
  - `parent_document_id` harus dokumen yang ada, bukan dirinya sendiri, dan bukan merupakan dokumen lampiran lain (HTTP 422 bila melanggar).
  - Jika `is_attachment = false`, sistem otomatis mengosongkan `parent_document_id`, `parent_identity_key`, dan `attachment_label`.
- **Penanda `kategori_manual`:** Item daftar/pencarian dokumen, detail dokumen, dan respons PATCH metadata menyertakan atribut boolean `"kategori_manual": true|false`.
- **Blok `placement` Eksplisit:**
  - Bila salah satu field penempatan berubah dan metadata lengkap (`is_sufficient: true`): berkas dipindah fisik dan `placement` memuat detail `{placed: true, reason: ..., old_path: ..., new_path: ...}`.
  - Bila field penempatan berubah tetapi metadata belum cukup (`is_sufficient: false`): berkas tidak dipindah dan menghasilkan status eksplisit:
    `placement = {"placed": false, "reason": "metadata_belum_cukup", "category_id": <id>, "category_path": [...]}`.
  - Bila tidak ada field penempatan yang berubah: `placement` bernilai `null`.
- **Respons (200 OK):**
<!-- AUTO:document_patch_metadata_response -->
```json
{
  "id": 1,
  "title": "Penyelenggaraan Usaha Bank Umum Terkoreksi",
  "regulation_number": "POJK 10/POJK.03/2026",
  "regulation_type": "POJK",
  "release_date": "2026-03-15",
  "effective_date": null,
  "regulation_year": 2026,
  "bidang": "perbankan",
  "naming_format": [
    "nama",
    "jenis",
    "tahun",
    "bidang"
  ],
  "naming_separator": "_",
  "source_url": null,
  "original_filename": "POJK 10 Tahun 2026 Bank Umum.pdf",
  "file_path_pdf": "kb/POJK/2026/Penyelenggaraan Usaha Bank Umum Terkoreksi_POJK_2026_perbankan.pdf",
  "standardized_filename": "Penyelenggaraan Usaha Bank Umum Terkoreksi_POJK_2026_perbankan.pdf",
  "access_classification": "publik",
  "document_role": "corpus_eksisting",
  "status_keberlakuan": "tidak_diketahui",
  "status_source": null,
  "is_attachment": false,
  "parent_document_id": null,
  "parent_identity_key": null,
  "attachment_label": null,
  "lampiran": [],
  "induk": null,
  "processing_status": "terindeks",
  "extraction_method": "teks_langsung",
  "extraction_engine": null,
  "category_id": 8,
  "category_path": [
    "POJK",
    "2026"
  ],
  "is_placed": true,
  "kategori_manual": false,
  "job_id": 3,
  "pdf_url": "/api/v1/documents/1/pdf",
  "text_url": "/api/v1/documents/1/text",
  "full_text_length": 338,
  "extraction_confidence": {
    "title": 0.98,
    "bidang": 0.92,
    "release_date": 0.9,
    "regulation_type": 0.95,
    "regulation_number": 0.96
  },
  "low_confidence_fields": [],
  "metadata_corrected_at": "2026-10-01T10:00:00Z",
  "extracted_at": "2026-10-01T10:00:00Z",
  "created_at": "2026-10-01T10:00:00Z",
  "updated_at": "2026-10-01T10:00:00Z",
  "is_active": true,
  "deactivated_at": null,
  "deactivated_reason": null,
  "identity_key": null,
  "page_count": 1,
  "duplicate_of_id": null,
  "changed_fields": [
    "title"
  ],
  "placement": {
    "document_id": 1,
    "placed": true,
    "reason": "relokasi",
    "old_path": "kb/POJK/2026/Penyelenggaraan Usaha Bank Umum_POJK_2026_perbankan.pdf",
    "new_path": "kb/POJK/2026/Penyelenggaraan Usaha Bank Umum Terkoreksi_POJK_2026_perbankan.pdf",
    "category_id": 8,
    "category_path": [
      "POJK",
      "2026"
    ]
  },
  "duplikat": null,
  "persetujuan_publik": null,
  "articles": [
    {
      "id": 1,
      "level": "pasal",
      "chapter_title": "BAB I KETENTUAN UMUM",
      "article_number": "Pasal 1",
      "content_text": "Dalam Peraturan Otoritas Jasa Keuangan ini yang dimaksud dengan Bank Umum adalah bank yang melaksanakan kegiatan usaha secara konvensional dan atau berdasarkan prinsip syariah yang dalam kegiatannya memberikan jasa dalam lalu lintas pembayaran.",
      "order_index": 1,
      "page": null
    },
    {
      "id": 2,
      "level": "pasal",
      "chapter_title": "BAB II MODAL INTI",
      "article_number": "Pasal 2",
      "content_text": "Modal inti minimum bagi Bank Umum ditetapkan paling sedikit sebesar Rp3.000.000.000.000 (tiga triliun rupiah) yang wajib dipenuhi oleh setiap entitas perbankan.",
      "order_index": 2,
      "page": null
    }
  ],
  "legal_references": []
}
```
<!-- /AUTO:document_patch_metadata_response -->

### 9.2 Daftar Antrean Gagal (Ingest Failures)
- **Method & Path:** `GET /api/v1/ingest/failures`
- **Query Params:** `job_id`, `failure_type`, `reason_code` (opsional, dapat diulang, misal `?reason_code=teks_kosong&reason_code=teks_kosong_ocr`), `source_id` (opsional, filter sumber scraping via job atau scan candidate), `tanpa_sumber` (opsional, boolean: jika `true`, hanya menampilkan kegagalan unggah manual tanpa sumber scraping; mengirim `tanpa_sumber=true` bersama `source_id` menghasilkan HTTP 422), `follow_up_status` (`belum_ditangani`, `diproses_ulang`, `diabaikan`, `all`), `include_duplicates` (`false`), `skip` (`0`), `limit` (`50`).
- **Daftar Kode Alasan Kegagalan (`reason_code`):**
  - `format_tidak_didukung`: Berkas bukan format PDF yang valid: ekstensi bukan `.pdf`, isi tanpa penanda `%PDF-`, atau isi berupa program/arsip yang diganti nama menjadi `.pdf` (mis. `.exe`, skrip, `.zip`, `.docx`), termasuk bila `%PDF-` diselipkan setelahnya.
  - `pdf_rusak`: Berkas PDF rusak, corrupt, stream terputus, atau tidak memiliki halaman valid (`FileRejectCode.pdf_rusak`).
  - `pdf_terenkripsi`: Berkas PDF dilindungi kata sandi pengguna / user password (`FileRejectCode.pdf_terenkripsi`).
  - `pdf_tidak_aman`: PDF dapat dibuka, tetapi memuat perintah menjalankan program (aksi `/Launch`) atau menyisipkan berkas program (`FileRejectCode.pdf_tidak_aman`). `label_alasan`: "PDF tidak aman"; `failure_type` tetap `format_tidak_didukung`, tidak bisa diulang, tanpa karantina. PDF ber-JavaScript dan PDF dengan sisipan dokumen biasa (`.pdf`, `.docx`, `.xlsx`, gambar) tetap diterima.
  - `bukan_dokumen_regulasi`: Unggahan manual yang teksnya terbaca tetapi tanpa penanda dokumen peraturan maupun Catatan/Nota Dinas (`FileRejectCode.bukan_dokumen_regulasi`; lihat 6.1).
  - `teks_kosong`: Ekstraksi teks reguler menghasilkan teks kosong atau hanya spasi (perlu tinjauan manual atau proses ulang OCR).
  - `teks_kosong_ocr`: Ekstraksi OCR tidak menghasilkan teks (kemungkinan hasil pindai buram).
  - `ocr_timeout`: Batas waktu eksekusi worker OCR terlampaui.
  - `duplikat`: Berkas terdeteksi identik/duplikat dengan dokumen yang telah ada.
- **Respons (200 OK):**
<!-- AUTO:failures_list_response -->
```json
{
  "total": 2,
  "items": [
    {
      "id": 2,
      "job_id": 6,
      "original_filename": "NA Regulasi_Retry_2026 2026.pdf",
      "source_url": null,
      "failure_type": "ekstraksi_gagal",
      "reason_code": "ocr_timeout",
      "label_alasan": "ocr_timeout",
      "message": "Proses OCR timeout saat ekstraksi berkas.",
      "is_retryable": true,
      "quarantine_path": null,
      "file_hash": "1b8a579c5d1442d53c966ad651fefeb84b2fcb3f35c9e18cb9b5cc791c1ca298",
      "file_size_bytes": 451,
      "duplicate_of_document_id": null,
      "duplicate_of_document": null,
      "ingest_options": {},
      "follow_up_status": "belum_ditangani",
      "attempt_count": 0,
      "last_retry_at": null,
      "last_retry_job_id": null,
      "resolved_document_id": null,
      "handled_by_user_id": null,
      "handling_note": null,
      "created_at": "2026-10-01T10:00:00Z",
      "updated_at": "2026-10-01T10:00:00Z"
    },
    {
      "id": 1,
      "job_id": 5,
      "original_filename": "Peraturan_Rusak_2026.pdf",
      "source_url": null,
      "failure_type": "format_tidak_didukung",
      "reason_code": "format_tidak_didukung",
      "label_alasan": "Format tidak didukung",
      "message": "Isi berkas bukan PDF yang valid meskipun berekstensi .pdf.",
      "is_retryable": false,
      "quarantine_path": null,
      "file_hash": "df3a7b99e39e3c376acdc68a06f7335a7ff7246596c9ac32c40836c74d891a7e",
      "file_size_bytes": 26,
      "duplicate_of_document_id": null,
      "duplicate_of_document": null,
      "ingest_options": {
        "metadata": {
          "title": null,
          "release_date": null,
          "regulation_type": null,
          "regulation_number": null
        },
        "category_id": null,
        "document_role": "corpus_eksisting",
        "access_classification": "publik"
      },
      "follow_up_status": "belum_ditangani",
      "attempt_count": 0,
      "last_retry_at": null,
      "last_retry_job_id": null,
      "resolved_document_id": null,
      "handled_by_user_id": null,
      "handling_note": null,
      "created_at": "2026-10-01T10:00:00Z",
      "updated_at": "2026-10-01T10:00:00Z"
    }
  ]
}
```
<!-- /AUTO:failures_list_response -->

### 9.3 Mencoba Ulang (Retry) Berkas Gagal
- **Method & Path:** `POST /api/v1/ingest/failures/{failure_id}/retry`
- **Respons (200 OK):**
<!-- AUTO:failure_retry_response -->
```json
{
  "failure": {
    "id": 2,
    "job_id": 6,
    "original_filename": "NA Regulasi_Retry_2026 2026.pdf",
    "source_url": null,
    "failure_type": "ekstraksi_gagal",
    "reason_code": "ocr_timeout",
    "label_alasan": "ocr_timeout",
    "message": "Proses OCR timeout saat ekstraksi berkas.",
    "is_retryable": true,
    "quarantine_path": null,
    "file_hash": "1b8a579c5d1442d53c966ad651fefeb84b2fcb3f35c9e18cb9b5cc791c1ca298",
    "file_size_bytes": 451,
    "duplicate_of_document_id": null,
    "duplicate_of_document": null,
    "ingest_options": {},
    "follow_up_status": "diproses_ulang",
    "attempt_count": 1,
    "last_retry_at": "2026-10-01T10:00:00Z",
    "last_retry_job_id": null,
    "resolved_document_id": null,
    "handled_by_user_id": null,
    "handling_note": null,
    "created_at": "2026-10-01T10:00:00Z",
    "updated_at": "2026-10-01T10:00:00Z"
  },
  "outcome": "requeued",
  "document_id": 2,
  "job_id": 6,
  "message": "Dokumen ID 2 berhasil di-antrekan ulang untuk ekstraksi."
}
```
<!-- /AUTO:failure_retry_response -->

### 9.4 Mengabaikan (Ignore) Berkas Gagal
- **Method & Path:** `PATCH /api/v1/ingest/failures/{failure_id}`
- **Body:** `{"follow_up_status": "diabaikan", "handling_note": "Catatan alasan pengabaian"}`
- **Respons (200 OK):**
<!-- AUTO:failure_ignore_response -->
```json
{
  "id": 2,
  "job_id": 6,
  "original_filename": "NA Regulasi_Retry_2026 2026.pdf",
  "source_url": null,
  "failure_type": "ekstraksi_gagal",
  "reason_code": "ocr_timeout",
  "label_alasan": "ocr_timeout",
  "message": "Proses OCR timeout saat ekstraksi berkas.",
  "is_retryable": true,
  "quarantine_path": null,
  "file_hash": "1b8a579c5d1442d53c966ad651fefeb84b2fcb3f35c9e18cb9b5cc791c1ca298",
  "file_size_bytes": 451,
  "duplicate_of_document_id": null,
  "duplicate_of_document": null,
  "ingest_options": {},
  "follow_up_status": "diabaikan",
  "attempt_count": 1,
  "last_retry_at": "2026-10-01T10:00:00Z",
  "last_retry_job_id": null,
  "resolved_document_id": null,
  "handled_by_user_id": null,
  "handling_note": "Abaikan berkas corrupt hasil pengujian.",
  "created_at": "2026-10-01T10:00:00Z",
  "updated_at": "2026-10-01T10:00:00Z"
}
```
<!-- /AUTO:failure_ignore_response -->

### 9.5 Deteksi Duplikat Identitas Regulasi (Langkah 17)
- **Pembentukan `identity_key` (kanonik, semua jenis):** backend memakai aturan yang sama persis dengan lapisan data (`pipeline/hero/graph/identity.py`; salinan `app/services/identitas_regulasi.py`, dijaga tes sinkron), sehingga kunci dokumen cocok dengan kunci relasi (`POST /internal/relations`) dan `hero bridge identitas`. Kode jenis dan tahun yang tertulis di dalam nomor diutamakan daripada kolom `regulation_type`/`regulation_year`. Contoh:

  | Jenis | Nomor | Tahun | `identity_key` |
  |---|---|---|---|
  | POJK | `11/POJK.03/2022` | 2022 | `POJK\|11\|2022` |
  | POJK | `36 Tahun 2024` | – | `POJK\|36\|2024` |
  | SEOJK | `3/SEOJK.03/2023` | – | `SEOJK\|3\|2023` |
  | KMK | `426/KMK.06/2003` | 2003 | `KMK\|426\|2003` |
  | PBI | `7/1/PBI/2005` | 2005 | `PBI\|7/1\|2005` (seri BI: 7 = seri tahun, 1 = nomor) |
  | SEBI | `13/15/DPbS` | 2011 | `SEBI\|13/15/DPBS\|2011` (kode departemen bagian dari identitas) |
  | Bapepam | `KEP-208/BL/2012` | 2012 | `BAPEPAM\|KEP-208/BL\|2012` |
  | Bapepam | `PER-01/BL/2012` | 2012 | `BAPEPAM\|PER-01/BL\|2012` |
  | UU | `21 Tahun 2011` | 2011 | `UU\|21\|2011` |

  Nomor kosong atau tidak terbaca → `null`. Dokumen lampiran selalu `null`. `kunci_identitas` yang dikirim lapisan data tetap diutamakan; kunci cadangan backend hanya dipakai bila tidak dikirim.
- **Aturan Duplikasi:** Bila regulasi berjenis dan bernomor sama (`identity_key` kanonik `JENIS|NOMOR|TAHUN`), sistem mempertahankan dokumen dengan `page_count` terbanyak (atau ukuran berkas terbesar jika halaman tidak diketahui, atau ID terlama jika masih seri). Dokumen yang kalah dinonaktifkan (`is_active=false`) dengan `duplicate_of_id` mengarah ke dokumen pemenang.
- **Pengecualian:** Dokumen yang pernah menjadi duplikat lalu diaktifkan kembali secara manual oleh admin (`PUT /documents/{id}/active`) tidak akan dinonaktifkan ulang secara otomatis.
- **Integrasi Ekstraksi (Data/ML):** `PATCH /api/v1/internal/documents/{id}/extraction`
  - `bidang` (alias `sektor`, `sector`) dinormalkan ke kode kategori baku sebelum disimpan (lihat [12.14](#1214-kode-bidang--sektor-bidang)).
  - Mendukung field opsional `kunci_identitas` (alias `identity_key`, string maks 120) dan `jumlah_halaman` (alias `page_count`, integer >= 1).
  - **Tutup otomatis catatan kegagalan:** bila hasil ekstraksi membuat dokumen **aktif** dan **`terindeks`**, semua `ingest_failures` milik dokumen itu (`document_id`) yang `follow_up_status`-nya bukan `diabaikan` ditutup dalam transaksi yang sama: `follow_up_status = diabaikan`, `resolved_document_id` = id dokumen, `handling_note = "Ditutup otomatis: ekstraksi ulang berhasil (dokumen terindeks)"`; `reason_code`/`failure_type` tidak diubah. Per catatan ditulis audit `UPDATE_FAILURE` (pelaku sistem, `user_id` kosong) dengan `before`/`after` (`status`, `catatan`, `resolved_document_id`) dan `alasan_tutup: "ekstraksi_ulang_berhasil"`; audit `EXTRACTION_RESULT` memuat `kegagalan_ditutup` (daftar id). Hasil `perlu_koreksi`, ekstraksi gagal, atau dokumen nonaktif tidak menutup apa pun. Bentuk respons endpoint tidak berubah.
  - Respons sukses 200 menyertakan objek `duplikat`:
    ```json
    {
      "identity_key": "POJK|11|2022",
      "kept_document_id": 1,
      "deactivated_document_ids": [2],
      "rule": "page_count"
    }
    ```
    atau `null` jika tidak ada dokumen yang dinonaktifkan.
- **Endpoint Backfill Massal:** `PATCH /api/v1/internal/documents/identity`
  - Body: daftar maksimal 500 item `[{"document_id": 1, "kunci_identitas": "POJK|11|2022", "jumlah_halaman": 25}]`.
  - Respons: `{"updated": 1, "not_found": [], "duplicates": [...]}`.
- **Penyaringan & Dashboard Frontend:**
  - `GET /api/v1/documents/?duplikat=true&include_inactive=true`: menampilkan dokumen nonaktif hasil deteksi duplikat identitas.
  - `GET /api/v1/dashboard/summary`: menyertakan metrik `kb.duplicate_documents`.

---

## 10. ALUR 9: DASHBOARD RINGKASAN EKSEKUTIF

### 10.1 Ringkasan Metrik Dashboard
- **Method & Path:** `GET /api/v1/dashboard/summary`
- **Respons (200 OK):**
<!-- AUTO:dashboard_summary_response -->
```json
{
  "kb": {
    "corpus_documents": 2,
    "draft_documents": 0,
    "inactive_documents": 0,
    "duplicate_documents": 0,
    "attachment_docs": 0,
    "target_fase1": 20,
    "target_met": false,
    "by_status_keberlakuan": {
      "berlaku": 0,
      "diubah": 0,
      "dicabut": 0,
      "tidak_diketahui": 2,
      "belum_berlaku": 0
    },
    "by_processing_status": {
      "diterima": 1,
      "diproses": 0,
      "perlu_koreksi": 0,
      "terindeks": 1,
      "gagal": 0,
      "ditolak": 0
    },
    "by_regulation_type": [
      {
        "regulation_type": "POJK",
        "label": "POJK",
        "count": 1
      },
      {
        "regulation_type": null,
        "label": "Belum diketahui",
        "count": 1
      }
    ],
    "by_year": [
      {
        "year": 2026,
        "label": "2026",
        "count": 2
      }
    ],
    "placed_documents": 1,
    "inbox_documents": 1
  },
  "ingest": {
    "open_failures": 1,
    "needs_review": 0,
    "active_scans": 1,
    "recent_jobs": [
      {
        "id": 6,
        "job_type": "unggah_manual",
        "status": "selesai",
        "started_at": "2026-10-01T10:00:00Z",
        "finished_at": "2026-10-01T10:00:00Z",
        "success_count": 1,
        "duplicate_count": 0,
        "skipped_count": 0,
        "failed_count": 0,
        "processed_count": 1,
        "total_found": 1
      },
      {
        "id": 5,
        "job_type": "unggah_manual",
        "status": "gagal",
        "started_at": "2026-10-01T10:00:00Z",
        "finished_at": "2026-10-01T10:00:00Z",
        "success_count": 0,
        "duplicate_count": 0,
        "skipped_count": 0,
        "failed_count": 1,
        "processed_count": 1,
        "total_found": 1
      },
      {
        "id": 4,
        "job_type": "sinkron_folder",
        "status": "antrian",
        "started_at": "2026-10-01T10:00:00Z",
        "finished_at": null,
        "success_count": 0,
        "duplicate_count": 0,
        "skipped_count": 0,
        "failed_count": 0,
        "processed_count": 0,
        "total_found": 0
      },
      {
        "id": 3,
        "job_type": "unggah_manual",
        "status": "selesai",
        "started_at": "2026-10-01T10:00:00Z",
        "finished_at": "2026-10-01T10:00:00Z",
        "success_count": 1,
        "duplicate_count": 0,
        "skipped_count": 0,
        "failed_count": 0,
        "processed_count": 1,
        "total_found": 1
      },
      {
        "id": 2,
        "job_type": "scraping",
        "status": "antrian",
        "started_at": "2026-10-01T10:00:00Z",
        "finished_at": null,
        "success_count": 0,
        "duplicate_count": 0,
        "skipped_count": 0,
        "failed_count": 0,
        "processed_count": 0,
        "total_found": 1
      }
    ]
  },
  "sources": {
    "total": 2,
    "active": 2,
    "by_type": {
      "situs_web": 1,
      "folder_lokal": 1,
      "onedrive_public": 0
    }
  },
  "generated_at": "2026-10-01T10:00:00Z"
}
```
<!-- /AUTO:dashboard_summary_response -->
- **Lampiran tidak dihitung sebagai regulasi.** Dokumen `is_attachment = true` (mis. Abstrak/FAQ yang tampil di `lampiran` detail induknya) dikecualikan dari `corpus_documents`, `draft_documents`, `target_met`, `by_status_keberlakuan`, `by_processing_status`, `by_regulation_type`, dan `by_year`. Jumlah lampiran **aktif** dikirim terpisah di field aditif **`kb.attachment_docs`**. `placed_documents`/`inbox_documents` (berkas fisik), `inactive_documents`, `duplicate_documents`, dan `ingest.needs_review` tetap menghitung semua baris dokumen, termasuk lampiran.
- **`kb.by_year`** (hanya `corpus_eksisting` aktif; tahun = `regulation_year`, bila kosong tahun dari `release_date`): maksimal 15 tahun terbaru yang terisi, urut tahun menurun, lalu **satu** item `{"year": null, "label": "Belum diketahui", "count": n}` di **akhir** bila ada dokumen tanpa tahun (item ini di luar batas 15). Bila tidak ada dokumen tanpa tahun, item `year: null` tidak dikirim. Selisih `corpus_documents` − jumlah `count` di `by_year` = dokumen bertahun lebih lama dari tahun terakhir yang ditampilkan.

### 10.2 Statistik Corong (`/api/v1/dashboard/corong`)
- **Method & Path:** `GET /api/v1/dashboard/corong`
- **Izin:** `KB_BACA` (perlu otentikasi)
- **Query Params:**
  - `source_id` (opsional, integer): ID sumber spesifik. Bila diisi, hanya sumber tersebut yang muncul di `sumber[]`.
  - `format` (opsional, string, default `json`): `json` atau `csv`.

#### A. Definisi Tiap Metrik Corong
1. **`scan` per sumber:** kandidat dari seluruh sesi scan milik sumber tersebut, unik per `url_hash` (menggunakan baris terbaru per `url_hash`):
   - `ditemukan`: jumlah unik kandidat.
   - `sudah_ada_di_kb`: `match_status = sudah_ada` dan tidak ditarik.
   - `ditarik`: `pull_outcome ∈ {success, downloaded, berhasil, diunduh}` dan `document_id` terisi.
   - `duplikat`: `pull_outcome ∈ {duplicate, duplikat}`.
   - `gagal_unduh`: `pull_outcome ∈ {failed, gagal}`.
   - `belum_ditarik`: sisa kandidat yang belum ditarik.
   - **Invarian:** `ditemukan = sudah_ada_di_kb + ditarik + duplikat + gagal_unduh + belum_ditarik`.
2. **`dokumen` per sumber:** dokumen **aktif** (`is_active = true`) yang berasal dari sumber tersebut (`documents.job_id → ingest_jobs.source_id`, atau `id` muncul sebagai `document_id`/`match_document_id` pada kandidat scan sumber itu). Dihitung unik per dokumen:
   - `tersimpan_di_kb`: path `file_path_pdf` berawalan `kb/`.
   - `menunggu_ekstraksi`: `processing_status` bernilai `diterima` atau `diproses`.
   - `terbaca`: `processing_status` bernilai `terindeks` atau `perlu_koreksi`, dirinci menurut metode ekstraksi (`terbaca_teks_langsung` vs `terbaca_ocr`; metode kosong dihitung teks langsung). `perlu_koreksi` adalah bagian dari `terbaca`.
   - `gagal_baca`: `processing_status` bernilai `gagal`.
   - `lainnya`: status lain (misalnya `ditolak`).
   - **Invarian:** `di_kb = menunggu_ekstraksi + terbaca + gagal_baca + lainnya`.
   - `terpecah_pasal`: memiliki ≥ 1 baris di tabel `articles`.
   - `tervektor`: jumlah **dokumen** aktif yang memiliki ≥ 1 pasal (baris di `articles`) dengan `embedding IS NOT NULL` (dihitung per dokumen unik, bukan jumlah pasal).

> **Cache Respons Corong (60 Detik):**  
> Endpoint corong dilengkapi cache memori proses dengan TTL 60 detik per `source_id`. Gunakan query parameter `segar=true` untuk melewati cache dan memaksa kalkulasi ulang data corong.
3. **`pdf`:**
   - `terproteksi`: `pdf_terproteksi = true` (PDF dilindungi proteksi kata sandi pemilik / copy-protected).
   - `terproteksi_terbaca`: bagian dokumen terproteksi yang berhasil `terbaca`.
   - `hasil_pindai_ocr`: sama dengan `terbaca_ocr`.
   - `ocr_gagal`: kegagalan dengan `reason_code` bernilai `teks_kosong_ocr` atau `ocr_gagal`.
   - `belum_diperiksa`: `pdf_terproteksi IS NULL` (dokumen warisan sebelum langkah ini dijalankan).
4. **`gagal_per_alasan`:** jumlah `ingest_failures` yang terkait dengan sumber (lewat `job.source_id` atau `scan_candidates.failure_id`), `follow_up_status ≠ diabaikan`, dikelompokkan per `reason_code`. Duplikat tidak dihitung di sini (sudah masuk di `scan.duplikat`).
5. **`unggah_manual`:** dokumen dan kegagalan yang job-nya **tanpa** `source_id`, tanpa blok `scan`.
6. **`persen_terbaca`:** `terbaca / di_kb × 100`, dibulatkan 1 desimal; bernilai `0.0` jika `di_kb = 0`.
7. **`total`:** penjumlahan seluruh sumber ditambah unggah manual. Dokumen yang terkait ke dua sumber **hanya dihitung sekali** di `total.dokumen` (dihitung ulang secara unik di basis data, bukan sekadar dijumlahkan).

#### B. Contoh Pemanggilan (cURL)
```bash
# 1. Mengambil statistik corong lengkap dalam format JSON
curl -s -H "Authorization: Bearer <token>" \
  http://localhost:8000/api/v1/dashboard/corong

# 2. Filter satu sumber tertentu
curl -s -H "Authorization: Bearer <token>" \
  "http://localhost:8000/api/v1/dashboard/corong?source_id=1"

# 3. Ekspor format CSV dengan BOM UTF-8
curl -s -O -J -H "Authorization: Bearer <token>" \
  "http://localhost:8000/api/v1/dashboard/corong?format=csv"
```

#### C. Drill-Down ke Antrean Kegagalan
Untuk memeriksa dan menindaklanjuti dokumen yang gagal pada corong tertentu, frontend dapat langsung memfilter antrean kegagalan:
```bash
# Contoh: melihat dokumen yang gagal OCR pada sumber ID 1
curl -s -H "Authorization: Bearer <token>" \
  "http://localhost:8000/api/v1/ingest/failures?reason_code=teks_kosong_ocr&reason_code=ocr_gagal&source_id=1"
```
Setiap entri yang memiliki `document_id` dapat dibuka berkas PDF aslinya melalui `GET /api/v1/documents/{document_id}/pdf`.

---

### 10.3 Kelola Kategori (`/api/v1/categories`)

Manajemen struktur hierarkis folder kategori Knowledge Base (KB), relokasi otomatis berkas dokumen, serta pembaruan nama, induk, dan aturan klasifikasi.

Jumlah dokumen aktif per kategori (`document_count`, `jumlah_dokumen`, `total_document_count` di `GET /tree`, `GET /{id}`, dan respons `PATCH /{id}`) tidak menghitung lampiran (`is_attachment = true`), sama seperti ringkasan dashboard, sedangkan `jumlah_dokumen_nonaktif` dan pengaman hapus (`DELETE /{id}`, bagian D) tetap menghitung semua dokumen termasuk lampiran.

#### A. Otorisasi
- **Membaca (`GET /`, `GET /tree`, `GET /{id}`):** Memerlukan izin `KB_BACA` (peran `admin_sistem`, `admin_kb`, `analis`, `pilot_user`).
- **Mengelola (`POST /`, `PATCH /{id}`, `DELETE /{id}`):** Memerlukan izin `KB_KELOLA` (peran `admin_sistem`, `admin_kb`).

#### B. Aturan Relokasi Otomatis vs Kategori Manual (`kategori_manual`)
1. **Penanda `kategori_manual`:**
   - Dokumen baru yang ditarik dari pemindaian web atau diunggah tanpa memilih kategori memiliki `kategori_manual: false`. Jalur kategorinya ditentukan secara otomatis dari metadata (`{jenis}/{tahun}`).
   - Dokumen yang diunggah dengan opsi `category_id` atau diperbarui lewat `PATCH /api/v1/documents/{id}/metadata` dengan `category_id` terisi otomatis ditandai `kategori_manual: true`.
2. **Koreksi Metadata:**
   - Pada dokumen `kategori_manual: true`, perubahan jenis regulasi atau tahun tidak akan memindahkan berkas dokumen dari kategori pilihan pengguna.
   - Pada dokumen `kategori_manual: false`, perubahan metadata yang mempengaruhi hierarki otomatis memindahkan berkas fisik ke folder kategori baru.
3. **Kembalikan ke Kategori Otomatis:**
   - Pengguna dapat mengembalikan dokumen ke penempatan otomatis dengan mengirimkan `PATCH /api/v1/documents/{id}/metadata` dengan nilai `category_id: null`.
   - Sistem akan menyetel `kategori_manual: false` dan langsung merelokasi berkas ke kategori otomatis yang sesuai dengan metadatanya.

#### C. Efek Pembaruan Kategori (Rename & Pindah Induk) terhadap Berkas Fisik
1. Mengubah `name` atau `parent_id` melalui `PATCH /api/v1/categories/{id}` akan memicu relokasi fisik seluruh berkas dokumen yang berada di dalam kategori tersebut maupun subkategori turunannya.
2. Respons endpoint memuat jumlah dokumen yang berhasil dipindah serta daftar dokumen yang gagal:
   ```json
   {
     "kategori": {
       "id": 15,
       "name": "2026",
       "parent_id": 12,
       "auto_created": false,
       "path": ["POJK", "2026"],
       "document_count": 5,
       "jumlah_dokumen": 5,
       "classification_rule": null
     },
     "dokumen_dipindah": 5,
     "dokumen_gagal": []
   }
   ```
3. Kegagalan memindahkan satu dokumen (misal berkas sumber hilang di filesystem) tidak membatalkan pembaruan kategori di database; dokumen tersebut dicatat pada array `dokumen_gagal` dengan bentuk elemen `{"document_id": <id>, "alasan": "<pesan galat>"}`.
4. Kategori yang awalnya dibuat otomatis (`auto_created: true`), setelah diubah oleh pengguna akan otomatis berubah status menjadi manual (`auto_created: false`).

#### D. Aturan Penghapusan Kategori (`DELETE /api/v1/categories/{id}`)
- Kategori hanya dapat dihapus jika kosong (tidak memiliki subkategori turunan dan tidak memiliki dokumen, baik dokumen aktif maupun nonaktif).
- Jika masih memiliki isi, backend menolak dengan kode HTTP `409 Conflict` dan detail jumlah keterikatan:
  ```json
  {
    "detail": {
      "subkategori": 2,
      "dokumen": 3,
      "dokumen_aktif": 2,
      "dokumen_nonaktif": 1,
      "message": "Kategori masih memiliki 2 subkategori dan 3 dokumen (1 di antaranya nonaktif)."
    }
  }
  ```
- Penghapusan yang berhasil menghasilkan HTTP `204 No Content` dan mencatat jejak audit `DELETE_CATEGORY`.

#### E. Aturan Klasifikasi (`classification_rule`) dan Validasi Hierarki
- Field `classification_rule` dikirim sebagai **string berisi JSON objek** (stringified JSON dictionary, maksimal 4.000 karakter):
  - Contoh Valid: `"classification_rule": "{\"keywords\": [\"perbankan\"], \"min_score\": 0.8}"`
  - Menyerahkan objek JSON langsung (bukan string) akan ditolak dengan **HTTP 422 Unprocessable Content**.
  - Mengirimkan `null` akan mengosongkan/menghapus aturan klasifikasi.
- **Pencegahan Siklus Hierarki:** Kategori tidak boleh dipindahkan ke dalam dirinya sendiri atau ke dalam subkategori turunannya. Pelanggaran aturan ini menghasilkan HTTP 422 dengan pesan persis: `"Kategori tidak boleh dipindah ke dalam dirinya sendiri atau turunannya"`.
- **Status Operasional:** Saat ini field `classification_rule` **hanya disimpan (persisted)** di database dan belum digunakan secara aktif oleh sistem klasifikasi otomatis.

#### F. Kunci Kategori Otomatis (`kunci_otomatis`) dan Ganti Nama Permanen
1. **Arti `kunci_otomatis`:**
   - Menyimpan penanda segmen template asli (misal `"POJK"`, `"SEOJK"`, `"2026"`).
   - Pada kategori otomatis baru, `name` dan `kunci_otomatis` diisi nilai yang sama. Pada kategori manual (dibuat lewat `POST /api/v1/categories/`), `kunci_otomatis` bernilai `null`.
2. **Ganti Nama Kategori Otomatis Permanen:**
   - Bila pengguna mengganti nama kategori otomatis (misalnya `POJK` diubah menjadi `Peraturan OJK`), nilai `kunci_otomatis = "POJK"` tetap dipertahankan.
   - Penempatan dokumen baru yang memiliki segmen template `"POJK"` akan memprioritaskan pencocokan via `kunci_otomatis == "POJK"` ke folder `Peraturan OJK` tersebut. Folder baru tidak akan terbuat ganda di akar.
3. **Efek Pindah Induk (`parent_id` berubah):**
   - Nilai `kunci_otomatis` tetap dipertahankan pada kategori yang dipindah.
   - Pencocokan jalur otomatis selalu bersifat per induk. Jika kategori `2026` dipindahkan dari `POJK` ke `SEOJK`, dokumen POJK 2026 berikutnya akan membuat subkategori `2026` baru di bawah `POJK`. Ini merupakan perilaku yang diharapkan untuk merestrukturisasi folder.
   - **Pencegahan Bentrok Kunci:** Dua kategori di bawah induk yang sama tidak boleh memiliki `kunci_otomatis` yang sama. Jika pemindahan menyebabkan bentrok kunci di induk baru, permintaan ditolak dengan HTTP `409 Conflict`: `"Induk tujuan sudah punya kategori otomatis dengan kunci '<kunci>'"`.
4. **Cara Pemulihan Kunci (Backfill):**
   - Kategori otomatis yang terlanjur diganti nama sebelum Langkah 33 dapat dipulihkan kuncinya menggunakan skrip `scripts/backfill_kunci_kategori.py`.
   - Skrip membaca riwayat audit `UPDATE_CATEGORY` tertua (`detail.before.name`) untuk mengembalikan `kunci_otomatis`. Mode default `--dry-run`, jalankan dengan flag `--apply` untuk menerapkan ke basis data.

---

## 11. GERBANG ANALISA (`/api/v1/ml/*`)

Layanan analisa regulasi dan harmonisasi milik lapisan data (`hero bridge serve`) disediakan terpadu melalui gerbang backend di `/api/v1/ml/*`. Backend bertindak sebagai gerbang tunggal untuk memvalidasi hak akses (proteksi dokumen nonaktif dan dokumen non-publik), menyaring hasil pencarian/korpus sebelum dikembalikan ke antarmuka pengguna, serta mencatat jejak audit harmonisasi regulasi.

Frontend cukup memanggil satu asal (`API_BASE_URL` backend) tanpa perlu menghubungkan langsung ke port lapisan data.

### 11.1 Kesiapan Layanan Analisa
- **Method & Path:** `GET /api/v1/ml/health`
- **Tujuan:** Memeriksa kesiapan layanan analisa, ketersediaan indeks vektor, dan korpus dokumen regulasi.

### 11.2 Daftar Dokumen Siap Analisa
- **Method & Path:** `GET /api/v1/ml/dokumen`
- **Parameter Query:**
  - `peran` (opsional): `corpus_eksisting` | `draft_kajian`
  - `limit` (opsional): integer `1-500` (default: `50`)
- **Penyaringan Backend:** Dokumen nonaktif dan non-publik (saat mode proteksi aktif) otomatis disaring. Respons memuat `disaring_backend` yang mencatat jumlah dokumen yang disaring.

### 11.3 Analisa Struktur & Poin Kunci Dokumen
- **Method & Path:** `GET /api/v1/ml/analisa/{document_id}`
- **Parameter Path:** `document_id` (integer ID dokumen backend)
- **Parameter Query:**
  - `mode` (opsional): `deterministik` (default) | `ai`
  - `segar` (opsional, default: `false`): Jika `true`, memaksa kalkulasi ulang ke layanan ML (cache bypass/refresh). Digunakan untuk tombol "Analisa Ulang" di UI.
- **Mekanisme Cache & Penyimpanan (US-05 #49):**
  - **Cache Hit:** Jika sudah ada hasil analisa tersimpan untuk `(document_id, kind=analisa, mode)` dengan `source_fingerprint` yang cocok dan `segar=false`, hasil dikembalikan langsung dari database lokal tanpa memanggil layanan ML (`cache.hit: true`).
  - **Fallback Saat ML Offline (503/504):** Jika layanan ML tidak tersedia (`ConnectError`/503/504) namun sudah ada hasil tersimpan sebelumnya (meski fingerprint berubah/basi), backend mengembalikan data tersimpan tersebut dengan HTTP 200 dan tanda `"cache": {"hit": true, "basi": true, ...}`. Bila belum pernah dianalisa, mengembalikan HTTP 503 `layanan_analisa_tidak_tersedia`.
  - **Fallback Mode AI:** Jika pengguna meminta `mode=ai` tetapi layanan ML mengembalikan `mode_dipakai: "deterministik"` (misalnya model AI kehabisan token atau gagal), hasil disimpan sebagai entri `deterministik` dan tidak akan menimpa/membuat entri `ai`.
  - **Penyaringan Akses Dinamis:** Jawaban mentah disimpan di database, dan penyaringan hak akses (`saring_rujukan`) selalu dijalankan saat membaca hasil, memastikan dokumen yang baru dinonaktifkan tidak bocor.
- **Objek Metadata Cache pada Respons:**
  Semua jawaban (dari cache maupun dari panggilan baru) memuat blok `cache`:
  ```json
  "cache": {
    "hit": true,
    "dibuat": "2026-10-17T10:00:00Z",
    "basi": false,
    "mode_tersimpan": "deterministik"
  }
  ```
  *(Untuk panggilan baru/kalkulasi ML: `hit: false, dibuat: <timestamp_sekarang>, basi: false`)*.
- **Proteksi Akses:** Mengembalikan `404` jika dokumen tidak ditemukan atau telah dinonaktifkan (`dokumen_nonaktif`), dan `403` jika dokumen non-publik diakses saat login belum aktif.

### 11.4 Pencarian Klausul Relevan Regulasi
- **Method & Path:** `GET /api/v1/ml/analisa/{document_id}/klausul`
- **Parameter Query:**
  - `kebutuhan` (wajib): string minimal 3 karakter
  - `k` (opsional): integer `1-20` (default: `5`)

### 11.5 Harmonisasi Draft Regulasi

#### Otorisasi & Penanganan Akses (HTTP 401 & 403)
- Memerlukan izin `ANALISA_JALANKAN`. Bila sistem autentikasi aktif:
  - Tanpa header token Bearer atau token tidak valid: mengembalikan **HTTP 401 Unauthorized** (`{"detail": "Otentikasi diperlukan"}`).
  - Pengguna dengan peran yang tidak memiliki hak (misal `pilot_user`): mengembalikan **HTTP 403 Forbidden** dengan format detail:
    ```json
    {
      "detail": {
        "code": "akses_ditolak",
        "izin": "ANALISA_JALANKAN",
        "peran": "pilot_user",
        "message": "Akun Anda tidak memiliki izin ANALISA_JALANKAN untuk aksi ini."
      }
    }
    ```
- Bila draft berklasifikasi `non_publik` dan pengguna tidak memiliki hak `KB_BACA_NONPUBLIK`: mengembalikan **HTTP 403 Forbidden**.

#### Kontrak Lapisan Data & Nilai Nullable
- **Field Nullable:** Atribut `temuan[].pembanding`, `pembanding.pdf`, `pembanding.document_id`, dan `ringkasan.rencana_perubahan` dapat bernilai `null` (opsional).
- **Atribut Pembanding:** Objek `pembanding` memuat atribut opsional `key`, `nomor`, `status`, `judul`, `pdf`, `tautan`, dan `document_id`.
- **Nilai `badge.tone`:** Nilai warna badge pada temuan mengikuti kode: `success`, `neutral`, `warning`, `info`, atau `danger`.
- **Rincian Penyaringan (`disaring_rincian`):** Respons harmonisasi memuat objek `disaring_rincian: {"temuan": n, "rujukan": n, "alternatif": n, "lainnya": n}` dan total `disaring_backend` = sum(disaring_rincian).
- **Hitung Ulang Ringkasan Jenis:** `ringkasan.per_jenis` dihitung ulang secara dinamis dari temuan yang tersisa setelah dokumen yang tidak diizinkan disaring.
- **Method & Path:** `POST /api/v1/ml/harmonisasi/{document_id}`
- **Parameter Query:**
  - `segar` (opsional, default: `false`): Jika `true`, memaksa perhitungan ulang harmonisasi ke layanan ML.
- **Body:** `null` (membandingkan terhadap seluruh korpus yang diizinkan) atau daftar array ID dokumen pembanding `[id1, id2, ...]`.
- **Mekanisme Cache & Parameter Hash:**
  - Hash parameter `params_hash` dihitung dari SHA-256 daftar dokumen pembanding yang telah disaring (`sorted(forward_body)`). Bila korpus dokumen aktif berubah, hash otomatis berubah dan memicu kalkulasi ulang.
  - Jejak audit `RUN_HARMONIZATION` mencatat atribut `"cache_hit": true|false` pada detail audit.
- **Penyaringan & Audit:** Backend membatasi korpus pembanding pada dokumen aktif dan diizinkan, membuang temuan/kandidat dokumen nonaktif, mengosongkan ID rujukan di luar korpus, serta mencatat jejak audit `RUN_HARMONIZATION`.

### 11.6 Pencarian Semantik Regulasi
- **Method & Path:** `GET /api/v1/ml/cari`
- **Parameter Query:**
  - `q` (wajib): kata kunci minimal 2 karakter
  - `metode` (opsional): `lexical` | `lsa` (default jika kosong) | `semantic` | `hybrid` | `pgvector`
  - `k` (opsional): `1-50` (default: `10`)

### 11.7 Pencarian Pasal Serupa
- **Method & Path:** `GET /api/v1/ml/pasal-mirip`
- **Parameter Query:**
  - `teks` (wajib): kutipan teks pasal minimal 20 karakter
  - `k` (opsional): `1-50` (default: `10`)
  - `kecuali_dokumen` (opsional): ID dokumen draft untuk dikecualikan dari pembanding
  - `hanya_publik` (opsional): boolean (dipaksa `true` saat mode proteksi non-publik aktif)

### 11.8 Ekspor Laporan Harmonisasi (US-50 #73)
- **Method & Path:** `GET /api/v1/documents/{document_id}/harmonisasi/ekspor`
- **Izin:** `ANALISA_EKSPOR` (Analis)
- **Parameter Query:**
  - `format` (opsional): `docx` (default) | `csv` | `json` | `xlsx`
  - `run_id` (opsional): ID riwayat eksekusi harmonisasi tertentu
- **Perilaku:** Mengambil hasil harmonisasi tersimpan (cache atau run) tanpa memanggil ML, menyaring rujukan nonaktif/non-publik, menggabungkan tanggapan analis, dan menghasilkan dokumen laporan sesuai format.
- **Headers Respons:**
  - `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document` (DOCX), `text/csv` (CSV), `application/json` (JSON), atau `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` (XLSX)
  - `Content-Disposition`: `attachment; filename="harmonisasi_<slug>_<id>.<ext>"; filename*="UTF-8''..."`
- **Label jenis temuan (DOCX, XLSX, Catatan Dinas):** `pasal_baru`/`baru` → "Pasal Baru", `duplikasi`/`sama` → "Tumpang Tindih", `menggantikan` → "Menggantikan", `memperjelas`/`melengkapi` → "Melengkapi" (UAT 3.16, sama dengan layar Harmonisasi), `konflik` → "Kontradiktif"; jenis lain memakai nilai mentah. CSV dan JSON tetap memuat kode `jenis` mentah.
- **Kode Galat:** 404 `harmonisasi_belum_ada` bila belum pernah diharmonisasi, 422 `bukan_draft` bila bukan `draft_kajian`.
- **Audit:** Mencatat jejak audit `EXPORT_HARMONIZATION`.

### 11.9 Ekspor Catatan Dinas Harmonisasi (US-52 #76 / Weekly #10)
- **Method & Path:** `POST /api/v1/documents/{document_id}/harmonisasi/ekspor/catatan-dinas`
- **Izin:** `ANALISA_EKSPOR` (Analis)
- **Content-Type:** `application/json`
- **Deskripsi:** Mengekspor laporan hasil harmonisasi draft regulasi ke format Catatan Dinas resmi DPEA / OJK (DOCX dan PDF). Seluruh nilai bawaan kop (yth, dari, sifat, lampiran, pola hal, placeholder tanggal/nomor) dapat dikonfigurasi melalui `Settings` tanpa perlu mengubah kode sumber.
- **Body JSON (CatatanDinasExportIn):**
  - `format` (opsional): `"docx"` (default) | `"pdf"`
  - `run_id` (opsional): ID riwayat eksekusi harmonisasi tertentu
  - `pakai_ai` (opsional, boolean): Gunakan narasi AI untuk Butir 1 (default `false`)
  - `nomor_cd` (opsional, string, maks 60): Nomor Catatan Dinas (bawaan: `settings.cd_placeholder_nomor_cd` = `"CD-xx/…/xxxx"`)
  - `yth` (opsional, string, maks 200): Kepada / Yth. (bawaan baku: `settings.cd_default_yth` = `"Kepala Departemen"`)
  - `dari` (opsional, string, maks 200): Dari (bawaan baku: `settings.cd_default_dari` = `"Analis Eksekutif"`)
  - `sifat` (opsional, string, maks 60): Sifat surat (bawaan: `settings.cd_default_sifat` = `"Biasa"`)
  - `lampiran` (opsional, string, maks 120): Lampiran (bawaan: `settings.cd_default_lampiran` = `"-"`)
  - `hal` (opsional, string, maks 300): Perihal (bawaan: `"Tanggapan atas <judul draf>"`, dicegah agar tidak menduplikasi jika judul draf sudah diawali kata tersebut)
  - `tanggal` (opsional, date YYYY-MM-DD): Tanggal Catatan Dinas. Kosong = tanggal hari ini (WIB), sama dengan ekspor Draft Tanggapan PoV (UAT 4.13); jika diisi, tanggal pengguna dipakai. Keduanya diformat misal `13 November 2026`. `settings.cd_placeholder_tanggal` (`"…"`) kini hanya dipakai untuk `tanggal_nd`.
  - `unit_peminta` (opsional, string, maks 200): Unit kerja peminta nota dinas (bawaan: `"…"`)
  - `nomor_nd` (opsional, string, maks 60): Nomor Nota Dinas permintaan (bawaan: `"ND-xx/…/xxxx"`)
  - `tanggal_nd` (opsional, date YYYY-MM-DD): Tanggal Nota Dinas permintaan (bawaan: `"…"`)
  - `hal_nd` (opsional, string, maks 300): Perihal Nota Dinas permintaan (bawaan: `"…"`)
  - `catatan_tambahan` (opsional, string, maks 4000): Catatan tambahan pada Butir 4 (bila kosong, butir 4 dilewati)
  - `penandatangan_jabatan` (opsional, string, maks 200): Jabatan penandatangan (bawaan: `"…"`)
  - `penandatangan_nama` (opsional, string, maks 200): Nama penandatangan (bawaan: `"…"`)
  - `penandatangan_nip` (opsional, string, maks 30): NIP penandatangan (bawaan: `"…"`)
- **Headers Respons:**
  - `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document` (DOCX) atau `application/pdf` (PDF)
  - `Content-Disposition`: `attachment; filename="catatan_dinas_<slug>_<id>.<ext>"; filename*="UTF-8''..."`
  - `X-Catatan-Dinas-AI`: `"dipakai"` | `"tidak_tersedia"` (bila `pakai_ai=true`)
- **Isi berkas (temuan UAT Fase 3-4 No 4–6; rincian di `docs/api/catatan-dinas-export-contract.md`):**
  - Pernyataan miring di bawah blok identitas (sebelum kalimat pembuka) = `catatan` hasil harmonisasi yang tampil di layar (cadangan: `Draft / Rekomendasi — keluaran sistem bukan keputusan. Keputusan final tetap kewenangan Pengawas / unit terkait DPEA.`), selain catatan kaki `Keputusan final tetap kewenangan Pengawas / unit terkait.`
  - Butir 3 diawali `Rekap penilaian analis: Valid: x · Tidak Relevan: y · Belum Dinilai: z (total n temuan).` dari butir temuan yang ditulis (temuan tersaring akses tidak dihitung).
  - Kutipan pasal draft dan uraian temuan: utuh bila ≤ 600 karakter; selain itu dipotong pada akhir kalimat/butir terakhir (`. `, `;`, `:`, sebelum `(2)`/`3.`/`b.`) lalu ` …`; titik sesudah penomoran `a.`/`1.` bukan akhir kalimat, tetapi `;`/`:` selalu akhir butir; nomor yang didahului `,` atau kata `ayat`/`huruf`/`angka`/`pasal`/`butir`/`dan`/`atau`/`serta`/`dengan`/`pada`/`dalam` adalah rujukan (mis. `pada ayat (1)`), bukan awal butir; batas kalimat terakhir dipakai walaupun letaknya dini; tanpa batas kalimat sama sekali sebelum karakter ke-600 → batas kata.
  - Pasal pembanding ditulis `Pasal N` (`1` → `Pasal 1`, `12A` → `Pasal 12A`, `Pasal 1` tidak digandakan); ekspor XLSX tidak berubah.
  - PDF: setiap butir temuan dalam `KeepTogether`, paragraf pasal ikut butir temuan pertamanya; DOCX: `keep_together` / `keep_with_next` setara.
- **Kode Galat:** 404 `harmonisasi_belum_ada`, 422 `bukan_draft`, 422 jika batas panjang field terlampaui.
- **Audit:** Mencatat jejak audit `EXPORT_HARMONIZATION`.

### 11.10 Draft Tanggapan Berbasis PoV Unit (Fase 4)
- **Daftar profil:** `GET /api/v1/ml/tanggapan/profil` → `{"profil": [{"id", "nama", ...}]}` (diteruskan apa adanya dari layanan analisa).
- **Susun draft tanggapan:** `POST /api/v1/ml/tanggapan/{document_id}`
- **Izin:** `ANALISA_JALANKAN` (kedua endpoint).
- **Parameter Query:**
  - `profil` (opsional, maks 64 karakter): ID profil PoV; kosong = profil bawaan.
  - `dengan_harmonisasi` (opsional, boolean, bawaan `true`): sertakan temuan harmonisasi.
- **Body (opsional):** tanggapan yang sudah ditulis analis per pasal, mis. `{"Pasal 5": "..."}` — maks 300 kunci, kunci maks 40 karakter, nilai maks 4000 karakter.
- **Respons:** laporan layanan analisa (`versi`, `profil`, `draft`, `surat`, `pasal_berdampak[]`, `kelengkapan`, `ringkasan`, `catatan`) ditambah:
  - `harmonisasi_disaring` (boolean): `true` bila temuan harmonisasi memuat dokumen pembanding di luar hak akses pengguna. Draft lalu disusun ulang **tanpa** harmonisasi karena nama pembanding ikut tertulis di teks narasi/usulan.
  - `catatan_akses` (string, hanya bila `harmonisasi_disaring: true`): pesan untuk ditampilkan ke pengguna.
  - `disaring_backend` (integer): jumlah rujukan yang dinetralkan oleh penyaringan lapis kedua.
- **Perilaku:** Hanya untuk dokumen `draft_kajian`. Hasil tidak disimpan dan tidak di-cache.
- **Kode Galat:** 404 (dokumen tidak ditemukan / `dokumen_nonaktif` / `profil_tidak_dikenal` / `dokumen_belum_siap_analisa`), 422 `bukan_draft`, 422 `sudah_tidak_valid`, 502/503/504 seperti harmonisasi.
- **Audit:** Mencatat jejak audit `RUN_TANGGAPAN_POV` (satu entri per permintaan).

### 11.11 Ekspor Draft Tanggapan PoV ke Word/PDF (#82, US-58)
- **Method & Path:** `POST /api/v1/ml/tanggapan/{document_id}/ekspor`
- **Izin:** `ANALISA_EKSPOR` (sama dengan ekspor Catatan Dinas).
- **Parameter Query:** sama dengan 11.10 — `profil` (opsional, maks 64 karakter), `dengan_harmonisasi` (opsional, boolean, bawaan `true`).
- **Content-Type:** `application/json` (body opsional; tanpa body = semua bawaan).
- **Body JSON (TanggapanPovEksporIn):**
  - `format` (opsional): `"docx"` (default) | `"pdf"`
  - Isian kop dengan aturan validasi yang sama dengan `CatatanDinasExportIn` (11.9; panjang maks, karakter kontrol dibuang):
    `nomor_cd` (maks 60), `tanggal` (YYYY-MM-DD), `yth` (maks 200), `dari` (maks 200), `sifat` (maks 60), `lampiran` (maks 120), `hal` (maks 300), `penandatangan_jabatan` (maks 200), `penandatangan_nama` (maks 200), `penandatangan_nip` (maks 30).
  - `sudah` (opsional): tanggapan yang sudah ditulis analis per pasal, mis. `{"Pasal 5": "..."}` — batas sama dengan 11.10 (maks 300 kunci, kunci maks 40 karakter, nilai maks 4000 karakter); diteruskan ke layanan analisa **dan** dipakai sebagai isi surat (lihat "Tanggapan analis di surat" di bawah).
  - Field khusus Catatan Dinas harmonisasi (`run_id`, `pakai_ai`, `unit_peminta`, `nomor_nd`, `tanggal_nd`, `hal_nd`, `catatan_tambahan`) **tidak** tersedia.
- **Perilaku:** Laporan tanggapan disusun ulang oleh layanan analisa dan disaring dengan alur yang sama dengan 11.10 (termasuk penyusunan ulang tanpa harmonisasi bila pembanding di luar hak akses). Isi berkas diambil dari `surat` laporan:
  - Kop: isian form bila diisi; bila kosong `yth`/`dari` = `surat.kepada`/`surat.dari`, `hal` = `surat.hal` dengan bagian judul dirapikan gaya OJK (Hal dari pengguna dipakai apa adanya), `sifat`/`lampiran`/`tanggal`/`nomor_cd`/penandatangan = bawaan/placeholder Catatan Dinas.
  - Kalimat pembuka/penutup = `surat.pembuka`/`surat.penutup`; setiap `surat.butir[]` menjadi butir bernomor dengan judul tebal; setiap pasal pada butir menjadi sub-butir `a.`, `b.`, … berisi narasi + usulan (+ `(temuan harmonisasi: …)` bila ada).
  - **Tanggapan analis di surat** (`sudah` dari body, atau dari versi tersimpan bila query `versi` dipakai — 11.12):
    - Kunci dicocokkan dengan nama pasal setelah dinormalisasi (spasi dirapatkan, awalan "Pasal " dibuang tanpa peduli huruf besar, huruf besar semua): `"Pasal 5"`, `"pasal  5"`, dan `"5"` dianggap sama.
    - Teks dianggap **terisi** bila memuat minimal satu kata ≥ 3 karakter alfanumerik (aturan sama dengan status sudah/belum di 11.10); teks kosong, hanya tanda baca, atau seperti `"ok"` dianggap kosong.
    - Pasal yang diisi analis: paragraf = narasi + **teks analis**, yang **menggantikan** usulan sistem (`(temuan harmonisasi: …)` tetap ditambahkan bila ada). Pasal yang kosong tetap memakai usulan sistem (perilaku lama).
    - Pasal di `pasal_berdampak[]` yang **tidak wajib** (tidak ada di daftar pasal surat) tetapi diisi analis ditambahkan ke butir "Pokok Tanggapan" setelah pasal wajib, urut sesuai laporan, dengan label huruf berlanjut (narasi pasal itu + teks analis).
    - Kunci yang tidak cocok dengan pasal mana pun diabaikan (tidak ditulis ke berkas).
    - Teks analis dipakai apa adanya: hanya di-strip, karakter kontrol dibuang, dan baris baru diganti spasi (satu paragraf per pasal). Karakter HTML (`<`, `&`) ditampilkan apa adanya di PDF (di-escape).
    - Kalimat pembuka butir "Pokok Tanggapan" (jumlah pasal dari layanan analisa) dan `jumlah_pasal` di audit tidak berubah.
  - **Penanda usulan sistem (temuan UAT Fase 3-4 No 3, opsi a — semua pasal tetap diekspor):**
    - Pasal yang tidak diisi analis diberi baris miring abu-abu tepat di bawah paragraf pasal: `[Usulan sistem — belum ditinjau analis]`. Pasal yang diisi analis tanpa penanda.
    - Butir "Pokok Tanggapan" diawali ringkasan miring di bawah judul butir: `N dari M pasal telah ditanggapi analis. Pasal lainnya berisi usulan sistem yang belum ditinjau dan wajib ditelaah sebelum dokumen digunakan.`; bila semua diisi: `Seluruh M pasal telah ditanggapi analis.` (tanpa penanda). `N` = pasal bertanggapan analis pada `sudah` yang diekspor (body atau versi `?versi=n`, bukan isian terbaru di editor).
    - Isian `sudah` tidak kosong yang tidak tertulis ke berkas (kunci tidak cocok, kunci ganda, atau isi tanpa kata ≥ 3 karakter) disebut: `Sebanyak K isian tanggapan analis tidak dimuat …`.
  - **Pernyataan Draft / Rekomendasi (No 4):** miring di bawah blok identitas, sebelum kalimat pembuka = `catatan` laporan (teks layar Draft Tanggapan); cadangan `Draft / Rekomendasi — disusun otomatis dari teks draft dan profil PoV. Wajib ditelaah dan disunting analis sebelum dikirim; keputusan final tetap kewenangan unit.` Catatan kaki `Keputusan final tetap kewenangan Pengawas / unit terkait.` tetap ada.
  - Paragraf pasal dan penandanya tidak terpisah halaman (PDF `KeepTogether`, DOCX `keep_with_next`).
  - Bila `harmonisasi_disaring`, `catatan_akses` ditambahkan sebagai paragraf penutup butir "Pokok Tanggapan".
  - Tidak ada yang disimpan selain jejak audit.
- **Headers Respons:**
  - `Content-Type`: `application/vnd.openxmlformats-officedocument.wordprocessingml.document` (DOCX) atau `application/pdf` (PDF)
  - `Content-Disposition`: `attachment; filename="Draft_Tanggapan_<profil>_<slug-judul>.<ext>"; filename*=UTF-8''...` (`<profil>` = query `profil`, atau id profil laporan bila kosong)
  - `X-Tanggapan-Harmonisasi-Disaring`: `"true"` | `"false"` — sama dengan `harmonisasi_disaring` pada 11.10 (terdaftar di `Access-Control-Expose-Headers`).
- **Kode Galat:** 404 (dokumen tidak ditemukan / `dokumen_nonaktif` / `profil_tidak_dikenal` / `dokumen_belum_siap_analisa`), 422 `bukan_draft`, 422 `sudah_tidak_valid`, 422 isian kop tidak valid, 502 `surat_tidak_tersedia` bila laporan tidak memuat `surat`, 5xx/502/503/504 lain seperti 11.10.
- **Audit:** `EXPORT_TANGGAPAN_POV` (document_id, profil, format, harmonisasi_disaring, jumlah_pasal) untuk ekspor yang berhasil; nilai isian form dan teks tanggapan analis tidak dicatat.
- **Catatan format:** Format awal mengikuti kop Catatan Dinas yang sudah disepakati (Weekly #10). Format final menyusul setelah divalidasi pilot user (#29, belum ditunjuk).
- **Versi tersimpan:** query opsional `versi` — lihat 11.12.

### 11.12 Versi Draft Tanggapan PoV (#80, US-56)
Opsi A (disepakati dengan frontend, PR #240): analis hanya menyunting **tanggapan per pasal** (`sudah: {"Pasal 5": "teks", ...}`). Yang disimpan sebagai versi hanya `sudah`; surat dan berkas ekspor selalu disusun ulang oleh layanan analisa dari `sudah`. Tidak ada editor surat bebas. Riwayat bersifat tambah-saja: versi tidak dapat diubah atau dihapus lewat API (ikut terhapus bila dokumennya dihapus).

Ketiga endpoint di bawah: izin `ANALISA_JALANKAN`, hanya untuk dokumen `draft_kajian` (422 `bukan_draft`), akses dokumen sama dengan 11.10 (404 dokumen tidak ditemukan / `dokumen_nonaktif`, 403 akses ditolak). Tidak memanggil layanan analisa.

**1. Simpan versi** — `POST /api/v1/ml/tanggapan/{document_id}/versi`
- **Body JSON (TanggapanVersiIn):**
  - `profil` (wajib): ID profil PoV, mis. `"unit_bisnis_it"`; dibersihkan (strip), maks 64 karakter, kosong → 422.
  - `sudah` (wajib, boleh `{}`): tanggapan analis per pasal — batas sama dengan 11.10 (maks 300 kunci, kunci maks 40 karakter, nilai maks 4000 karakter; 422 `sudah_tidak_valid`).
  - `catatan_versi` (opsional): keterangan singkat; karakter kontrol dibuang, maks 500 karakter (422 bila lebih).
- **Nomor versi:** berurutan mulai 1 per (dokumen, profil). Profil lain dan dokumen lain mempunyai urutan sendiri.
- **Aturan `baru`:**
  - `sudah` berbeda dari versi terakhir (dokumen, profil) → versi baru, **201**, `"baru": true`.
  - `sudah` identik dengan versi terakhir (dibandingkan setelah strip kunci dan nilai; urutan kunci diabaikan) → tidak ada versi baru, **200**, respons = versi terakhir dengan `"baru": false` (`catatan_versi` baru diabaikan).
  - Identik dengan versi yang lebih lama (bukan terakhir) tetap menjadi versi baru.
- **Respons (TanggapanVersiSimpan):** `nomor_versi`, `profil`, `catatan_versi`, `jumlah_pasal`, `dibuat_oleh`, `created_at`, `sudah`, `baru`.

**2. Riwayat versi** — `GET /api/v1/ml/tanggapan/{document_id}/versi?profil=<wajib>`
- **Respons:** array `TanggapanVersiRingkas`, terbaru dulu, **tanpa** isi `sudah`:
  - `nomor_versi`, `profil`, `catatan_versi`, `jumlah_pasal` (jumlah kunci `sudah`), `created_at`
  - `dibuat_oleh`: `{"id", "nama"}` (`nama` = nama lengkap, atau username bila kosong); `null` bila disimpan saat auth mati atau penggunanya telah dihapus.
- Profil belum mempunyai versi → `[]`. Profil kosong → 422 `profil_wajib`.

**3. Detail versi** — `GET /api/v1/ml/tanggapan/{document_id}/versi/{nomor_versi}?profil=<wajib>`
- **Respons (TanggapanVersiDetail):** field riwayat ditambah `sudah` utuh (untuk mengisi kembali editor).
- Versi tidak ada untuk (dokumen, profil) tersebut → 404 `versi_tidak_ditemukan`.

**4. Ekspor memakai versi** — `POST /api/v1/ml/tanggapan/{document_id}/ekspor?profil=<id>&versi=<n>` (11.11)
- `versi` (opsional, integer ≥ 1): `sudah` diambil dari versi tersimpan (dokumen, `profil`, `versi`) lalu diteruskan ke layanan analisa dan dipakai sebagai isi surat: tanggapan analis per pasal pada versi itu **menggantikan** usulan sistem, pasal yang kosong tetap memakai usulan sistem, dan pasal non-wajib yang diisi ikut dimasukkan setelah pasal wajib (aturan lengkap: "Tanggapan analis di surat" pada 11.11). Berkas dari versi yang berbeda memuat teks versi masing-masing.
- `versi` tanpa `profil` → 422 `profil_wajib`; versi tidak ada → 404 `versi_tidak_ditemukan`; `versi` bersama body `sudah` yang tidak kosong → 422 `versi_dan_sudah` ("Pilih salah satu: versi tersimpan atau isian sudah."). Body `sudah: {}` bersama `versi` diperbolehkan (diabaikan).
- Tanpa `versi`: perilaku 11.11 tidak berubah.
- Audit `EXPORT_TANGGAPAN_POV` mendapat kunci `versi` (nomor versi) bila query `versi` dipakai; tanpa `versi`, kunci tersebut tidak dicantumkan (dibaca sebagai null).

- **Kode Galat (ringkas):** 401, 403, 404 (dokumen / `dokumen_nonaktif` / `versi_tidak_ditemukan`), 422 (`bukan_draft`, `sudah_tidak_valid`, `profil_wajib`, `versi_dan_sudah`, validasi body).
- **Audit:** `SIMPAN_VERSI_TANGGAPAN` (document_id, profil, nomor_versi, jumlah_pasal, baru) untuk setiap simpan, termasuk yang identik (`baru: false`). Isi teks `sudah` dan `catatan_versi` **tidak** dicatat.
- **Alur yang disarankan untuk frontend:**
  1. Susun draft: `POST /tanggapan/{id}?profil=…` (11.10), editor per pasal diisi dari `pasal_berdampak[]`.
  2. Analis menyunting tanggapan per pasal (state `sudah`).
  3. "Simpan versi": `POST /tanggapan/{id}/versi` dengan `{profil, sudah, catatan_versi}`; tampilkan "Versi N tersimpan" (201) atau "Tidak ada perubahan sejak versi N" (200, `baru: false`).
  4. Riwayat: `GET /tanggapan/{id}/versi?profil=…`.
  5. Buka versi: `GET /tanggapan/{id}/versi/{n}?profil=…`, isi editor dengan `sudah` (lalu boleh susun ulang draft 11.10 dengan body `sudah` tersebut).
  6. Ekspor: `POST /tanggapan/{id}/ekspor?profil=…&versi=n` tanpa body `sudah`.

### 11.13 Galat Gerbang Layanan Analisa (berlaku untuk semua `/api/v1/ml/*`)
| HTTP | `detail.code` | Arti |
|---|---|---|
| 503 | `layanan_analisa_belum_dikonfigurasi` | `ML_SERVICE_URL` kosong di backend. |
| 503 | `layanan_analisa_tidak_tersedia` | Layanan analisa tidak dapat dihubungi (koneksi ditolak / galat jaringan). |
| 504 | `layanan_analisa_timeout` | Permintaan melebihi batas waktu. |
| 502 | `layanan_analisa_jawaban_tidak_valid` | Layanan analisa menjawab, tetapi isinya bukan JSON. Memuat `status_layanan` (status HTTP asli layanan analisa). |

- **`status_layanan` ≥ 500** berarti layanan analisa **crash** dan mengembalikan halaman galat teks/HTML, mis. berkas konfigurasi tidak ada (insiden 30 Nov: `/opt/hero/config/pov.yaml`). Periksa log layanan analisa dan konfigurasinya di VPS; log backend mencatat satu baris `Jawaban layanan analisa bukan JSON: <method> <path> status_layanan=… content-type=… cuplikan="…"` (cuplikan isi maks 300 karakter).
- Status lain (mis. 200/404 dengan isi bukan JSON) berarti jawaban tidak sesuai kontrak (proxy/alamat salah).
- Isi jawaban layanan analisa **tidak** diteruskan ke klien (dapat memuat path server / traceback).
- Jawaban JSON berstatus galat dari layanan analisa (mis. 500 `{"detail": "..."}`) tetap diteruskan apa adanya.
- Fallback cache analisa (11.3) hanya untuk 503/504; 502 tidak memakai hasil tersimpan.

```json
{
  "detail": {
    "code": "layanan_analisa_jawaban_tidak_valid",
    "message": "Layanan analisa mengalami galat internal (HTTP 500) dan tidak mengirim jawaban JSON. Periksa log layanan analisa.",
    "status_layanan": 500
  }
}
```

### 11.14 Analisa Latar Belakang (Job) dan Polling Status
Alternatif tak-sinkron untuk 11.3, dipakai terutama untuk `mode=ai` yang dapat berjalan lebih lama dari batas ~100 detik Cloudflare di depan API (permintaan sinkron akan diputus Cloudflare sebelum layanan analisa selesai). Hasil akhirnya sama dengan 11.3 (alur cache, penyimpanan hasil, dan penyaringan akses yang sama).

**1. Mulai job** — `POST /api/v1/ml/analisa/{document_id}/mulai`
- **Izin:** `ANALISA_JALANKAN`.
- **Parameter Query:**
  - `mode` (opsional): `deterministik` | `ai` — bawaan **`ai`** (berbeda dengan 11.3 yang bawaannya `deterministik`).
  - `segar` (opsional, bawaan `false`): paksa hitung ulang tanpa cache.
- **Pemeriksaan sebelum job dibuat:** 503 `layanan_analisa_belum_dikonfigurasi` bila `ML_SERVICE_URL` kosong; akses dokumen seperti 11.3 (404 dokumen tidak ditemukan / `dokumen_nonaktif`, 403 non-publik tanpa izin). Nilai `mode` di luar pilihan → 422.
- **Respons 200:**
  ```json
  {"job_id": "3f2c9a…", "status": "berjalan"}
  ```
- Galat layanan analisa (503/504/502, lihat 11.13) **tidak** dikembalikan di sini, melainkan muncul sebagai `error` pada polling.

**2. Polling status** — `GET /api/v1/ml/analisa-job/{job_id}`
- **Izin:** `ANALISA_JALANKAN`.
- **Respons 200:**
  - `job_id`, `status` (`berjalan` | `selesai` | `gagal`), `document_id`, `mode`, `berjalan_detik` (detik sejak job dimulai, 1 desimal).
  - `hasil` (hanya saat `selesai`): isi respons yang sama dengan 11.3, termasuk blok `cache`.
  - `error` (hanya saat `gagal`): `{"status_code": <int>, "detail": <isi galat>}` — mis. galat gerbang 11.13, atau 504 `analisa_terlalu_lama`.
  ```json
  {"job_id": "3f2c9a…", "status": "selesai", "document_id": 12, "mode": "ai", "berjalan_detik": 142.7, "hasil": {"…": "…"}}
  ```
  ```json
  {"job_id": "3f2c9a…", "status": "gagal", "document_id": 12, "mode": "ai", "berjalan_detik": 3.1,
   "error": {"status_code": 503, "detail": {"code": "layanan_analisa_tidak_tersedia", "message": "Layanan analisa tidak dapat dihubungi."}}}
  ```
- **404 `job_tidak_ditemukan`:** `job_id` salah, job sudah dibersihkan, atau (saat auth aktif) job dimulai oleh pengguna lain — kepemilikan tidak dibedakan dari "tidak ada" agar id job orang lain tidak bisa ditebak.
- **Batas waktu & masa simpan:**
  - Permintaan ke layanan analisa di dalam job memakai batas baca `ML_JOB_TIMEOUT_SECONDS` (bawaan 900 detik; ≤ 0 = tanpa batas) dan batas sambung `ML_CONNECT_TIMEOUT_SECONDS`.
  - Seluruh job dibatasi `ML_JOB_TIMEOUT_SECONDS + 60` detik; job yang masih `berjalan` lebih dari `ML_JOB_TIMEOUT_SECONDS + 120` detik ditandai `gagal` dengan 504 `analisa_terlalu_lama`.
  - Job `selesai`/`gagal` dibuang **1 jam setelah job dimulai**, ATAU lebih awal bila sudah ada **lebih dari 20 job selesai/gagal** (yang paling lama selesai dibuang lebih dulu; job yang masih `berjalan` tidak terkena batas ini). Setelah dibuang, polling job itu menghasilkan 404 `job_tidak_ditemukan`; hasil analisa yang berhasil tetap dapat diambil lewat 11.3 (cache).
  - Job disimpan **di memori proses backend**: hilang bila backend restart, dan tidak dibagi antar-worker (konsisten hanya dengan `UVICORN_WORKERS=1`, bawaan). Bila job hilang, mulai ulang.
- **Alur frontend yang disarankan:**
  1. `POST …/analisa/{id}/mulai?mode=ai` → simpan `job_id`.
  2. Poll `GET …/analisa-job/{job_id}` tiap beberapa detik (mis. 3–5 detik) selama `status = berjalan`; tampilkan `berjalan_detik`.
  3. `selesai` → tampilkan `hasil`; `gagal` → tampilkan pesan dari `error.detail` (lihat 11.13); 404 → job hilang/kedaluwarsa, tawarkan mulai ulang.

---

## 12. TABEL REFERENSI ENUM & LABEL BAHASA INDONESIA

<!-- AUTO:enum_tables -->
### 12.1 Jenis Sumber Dokumen (`JenisSumber`)

Field respons/parameter: `source_type`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `situs_web` | **Situs Web** | Situs eksternal (misal: JDIH ESDM) untuk perayapan berkas. |
| `folder_lokal` | **Folder Lokal** | Direktori penyimpanan lokal di peladen. |
| `onedrive_public` | **OneDrive Publik** | Tautan folder publik Microsoft OneDrive. |


### 12.2 Klasifikasi Akses Dokumen (`KlasifikasiAkses`)

Field respons/parameter: `access_classification`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `publik` | **Publik** | Dapat diakses oleh publik tanpa batasan login. |
| `non_publik` | **Non-Publik** | Dokumen internal atau rahasia yang memerlukan autentikasi. |


### 12.3 Peran Dokumen (`PeranDokumen`)

Field respons/parameter: `document_role`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `corpus_eksisting` | **Corpus Eksisting** | Dokumen regulasi induk/utama dalam basis pengetahuan. |
| `draft_kajian` | **Draft Kajian** | Dokumen pendukung atau draft rancangan kajian regulasi. |


### 12.4 Status Sesi Pemindaian (`StatusPindai`)

Field respons/parameter: `status`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `antrian` | **Dalam Antrian** | Sesi pemindaian baru dibuat dan menunggu worker. |
| `memindai` | **Sedang Memindai** | Crawler sedang merambati halaman dan mengumpulkan tautan. |
| `siap_dipilih` | **Siap Dipilih** | Pemindaian selesai, pengguna dapat memilih berkas. |
| `menarik` | **Sedang Menarik** | Worker sedang mengunduh berkas terpilih. |
| `selesai` | **Selesai** | Seluruh proses pemindaian dan penarikan telah rampung. |
| `gagal` | **Gagal** | Pemindaian atau penarikan mengalami kesalahan fatal. |
| `dibatalkan` | **Dibatalkan** | Sesi dibatalkan atas permintaan pengguna. |


### 12.5 Status Kecocokan Kandidat (`StatusKandidat`)

Field respons/parameter: `match_status`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `baru` | **Baru** | Berkas belum pernah ada di sistem HERO (default dicentang). |
| `sudah_ada` | **Sudah Ada** | Berkas persis sama sudah ada di Knowledge Base (tidak dapat ditarik ulang). |
| `mungkin_ada` | **Mungkin Ada** | Nama berkas mirip atau hash belum pasti (memerlukan tinjauan). |


### 12.6 Tujuan Penarikan Berkas (`TujuanTarik`)

Field respons/parameter: `destination`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `knowledge_base` | **Knowledge Base** | Dimasukkan ke basis pengetahuan HERO dan diekstrak metadata/pasal. |
| `unduh_folder` | **Unduh Folder (ZIP)** | Hanya diunduh sebagai berkas terkompresi ZIP tanpa diekstrak ke KB. |


### 12.7 Hasil Penarikan Berkas (`HasilTarik`)

Field respons/parameter: `pull_outcome`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `berhasil` | **Berhasil** | Berkas berhasil diunduh dan disimpan. |
| `duplikat` | **Duplikat** | Berkas terdeteksi duplikat saat ingest. |
| `gagal` | **Gagal** | Gagal mengunduh atau validasi format gagal. |
| `diunduh` | **Diunduh** | Tersimpan di direktori ekspor untuk ZIP. |


### 12.8 Status Pemrosesan Dokumen KB (`StatusPemrosesan`)

Field respons/parameter: `processing_status`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `diterima` | **Diterima** | Berkas PDF diterima di sistem, belum diproses. |
| `diproses` | **Diproses** | Teks dan layout sedang diekstrak oleh worker. |
| `perlu_koreksi` | **Perlu Koreksi** | Dokumen membutuhkan verifikasi/koreksi metadata manual oleh kurator. |
| `terindeks` | **Terindeks** | Teks dan metadata telah terindeks untuk pencarian. |
| `gagal` | **Gagal** | Gagal memproses dokumen pada salah satu tahapan pipeline. |
| `ditolak` | **Ditolak** | Dokumen ditolak karena tidak memenuhi kriteria regulasi. |


### 12.9 Status Keberlakuan Regulasi (`StatusKeberlakuan`)

Field respons/parameter: `status_keberlakuan`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `berlaku` | **Berlaku** | Peraturan sedang berlaku aktif. |
| `diubah` | **Diubah** | Sebagian ketentuan peraturan telah diubah. |
| `dicabut` | **Dicabut** | Peraturan telah dicabut seluruhnya oleh regulasi baru. |
| `tidak_diketahui` | **Tidak Diketahui** | Status keberlakuan belum dapat dipastikan. |
| `belum_berlaku` | **Belum Berlaku** | Peraturan telah disahkan tetapi tanggal berlakunya belum tiba. |


### 12.10 Kategori Kegagalan Ingest (`JenisKegagalan`)

Field respons/parameter: `failure_type`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `format_tidak_didukung` | **Format Tidak Didukung** | Berkas rusak, terenkripsi, bukan PDF valid (termasuk program/arsip berekstensi `.pdf`), atau PDF tidak aman (`reason_code: pdf_tidak_aman`, label "PDF tidak aman"). |
| `duplikat` | **Duplikat** | Berkas terdeteksi sebagai duplikat. |
| `ekstraksi_gagal` | **Ekstraksi Gagal** | Gagal mengekstrak teks dari berkas. |
| `ocr_gagal` | **OCR Gagal** | Gagal menjalankan OCR pada berkas hasil pemindaian. |
| `metadata_tidak_lengkap` | **Metadata Tidak Lengkap** | Metadata wajib tidak berhasil diperoleh. |
| `sumber_tidak_dapat_diakses` | **Sumber Tidak Dapat Diakses** | Koneksi timeout, 404, atau 403 saat mengunduh sumber. |
| `kesalahan_internal` | **Kesalahan Internal** | Kesalahan internal lainnya pada sistem. |


### 12.11 Status Tindak Lanjut Kegagalan (`StatusTindakLanjut`)

Field respons/parameter: `follow_up_status`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `belum_ditangani` | **Belum Ditangani** | Kegagalan baru tercatat dan belum ditangani. |
| `diproses_ulang` | **Diproses Ulang** | Proses retry sedang berjalan. |
| `diabaikan` | **Diabaikan** | Kegagalan ditutup: diabaikan kurator, tercatat sebagai duplikat, atau ditutup otomatis oleh sistem karena ekstraksi ulang dokumennya berhasil (lihat Integrasi Ekstraksi; audit `UPDATE_FAILURE` dengan `alasan_tutup: "ekstraksi_ulang_berhasil"`). |


### 12.12 Jenis Tugas Ingest (`JenisJobIngest`)

Field respons/parameter: `job_type`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `scraping` | **Scraping / Pull** | Penarikan berkas dari pemindaian situs web. |
| `unggah_manual` | **Unggah Manual** | Unggah berkas langsung melalui antarmuka web. |
| `sinkron_folder` | **Sinkronisasi Folder** | Pemindaian folder lokal atau OneDrive. |


### 12.13 Status Tugas Ingest (`StatusJobIngest`)

Field respons/parameter: `job_status`

| Nilai Enum (Backend) | Label UI Indonesia | Keterangan |
|---|---|---|
| `antrian` | **Antrian** | Tugas telah dijadwalkan. |
| `berjalan` | **Berjalan** | Tugas sedang aktif diproses. |
| `selesai` | **Selesai** | Tugas telah selesai dengan sukses. |
| `gagal` | **Gagal** | Tugas berhenti karena kesalahan fatal. |


<!-- /AUTO:enum_tables -->

### 12.14 Kode Bidang / Sektor (`bidang`)

Field `bidang` pada dokumen KB berisi **kode kategori baku** (issue #275). Sumber aturan: `pipeline/config/kategori.yaml` (ADR-07, satu sumber aturan); backend memakai salinannya di `app/services/bidang_baku.py` yang dijaga tes sinkron.

| Kode | Label UI | Contoh nilai lama yang disatukan |
|---|---|---|
| `perbankan` | Perbankan | `Perbankan`, `Perbankan; Syariah` |
| `pasar-modal` | Pasar Modal, Derivatif & Bursa Karbon | `Pasar Modal`, `Pasar Modal, Keuangan Derivatif, dan Bursa Karbon` |
| `iknb` | Industri Keuangan Non-Bank | `IKNB`, `IKNB (Sebelum UU Nomor 4 Tahun 2023)`, `Perasuransian, Penjaminan, dan Dana Pensiun`, `Asuransi`, `Fintech`, `PPDP`, `PVML` |
| `perlindungan-konsumen` | Perilaku Usaha & Pelindungan Konsumen | `EPK`, `Perilaku Pelaku Usaha Jasa Keuangan, Edukasi dan Pelindungan Konsumen` |
| `teknologi-informasi` | Teknologi Informasi & Inovasi Keuangan Digital | `Tata Kelola IT & AI`, `Teknologi Informasi`, `Inovasi Teknologi Sektor Keuangan, …` |
| `apu-ppt` | APU-PPT | `APU PPT` |
| `tata-kelola` | Tata Kelola & Manajemen Risiko | — |
| `kelembagaan` | Kelembagaan OJK | — |

- Berlaku saat backend **menulis** `bidang`: unggah manual, tarik kandidat ke KB, `PATCH /documents/{id}/metadata`, endpoint internal ekstraksi, dan hasil `extract-metadata`.
- Nilai yang tidak dikenali (mis. `BMKS`) disimpan apa adanya, hanya spasinya dirapikan. Tidak ada sektor → `null` (bukan `lain-lain`).
- `bidang` pada kandidat pindaian (`ScanCandidate`) tetap label asli situs sumber; dinormalkan saat kandidat ditarik menjadi dokumen.
- Untuk tampilan, petakan kode ke label UI di tabel ini.

---

## 13. DAFTAR KODE GALAT HTTP & PENANGANAN DI UI

| Kode HTTP | Makna Teknis | Penyebab Umum | Aksi UI yang Disarankan |
|---|---|---|---|
| **400 Bad Request** | Permintaan tidak valid | URL sumber tidak valid, folder di luar akar yang diizinkan | Tampilkan banner galat dengan pesan dari respons. |
| **401 Unauthorized** | Autentikasi diperlukan | Saat auth aktif: token tidak ada (`"Otentikasi diperlukan"` / `"Token otentikasi tidak ditemukan"`), tidak valid atau kedaluwarsa (`"Token tidak valid atau telah kedaluwarsa"`), akun nonaktif (`"Akun pengguna tidak aktif"`); login gagal (`"Kredensial salah"`) | Hapus token tersimpan dan arahkan ke halaman login. |
| **403 Forbidden** | Akses ditolak | Mengakses PDF non-publik saat mode proteksi aktif | Tampilkan dialog izin akses atau peringatan login. |
| **404 Not Found** | Data tidak ditemukan | ID dokumen, scan, atau sumber tidak ditemukan | Arahkan pengguna kembali ke halaman daftar. |
| **409 Conflict** | Konflik status | Sesi sedang berjalan atau mencoba retry job aktif | Berikan notifikasi bahwa proses sedang berjalan di latar belakang. |
| **413 Payload Too Large** | Berkas melebihi batas | Ukuran unggah PDF melebihi batas (default 25 MB) | Peringatkan pengguna untuk mengunggah berkas lebih kecil. |
| **422 Unprocessable** | Validasi skema gagal | Komponen format nama salah, field wajib kosong | Sorot field formulir yang bersangkutan dengan pesan spesifik. |
| **502 Bad Gateway** | Layanan analisa menjawab bukan JSON | `layanan_analisa_jawaban_tidak_valid` dengan `status_layanan` (status asli layanan analisa; ≥ 500 = layanan analisa crash) — lihat 11.13 | Tampilkan pesan coba lagi beberapa saat; laporkan ke admin bila berulang. |
| **503 Service Unavailable** | Layanan database/analisa tidak tersedia | Koneksi database terputus; layanan analisa belum dikonfigurasi (`layanan_analisa_belum_dikonfigurasi`) atau tidak dapat dihubungi (`layanan_analisa_tidak_tersedia`) — lihat 11.13 | Tampilkan pesan coba lagi beberapa saat. |
| **504 Gateway Timeout** | Layanan analisa melebihi batas waktu | `layanan_analisa_timeout` (permintaan sinkron) atau `analisa_terlalu_lama` (job 11.14) — lihat 11.13 | Tampilkan pesan bahwa proses terlalu lama; untuk analisa AI gunakan job (11.14). |

> **Catatan Cloudflare/proxy:** API publik diakses lewat Cloudflare yang memutus permintaan lebih dari ~100 detik. Respons yang dibuat Cloudflare/reverse proxy sendiri (mis. 502/524) tidak membawa header CORS, sehingga di browser terlihat sebagai galat jaringan (status 0, "Tidak dapat terhubung"), bukan galat dari backend. Bila UI melihat status 0 pada permintaan panjang, periksa batas waktu proxy, bukan kode di atas.

---

## 14. CATATAN & PERTANYAAN UNTUK FRONTEND

1. **Komponen Penamaan Berulang:** Backend mengizinkan tombol komponen penamaan yang sama diklik lebih dari sekali (misal: `["tahun", "nama", "tahun"]`). Apakah UI telah mendukung representasi chip/badge yang dapat diurutkan secara drag-and-drop?
2. **Karakter Pemisah Penamaan:** Pemisah default adalah spasi `" "`. Pilihan lain adalah `"_"` dan `"-"`. Jika pengguna tidak memilih pemisah, backend otomatis menggunakan spasi.
3. **Pemberitahuan Status Asinkron:** Disarankan agar frontend menggunakan library seperti React Query / SWR dengan konfigurasi `refetchInterval: 2000` saat sesi berada dalam status `memindai` atau `menarik`.

---

## 15. LAYANAN INTERNAL LAPISAN DATA

Bagian ini mendokumentasikan antarmuka endpoint internal khusus integrasi service-to-service antara lapisan data / worker (Fathir) dan HERO Backend. Seluruh endpoint internal dilindungi oleh header autentikasi `X-Internal-API-Key`.

### 15.1 Sinkronisasi Relasi Antar Regulasi
- **Method & Path:** `POST /api/v1/internal/relations`
- **Header Keamanan:** `X-Internal-API-Key: <kunci>` (Wajib). Mengembalikan `401 Unauthorized` jika kunci tidak valid atau tidak disertakan.
- **Batasan Payload:** Maksimal 5.000 relasi per satu kali panggilan batch.
- **Body JSON:**
```json
{
  "relations": [
    {
      "src": "POJK|10|2026",
      "dst": "POJK|1|2020",
      "rel": "MENGUBAH",
      "sebagian": 0,
      "pasal_terkait": null,
      "asal": "ekstraksi",
      "bukti": "Mengubah POJK 1/2020 tentang Tata Kelola"
    }
  ],
  "node_status": [
    {
      "key": "POJK|1|2020",
      "status": "diubah"
    }
  ],
  "replace_all": false
}
```
- **Respons (200 OK):**
```json
{
  "inserted": 1,
  "updated": 0,
  "skipped": 0,
  "deleted": 0,
  "documents_status_changed": 1
}
```
- **Keterangan:**
  - `rel`: Jenis relasi hukum (`MENGUBAH` | `MENCABUT` case-insensitive). Relasi di luar dua jenis ini diabaikan (`skipped`).
  - `sebagian`: Boolean atau integer 0/1 (`0` = penuh, `1` = sebagian).
  - `replace_all`: Jika `true`, relasi lama di database yang tidak tercantum dalam daftar kiriman baru akan dihapus bersih.
  - `documents_status_changed`: Jumlah dokumen di Knowledge Base yang status keberlakuannya otomatis diperbarui.

### 15.2 Menandai Cache Analisa Usang

Endpoint ini digunakan oleh lapisan data untuk menandai cache hasil analisa lama sebagai usang ketika mesin analisa ML (aturan/model) diperbarui dan di-deploy ulang.

- **Kapan Dipanggil:** **Setiap kali mesin analisa diperbarui dan di-deploy** oleh worker / alur CI/CD lapisan data.
- **Method & Path:** `POST /api/v1/internal/analysis-cache/invalidate`
- **Header Keamanan:** `X-Internal-API-Key: <kunci>` (Wajib, gunakan nilai `INTERNAL_API_KEY` dari environment). Mengembalikan `401 Unauthorized` jika kunci salah atau tidak disertakan.
- **Header Tambahan:** `Content-Type: application/json`
- **Body JSON (seluruh field opsional):**
```json
{
  "versi_mesin": "v2.1",
  "kind": "analisa",
  "document_ids": [12, 15],
  "alasan": "mesin v2.1: kerangka BAB & metrik"
}
```
- **Aturan Pemfilteran:**
  - Hanya baris dengan `usang_sejak IS NULL` yang akan ditandai (bersifat idempoten).
  - Bila `versi_mesin` diisi, hanya baris yang `ml_version IS DISTINCT FROM versi_mesin` yang ditandai. Baris yang sudah dihitung dengan versi mesin baru tidak ikut ditandai.
  - Bila `versi_mesin` kosong/null, menandai semua baris yang lolos filter lainnya.
  - `kind` (`analisa` atau `harmonisasi`) dan `document_ids` dapat digunakan untuk mempersempit cakupan invalidasi. `document_ids: []` akan mengembalikan `422 Unprocessable Entity`.
  - Nilai default `alasan`: `"mesin {versi_mesin}"` bila `versi_mesin` disertakan, atau `"ditandai lapisan data"`.
- **Contoh Permintaan (`curl`):**
```bash
curl -X POST "http://localhost:8000/api/v1/internal/analysis-cache/invalidate" \
  -H "X-Internal-API-Key: <kunci>" \
  -H "Content-Type: application/json" \
  -d '{
    "versi_mesin": "v2.1",
    "kind": "analisa",
    "document_ids": [12, 15],
    "alasan": "mesin v2.1: kerangka BAB & metrik"
  }'
```
- **Respons (200 OK):**
```json
{
  "ditandai": 2,
  "sudah_usang_sebelumnya": 0,
  "versi_mesin": "v2.1",
  "kind": "analisa"
}
```
- **Arti Respons:**
  - `ditandai`: Jumlah baris cache yang baru saja berhasil ditandai usang pada pemanggilan ini.
  - `sudah_usang_sebelumnya`: Jumlah baris dalam kriteria filter yang sudah berstatus usang sebelum panggilan ini dieksekusi.
  - `versi_mesin`: Versi mesin analisa target yang dikirimkan pada permintaan.
  - `kind`: Kategori jenis analisa yang difilter, atau `null` jika mencakup semua jenis.

### 15.3 Komputasi Ulang Status Keberlakuan Regulasi

Endpoint ini digunakan oleh lapisan data/infra untuk melakukan evaluasi ulang status keberlakuan dokumen secara massal (misal melalui timer/cron harian) ketika tanggal berlaku suatu regulasi telah tiba.

- **Method & Path:** `POST /api/v1/internal/documents/status/recompute`
- **Header Keamanan:** `X-Internal-API-Key: <kunci>` (Wajib). Mengembalikan `401 Unauthorized` jika kunci salah atau tidak disertakan.
- **Tujuan & Perilaku:**
  - Memeriksa seluruh dokumen Knowledge Base yang memiliki `effective_date IS NOT NULL` dan `status_source` bernilai `tanggal_berlaku` atau `None`.
  - Menjalankan fungsi `recompute_status()` untuk mengevaluasi status: dokumen yang tanggal berlakunya telah tiba (`effective_date <= hari ini`) otomatis beralih dari `belum_berlaku` menjadi `berlaku`.
  - Menghasilkan satu entri jejak audit `STATUS_RECOMPUTED` yang memuat jumlah dokumen diperiksa dan diubah.
- **Contoh Permintaan (`curl`):**
```bash
curl -X POST "http://localhost:8000/api/v1/internal/documents/status/recompute" \
  -H "X-Internal-API-Key: <kunci>"
```
- **Respons (200 OK):**
```json
{
  "diperiksa": 120,
  "berubah": 2
}
```

---

## 16. PERAN & HAK AKSES (US-01)

Sistem otorisasi HERO Backend menggunakan kontrol akses berbasis peran (RBAC) yang terpusat pada matriks hak akses `HAK_AKSES_PERAN`.

Matriks itu adalah izin **bawaan** tiap peran. Sebuah akun boleh punya daftar izin sendiri (`izin_khusus`) yang **menggantikan** seluruh bawaan perannya. Yang dipakai untuk setiap keputusan akses adalah **izin efektif**:

| Kondisi akun | Izin efektif |
|---|---|
| `izin_khusus` = `null` | Bawaan peran (matriks 16.1) |
| `izin_khusus` = daftar kode | Tepat isi daftar itu |
| `izin_khusus` = `[]` | Tidak punya izin apa pun |
| Akun nonaktif | Tidak punya izin apa pun |

Perubahan izin langsung berlaku pada permintaan berikutnya, tanpa login ulang.

> **Catatan Mode Autentikasi:**
> Selama konfigurasi lingkungan `AUTH_ENABLED=false` (default pengujian dan staging), endpoint operasional terbuka tanpa token dan tanpa pengecekan peran, **dengan dua pengecualian**:
> - **Endpoint administratif** (`/api/v1/users`, `/api/v1/audit-logs`, memakai `perlu_izin_admin`): bila `ADMIN_BUTUH_KUNCI_SAAT_AUTH_MATI=true` (bawaan), wajib header `X-Internal-API-Key` yang cocok dengan `INTERNAL_API_KEY`; tanpa/keliru → `403 {"detail": {"code": "butuh_login", "message": "Endpoint ini hanya tersedia saat login aktif (AUTH_ENABLED=true) atau dengan kunci internal."}}`. Hanya bila variabel itu `false` endpoint ini terbuka tanpa kunci. Inilah penyebab 403 pada `/audit-logs` di staging saat login nonaktif.
> - **Dokumen korpus non-publik**: bila `PROTECT_NON_PUBLIC_WHEN_AUTH_DISABLED=true` (bawaan), tetap ditolak 403 (lihat 16.2).
> Ketika `AUTH_ENABLED=true` diaktifkan, seluruh endpoint yang dilindungi mewajibkan header `Authorization: Bearer <token_jwt>` dan memvalidasi izin pengguna.

### 16.1 Matriks Hak Akses Peran (Bawaan)

| Izin | Analis | Admin KB | Admin Sistem | Pilot User | Deskripsi & Cakupan Fitur |
|---|:---:|:---:|:---:|:---:|---|
| `KB_BACA` | ✅ | ✅ | — | — | Cari dan lihat dokumen KB, detail pasal, kategori, summary dashboard, penamaan berkas, job ingest, status ML |
| `KB_BACA_NONPUBLIK` | ✅ | ✅ | — | — | Buka/unduh teks dan PDF dokumen berkategori non-publik |
| `DOKUMEN_UNGGAH` | ✅ | — | — | — | Unggah dokumen manual PDF (`POST /api/v1/ingest/upload-pdf`) |
| `METADATA_KOREKSI` | ✅ | — | — | — | Koreksi metadata dokumen manual dan akses antrean `needs-review` |
| `KEGAGALAN_KELOLA` | ✅ | — | — | — | Monitoring kegagalan ingest dan pemicu pemrosesan ulang (retry) |
| `ANALISA_JALANKAN` | ✅ | — | — | — | Eksekusi analisa pasal, pencarian klausul, harmonisasi regulasi, banding hasil, riwayat eksekusi |
| `ANALISA_EKSPOR` | ✅ | — | — | — | Ekspor hasil analisa ke format DOCX, CSV, atau JSON |
| `MODE_ATUR` | ✅ | — | ✅ | — | Konfigurasi mode pemrosesan sistem |
| `SUMBER_KELOLA` | — | ✅ | — | — | Manajemen situs sumber scraping, folder lokal, dan sesi pemindaian/penarikan |
| `KB_KELOLA` | — | ✅ | — | — | Pembuatan kategori KB, penempatan folder (`kb/`), dan aktivasi/deaktivasi dokumen |
| `STATUS_UBAH` | — | ✅ | — | — | Pembaruan manual status keberlakuan dokumen (`PUT /documents/{id}/status`) |
| `AUDIT_BACA` | — | — | ✅ | — | Membaca jejak audit aktivitas sistem (`GET /api/v1/audit-logs/`) |
| `PENGGUNA_KELOLA` | — | — | ✅ | — | Manajemen akun pengguna (`GET`, `POST`, `PATCH /api/v1/users/`) |
| `TANGGAPAN_TINJAU` | ✅ | — | — | ✅ | Peninjauan tanggapan draft regulasi (Fase 4) |
| `DRAFT_PUBLIKASI` | — | ✅ | — | — | Persetujuan publikasi draft kajian |

### 16.2 Format Respons Galat Otorisasi (401 & 403)

1. **401 Unauthorized:**
   - Tanpa header `Authorization` atau token kedaluwarsa:
     ```json
     {
       "detail": "Otentikasi diperlukan"
     }
     ```
   - Akun pengguna berstatus nonaktif (`is_active: false`):
     ```json
     {
       "detail": "Akun pengguna tidak aktif"
     }
     ```

2. **403 Forbidden (`akses_ditolak` atau `butuh_login`):**
   - Pengguna aktif tetapi izin efektifnya tidak memuat izin fitur yang diminta:
     ```json
     {
       "detail": {
         "code": "akses_ditolak",
         "izin": "AUDIT_BACA",
         "peran": "analis"
       }
     }
     ```
   - Endpoint administratif (`/users`, `/audit-logs`) diakses saat `AUTH_ENABLED=false` tanpa header kunci internal yang valid:
     ```json
     {
       "detail": {
         "code": "butuh_login",
         "message": "Endpoint ini hanya tersedia saat login aktif (AUTH_ENABLED=true) atau dengan kunci internal."
       }
     }
     ```
   - Dokumen non-publik diakses saat `AUTH_ENABLED=true` oleh pengguna tanpa izin `KB_BACA_NONPUBLIK`:
     ```json
     {
       "detail": {
         "code": "akses_ditolak",
         "izin": "KB_BACA_NONPUBLIK"
       }
     }
     ```
   - Dokumen non-publik diakses saat `AUTH_ENABLED=false`:
     ```json
     {
       "detail": "Dokumen non-publik hanya dapat dibuka setelah login diaktifkan."
     }
     ```

3. **429 Too Many Requests (Lockout Login):**
   - Melebihi batas percobaan login gagal (5 kali per akun atau 30 kali per IP dalam jendela 15 menit):
     ```json
     {
       "detail": "Terlalu banyak percobaan login. Coba lagi dalam 15 menit."
     }
     ```
     Header respons menyertakan `Retry-After: <detik>`.

### 16.3 Profil Pengguna & Hak Akses Aktif (`/api/v1/auth/me`)

Endpoint ini digunakan antarmuka pengguna (frontend) untuk merender navigasi dan menu sesuai izin efektif pengguna yang sedang login. `izin` selalu berisi izin efektif; `pakai_izin_khusus` bernilai `true` bila akun memakai izin khusus.

- **Method & Path:** `GET /api/v1/auth/me`
- **Header:** `Authorization: Bearer <token_jwt>` (Wajib bila auth aktif)
- **Respons saat `AUTH_ENABLED=true` (200 OK):**
  ```json
  {
    "auth_enabled": true,
    "username": "budi_analis",
    "nama_lengkap": "Budi Santoso",
    "unit_kerja": "Biro Hukum & Kepatuhan",
    "role": "analis",
    "izin": [
      "ANALISA_EKSPOR",
      "ANALISA_JALANKAN",
      "DOKUMEN_UNGGAH",
      "KB_BACA",
      "KB_BACA_NONPUBLIK",
      "KEGAGALAN_KELOLA",
      "METADATA_KOREKSI",
      "MODE_ATUR",
      "TANGGAPAN_TINJAU"
    ],
    "pakai_izin_khusus": false
  }
  ```
- **Respons saat `AUTH_ENABLED=false` (200 OK):**
  ```json
  {
    "auth_enabled": false
  }
  ```

### 16.4 Manajemen Akun Pengguna (`/api/v1/users`)

Seluruh endpoint di bawah prefix `/api/v1/users` dilindungi oleh izin `PENGGUNA_KELOLA` (bawaan: Admin Sistem; dapat diberikan ke akun lain lewat `izin_khusus`).

#### A. Daftar Pengguna
- **Method & Path:** `GET /api/v1/users/`
- **Query Parameter (Opsional):**
  - `role`: Filter peran pengguna (`analis` | `admin_kb` | `admin_sistem` | `pilot_user`)
  - `is_active`: Filter status aktif (`true` | `false`)
- **Respons (200 OK):**
  ```json
  [
    {
      "id": 1,
      "username": "admin_hero",
      "nama_lengkap": "Administrator Sistem",
      "unit_kerja": "Divisi TI",
      "role": "admin_sistem",
      "is_active": true,
      "created_at": "2026-10-19T08:00:00Z",
      "izin_khusus": null,
      "izin_efektif": ["AUDIT_BACA", "MODE_ATUR", "PENGGUNA_KELOLA"]
    }
  ]
  ```
  *(Catatan: Hash password tidak pernah disertakan dalam respons).*
- `izin_khusus` dan `izin_efektif` urut abjad. Untuk akun nonaktif `izin_efektif` selalu `[]`; untuk mengisi kotak centang gunakan `izin_khusus`, atau `bawaan_peran[role]` dari katalog bila `null`.

#### B. Buat Pengguna Baru
- **Method & Path:** `POST /api/v1/users/`
- **Body JSON:**
  ```json
  {
    "username": "siti_adminkb",
    "password": "PasswordAman123!",
    "role": "admin_kb",
    "nama_lengkap": "Siti Rahmawati",
    "unit_kerja": "Pustaka Regulasi",
    "izin_khusus": null
  }
  ```
- `izin_khusus` opsional; tidak dikirim atau `null` = ikut bawaan peran. Aturan isinya sama dengan bagian C.
- `nama_lengkap` dan `unit_kerja` opsional; spasi di awal/akhir dibuang, dan teks kosong disimpan sebagai `null`.
- **Validasi & Proteksi:**
  - Password minimal 12 karakter (di-hash dengan bcrypt, `[:72]`).
  - Username harus unik (mengembalikan `409 Conflict` dengan kode `username_terdaftar` bila sudah ada).
- **Respons (201 Created):** Objek data pengguna baru tanpa hash password.

#### C. Pembaruan Akun Pengguna
- **Method & Path:** `PATCH /api/v1/users/{id}`
- **Body JSON (Field bersifat opsional):**
  ```json
  {
    "role": "analis",
    "is_active": false,
    "nama_lengkap": "Siti Rahmawati S.H.",
    "unit_kerja": "Biro Analisis Hukum",
    "password": "PasswordBaru456!",
    "izin_khusus": ["AUDIT_BACA", "KB_BACA"]
  }
  ```
- **Aturan `nama_lengkap` dan `unit_kerja`:**

  | Yang dikirim | Hasil |
  |---|---|
  | Field tidak dikirim | Tidak berubah |
  | `null`, `""`, atau hanya spasi | Dikosongkan (`null`) |
  | Teks | Disimpan setelah spasi di awal/akhir dibuang |

  Bila hasilnya sama dengan nilai lama, tidak ada entri audit.
- **Aturan `izin_khusus`:**

  | Yang dikirim | Hasil |
  |---|---|
  | Field tidak dikirim, peran tidak berganti | Tidak berubah |
  | Field tidak dikirim, peran berganti | Kembali ke `null` (ikut bawaan peran baru) |
  | `null` | Kembali ke bawaan peran |
  | Daftar kode (termasuk `[]`) | Disimpan; duplikat dibuang dan diurutkan |

  `role` dan `izin_khusus` boleh dikirim sekaligus; nilai yang dikirim yang dipakai. Mengirim `role` yang sama dengan peran sekarang tidak dianggap ganti peran.
- **Validasi `izin_khusus` (422):**
  - Kode di luar daftar izin → format validasi standar (bagian 1.3).
  - Izin prasyarat (`butuh` di katalog, bagian D) belum disertakan:
    ```json
    {
      "detail": {
        "code": "izin_tidak_lengkap",
        "message": "Izin yang dipilih belum lengkap. Tambahkan juga: Baca Knowledge Base.",
        "kurang": ["KB_BACA"]
      }
    }
    ```
- **Aturan Proteksi Integritas:**
  1. **409 `admin_terakhir`:** Ditolak bila perubahan akan menyebabkan tidak ada lagi Admin Sistem aktif di sistem.
  2. **409 `ubah_diri_sendiri`:** Admin Sistem dilarang menonaktifkan atau menurunkan peran akun miliknya sendiri demi mencegah penguncian akses tak terpulihkan.
  3. **409 `cabut_izin_sendiri`:** Perubahan membuat akun sendiri kehilangan `PENGGUNA_KELOLA`. Izin lain milik sendiri boleh diubah. Tidak berlaku saat `AUTH_ENABLED=false`. Pesan: "Anda tidak dapat mencabut hak Kelola pengguna dari akun Anda sendiri."
  4. **409 `pengelola_terakhir`:** Perubahan (izin khusus, peran, atau penonaktifan) membuat tidak ada lagi akun aktif dengan `PENGGUNA_KELOLA` efektif. Tetap berlaku saat `AUTH_ENABLED=false`. Pesan: "Minimal harus ada satu akun aktif yang memiliki hak Kelola pengguna."

  Bentuk galat: `{"detail": {"code": "...", "message": "..."}}`. Bila beberapa aturan kena sekaligus, urutan yang dilaporkan: `ubah_diri_sendiri`, `admin_terakhir`, `cabut_izin_sendiri`, `pengelola_terakhir`.
- **Jejak audit:** perubahan hak dicatat di `UPDATE_USER` (atau `CREATE_USER` bila akun dibuat dengan izin khusus) dengan `izin_khusus_sebelum`, `izin_khusus_sesudah`, `izin_efektif_sebelum`, dan `izin_efektif_sesudah`. Field `izin_khusus_*` hanya ada bila nilainya berubah. Tanpa perubahan nyata, tidak ada entri audit.

#### D. Katalog Izin
- **Method & Path:** `GET /api/v1/users/katalog-izin`
- **Respons (200 OK, dipotong):** 15 entri `izin`, urutannya adalah urutan tampil yang disarankan.
  ```json
  {
    "izin": [
      {
        "kode": "KB_BACA_NONPUBLIK",
        "label": "Baca dokumen non-publik",
        "kelompok": "Knowledge Base",
        "keterangan": "Membuka dan mengunduh dokumen berklasifikasi non-publik.",
        "butuh": ["KB_BACA"]
      }
    ],
    "bawaan_peran": {
      "admin_sistem": ["AUDIT_BACA", "MODE_ATUR", "PENGGUNA_KELOLA"],
      "pilot_user": ["TANGGAPAN_TINJAU"]
    }
  }
  ```
- `kelompok`: Knowledge Base, Ingest, Analisa, Administrasi.
- `butuh`: izin yang wajib ikut dicentang. `KB_BACA_NONPUBLIK`, `KB_KELOLA`, `STATUS_UBAH`, `DRAFT_PUBLIKASI`, `METADATA_KOREKSI` butuh `KB_BACA`; `ANALISA_EKSPOR` butuh `ANALISA_JALANKAN`; lainnya `[]`.

### 16.5 Jejak Audit Aktivitas (`GET /api/v1/audit-logs/`)

- **Method & Path:** `GET /api/v1/audit-logs/`
- **Proteksi Akses:**
  - Saat `AUTH_ENABLED=true`: Wajib memiliki token dengan izin `AUDIT_BACA` (Admin Sistem).
  - Saat `AUTH_ENABLED=false`: Jika `ADMIN_BUTUH_KUNCI_SAAT_AUTH_MATI=true` (default), wajib menyertakan header `X-Internal-API-Key` yang cocok dengan `INTERNAL_API_KEY`. Bila tidak ada atau keliru, mengembalikan `403 Forbidden` (`butuh_login`).
- **Penyembunyian IP saat Autentikasi Nonaktif:** Selama `AUTH_ENABLED=false`, seluruh entri respons mengembalikan `ip_address: null` demi privasi pada akses terbuka, tanpa mengubah data asli alamat IP yang tersimpan di basis data. Saat `AUTH_ENABLED=true`, nilai alamat IP asli yang tersimpan di database dikembalikan pada setiap entri riwayat audit.
- **Query Parameter (Opsional):**
  - `action`: Filter kode aksi (mis. `LOGIN`, `UPLOAD_DOCUMENT`, `PLACE_DOCUMENT`).
  - `user_id`: Filter ID pengguna.
  - `target_resource`: Filter prefix sumber daya target (mis. `document:12`).
  - `mode`: Filter mode analisa (`deterministik` | `ai`).
  - `ada_detail`: Filter ketersediaan detail (boolean). `true` → hanya entri dengan `detail` tidak null dan bukan `{}`; `false` → hanya entri dengan `detail` null/kosong; `null` → seluruh entri.
  - `dari`: Waktu awal filter rentang timestamp (ISO 8601, inklusif).
  - `sampai`: Waktu akhir filter rentang timestamp (ISO 8601, inklusif).
- **Respons (200 OK):** Daftar entri, terbaru lebih dulu.
  ```json
  [
    {
      "id": 812,
      "user_id": 3,
      "username": "siti_adminkb",
      "action": "LOGIN",
      "target_resource": "user:3",
      "detail": {"username": "siti_adminkb", "peran": "admin_kb"},
      "ip_address": "10.0.0.5",
      "timestamp": "2026-12-13T08:00:00Z"
    }
  ]
  ```
  `username` adalah username akun `user_id` saat ini, termasuk untuk akun nonaktif. Nilainya `null` untuk aksi sistem (`user_id` = `null`) atau bila akunnya tidak ditemukan.
- **Format Detail per Aksi (Standardisasi Langkah 34):**
  | Aksi | Isi `detail` |
  |---|---|
  | `UPLOAD_DOCUMENT` | `document_id`, `nama_berkas_asli`, `nama_berkas_baku`, `sha256`, `ukuran_byte`, `jumlah_halaman`, `sumber` (`jenis`, `source_id`, `job_id`), `tipe_dokumen`, `klasifikasi`, `kategori_manual`, `hasil: "baru"` |
  | `UPLOAD_DOCUMENT` (Duplikat) | `hasil: "duplikat"`, `duplikat_dari`, `alasan: "hash_dan_ukuran"`, `nama_berkas_asli`, `sha256`, `ukuran_byte`, `sumber`, `duplikat_peran`, `duplikat_aktif`, `diaktifkan_kembali` |
  | `ACTIVATE_DOCUMENT` (otomatis, unggah ulang draf) | `reason: "diaktifkan kembali otomatis karena berkas yang sama diunggah ulang sebagai draf"`, `before`, `after`, `otomatis: true`, `pemicu: "unggah_ulang_draf"`, `alasan_nonaktif_sebelumnya`, `nama_berkas_asli`, `job_id` |
  | `OPEN_PDF` / `DOWNLOAD_PDF` | `document_id`, `judul` (max 200 char), `nama_berkas`, `klasifikasi`, `halaman` (opsional) |
  | `DELETE_SOURCE` | `source_id`, `nama`, `jenis`, `url`, `klasifikasi`, `jumlah_dokumen_terkait`, `crawl_depth`, `crawler_adapter`, `naming_format`, `naming_separator`, `is_active` |
  | `UPDATE_DOCUMENT_STATUS` | `before: {status_keberlakuan, status_source}`, `after: {status_keberlakuan, status_source}`, `dokumen_pencabut: {id, label}`, `jenis_rujukan`, `alasan` |
  | `UPDATE_FAILURE` | `failure_id`, `before: {status, catatan}`, `after: {status, catatan}` |
  | `RETRY_FAILURE` | `failure_id`, `reason_code`, `source_id`, `percobaan_ke`, `hasil`, `outcome`, `document_id` |
  | `LOGIN` | `username`, `peran` |
  | `LOGIN_FAILED` | `username`, `alasan: "kredensial_salah" \| "akun_nonaktif" \| "terkunci"`, `jumlah_gagal` |
  | `LOGIN_LOCKED` | `username`, `kunci`, `durasi_menit` |
- **Catatan Historis:** Entri audit sebelum Langkah 34 (dan `PLACE_DOCUMENT` sebelum Langkah 27) memang tersimpan dengan `detail: null` karena dicatat sebelum standardisasi payload audit diperkenalkan.

---

### 16.6 Ringkasan Jejak Audit Aktivitas (`GET /api/v1/audit-logs/ringkasan`)

- **Method & Path:** `GET /api/v1/audit-logs/ringkasan`
- **Proteksi Akses:** Sama persis dengan `GET /api/v1/audit-logs/` (izin `AUDIT_BACA` saat auth aktif, atau `X-Internal-API-Key` saat auth nonaktif).
- **Respons (200 OK):**
  ```json
  [
    {
      "action": "LOGIN",
      "jumlah": 42,
      "jumlah_detail_kosong": 0,
      "terakhir": "2026-11-01T14:30:00Z"
    },
    {
      "action": "UPLOAD_DOCUMENT",
      "jumlah": 180,
      "jumlah_detail_kosong": 179,
      "terakhir": "2026-11-01T15:00:00Z"
    }
  ]
  ```

---

### 16.7 Proteksi Rate Limit & Lockout Login (`POST /api/v1/auth/login`)

- **Batas Kegagalan:**
  - Maksimal 5 kali kegagalan berturut-turut untuk satu akun (`u:<username>`).
  - Maksimal 30 kali kegagalan berturut-turut untuk satu alamat IP (`ip:<ip>`).
  - Jendela perhitungan kegagalan: 15 menit (`LOGIN_JENDELA_MENIT=15`).
  - Durasi lockout: 15 menit (`LOGIN_KUNCI_MENIT=15`).
- **Pengecekan Lockout:**
  - Status lockout diperiksa di database sebelum validasi kata sandi. Jika akun atau IP sedang terkunci, permintaan langsung ditolak `429 Too Many Requests` tanpa memverifikasi password atau mengekspos eksistensi akun.
- **Respons saat Terkunci (429 Too Many Requests):**
  - Header: `Retry-After: <detik>` (misal `900`)
  - Body:
    ```json
    {
      "detail": "Terlalu banyak percobaan login. Coba lagi dalam 15 menit."
    }
    ```
- **Reset Akun:** Login yang berhasil otomatis mereset hitungan kegagalan akun (`u:<username>`), sedangkan pelacak IP tetap berjalan.
- **Pembukaan Kunci Manual:** Admin dapat membuka status lockout manual di server via skrip `scripts/buka_kunci_login.py --username <username> --apply`.




