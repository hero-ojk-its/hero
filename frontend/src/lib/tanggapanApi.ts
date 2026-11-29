/**
 * Client API Draft Tanggapan Berbasis Point of View (PoV) HERO (Fase 4).
 *
 * Endpoint Terkait:
 * 1. GET  /api/v1/ml/tanggapan/profil          -> Mengambil daftar profil PoV (pilot: Unit Bisnis IT)
 * 2. POST /api/v1/ml/tanggapan/{document_id}   -> Menyusun draft tanggapan + per-pasal feedback
 * 3. POST /api/v1/ml/tanggapan/{document_id}/ekspor -> Ekspor Catatan Dinas tanggapan ke DOCX/PDF
 *
 * Mengikuti kontrak API Fase 1/Fase 4 (KONTRAK-API-FASE1.md 11.10 & 11.11, PR #234, #238, #239).
 */

import { apiJson, apiFetch, ApiError, buildQueryString, API_BASE_URL, parseContentDispositionFilename } from './api';
import { ANALISA_TIMEOUT_MS } from './analisaApi';
import type { components, operations } from './openapi';

// ============================================================================
// Tipe OpenAPI Operations & Schemas
// ============================================================================

export type ProfilOperation = operations['get_ml_tanggapan_profil_api_v1_ml_tanggapan_profil_get'];
export type TanggapanOperation = operations['post_ml_tanggapan_api_v1_ml_tanggapan__document_id__post'];
export type TanggapanEksporOperation = operations['post_ml_tanggapan_ekspor_api_v1_ml_tanggapan__document_id__ekspor_post'];
export type SimpanVersiOperation = operations['post_ml_tanggapan_versi_api_v1_ml_tanggapan__document_id__versi_post'];
export type RiwayatVersiOperation = operations['get_ml_tanggapan_versi_api_v1_ml_tanggapan__document_id__versi_get'];
export type DetailVersiOperation = operations['get_ml_tanggapan_versi_detail_api_v1_ml_tanggapan__document_id__versi__nomor_versi__get'];

export type TanggapanQuery = NonNullable<TanggapanOperation['parameters']['query']>;
export type TanggapanEksporQuery = NonNullable<TanggapanEksporOperation['parameters']['query']>;

/**
 * Payload isian ekspor Catatan Dinas draft tanggapan PoV (diambil langsung dari generated OpenAPI).
 */
export type TanggapanPovExportPayload = components['schemas']['TanggapanPovEksporIn'];

/**
 * Tipe data versioning tanggapan PoV (Issue #80, KONTRAK-API-FASE1.md 11.12).
 */
export type TanggapanVersiIn = components['schemas']['TanggapanVersiIn'];
export type TanggapanVersiSimpan = components['schemas']['TanggapanVersiSimpan'];
export type TanggapanVersiRingkas = components['schemas']['TanggapanVersiRingkas'];
export type TanggapanVersiDetail = components['schemas']['TanggapanVersiDetail'];
export type TanggapanVersiPembuat = components['schemas']['TanggapanVersiPembuat'];

// ============================================================================
// Tipe Data Kontrak Respons Tanggapan PoV
// ============================================================================

export interface ProfilPov {
  id: string;
  nama: string;
  unit: string;
  tugas: string;
  fungsi: string[];
  topik: string[];
  keilmuan?: string;
}

export interface ProfilPovResponse {
  profil: ProfilPov[];
}

export interface PasalTopikKena {
  id: string;
  nama: string;
  bobot: number;
  kata: string[];
  bukti: string;
}

export interface PasalHarmonisasiRef {
  jenis?: string | null;
  istilah?: string | null;
  alasan?: string | null;
  perbedaan?: string[] | null;
  pembanding?: {
    document_id?: number | null;
    doc_id?: string | null;
    key?: string | null;
    judul?: string | null;
    nomor?: string | null;
    status?: string | null;
    pasal?: string | null;
    halaman?: number | null;
    kutipan?: string | null;
    pdf?: string | null;
  } | null;
  keyakinan?: number | null;
}

export type TingkatDampak = 'tinggi' | 'sedang' | 'rendah' | 'tidak' | string;
export type StatusTanggapanPasal = 'sudah' | 'belum' | 'tidak_wajib' | string;

export interface PasalBerdampak {
  pasal: string;
  halaman?: number | null;
  kutipan: string;
  skor: number;
  tingkat: TingkatDampak;
  topik: PasalTopikKena[];
  alasan: string;
  norma: string[];
  batas_waktu?: string[];
  peralihan?: boolean;
  definisi?: boolean;
  harmonisasi?: PasalHarmonisasiRef | null;
  wajib: boolean;
  dasar_wajib: string[];
  status: StatusTanggapanPasal;
  narasi: string;
  usulan: string;
  dasar: string[];
}

export interface KelengkapanTanggapan {
  wajib: number;
  sudah: number;
  belum: number;
  lengkap: boolean;
  pasal_belum: string[];
  keterangan: string;
}

export interface RingkasanTanggapan {
  pasal_draft: number;
  pasal_berdampak: number;
  per_tingkat?: Record<string, number>;
  wajib_ditanggapi?: number;
  dengan_temuan_harmonisasi: number;
  topik_terbanyak?: Array<{ topik: string; pasal: number }>;
}

export interface ButirPokokPasal {
  pasal: string;
  halaman?: number | null;
  narasi: string;
  usulan: string;
  temuan?: string | null;
  dasar: string[];
}

export interface ButirSurat {
  nomor: number;
  judul: string;
  isi: string;
  pasal?: ButirPokokPasal[];
}

export interface SuratTanggapan {
  kepada: string;
  dari: string;
  hal: string;
  tanggal: string;
  pembuka: string;
  butir: ButirSurat[];
  penutup: string;
}

export interface DraftTanggapanResponse {
  versi: string;
  profil: ProfilPov;
  draft: {
    document_id?: number;
    judul: string;
    perihal?: string;
    pasal: number;
  };
  surat: SuratTanggapan;
  pasal_berdampak: PasalBerdampak[];
  kelengkapan: KelengkapanTanggapan;
  ringkasan: RingkasanTanggapan;
  catatan: string;
  /** Bernilai true bila dokumen pembanding harmonisasi memuat dokumen di luar hak akses pengguna */
  harmonisasi_disaring?: boolean;
  /** Keterangan catatan akses jika harmonisasi_disaring bernilai true */
  catatan_akses?: string | null;
  /** Jumlah dokumen pembanding yang disaring di backend */
  disaring_backend?: number;
}

export interface TanggapanPovExportResult {
  blob: Blob;
  filename: string;
  /** Bernilai true bila header X-Tanggapan-Harmonisasi-Disaring bernilai true */
  harmonisasiDisaring: boolean;
}

// ============================================================================
// Parameter Options
// ============================================================================

export interface FetchProfilPovOptions {
  signal?: AbortSignal;
  timeout?: number;
}

export interface GenerateDraftTanggapanOptions {
  /** ID profil PoV (default: 'unit_bisnis_it') */
  profil?: string;
  /** Sertakan temuan harmonisasi dalam analisis (default: true) */
  dengan_harmonisasi?: boolean;
  /**
   * Tanggapan yang sudah ditulis analis per pasal, misal {"Pasal 5": "Tanggapan..."}.
   * Maksimal 300 pasal, kunci maks 40 karakter, teks maks 4000 karakter.
   */
  sudah?: Record<string, string>;
  signal?: AbortSignal;
  timeout?: number;
}

export interface ExportDraftTanggapanOptions {
  /** ID profil PoV (default: 'unit_bisnis_it') */
  profil?: string;
  /** Sertakan temuan harmonisasi dalam dokumen ekspor (default: true) */
  dengan_harmonisasi?: boolean;
  /**
   * Nomor versi historis tersimpan (#80, integer >= 1) sebagai sumber tanggapan (Mode 2).
   * Bila disertakan, field `sudah` pada body otomatis di-set ke null agar tidak memicu 422 `versi_dan_sudah`.
   */
  versi?: number | null;
  signal?: AbortSignal;
  timeout?: number;
}

export interface SimpanVersiPayload {
  profil: string;
  sudah: Record<string, string>;
  catatan_versi?: string | null;
}

export interface SimpanVersiOptions {
  signal?: AbortSignal;
  timeout?: number;
}

export interface FetchRiwayatVersiOptions {
  signal?: AbortSignal;
  timeout?: number;
}

export interface FetchDetailVersiOptions {
  signal?: AbortSignal;
  timeout?: number;
}

// ============================================================================
// Helper Autentikasi Internal
// ============================================================================

function getAuthTokenFromStorage(): string | null {
  if (typeof window === 'undefined') return null;
  return (
    localStorage.getItem('hero_token') ||
    localStorage.getItem('token') ||
    localStorage.getItem('auth_token') ||
    sessionStorage.getItem('hero_token') ||
    sessionStorage.getItem('token')
  );
}

// ============================================================================
// Fungsi API Client
// ============================================================================

/**
 * Mengambil daftar profil PoV unit yang tersedia di backend.
 * Membutuhkan izin `ANALISA_JALANKAN`.
 */
export async function fetchProfilPov(
  options?: FetchProfilPovOptions
): Promise<ProfilPovResponse> {
  return apiFetch<ProfilPovResponse>('/api/v1/ml/tanggapan/profil', {
    signal: options?.signal,
    timeout: options?.timeout ?? 15000,
  });
}

/**
 * Menyusun draft tanggapan atas draf regulasi dari sudut pandang profil PoV unit.
 *
 * Mengirimkan query parameter `profil` dan `dengan_harmonisasi`, serta request body
 * berupa dictionary tanggapan per pasal `sudah` jika analis telah melakukan pengeditan.
 *
 * Membutuhkan izin `ANALISA_JALANKAN`.
 */
export async function generateDraftTanggapan(
  documentId: number,
  options?: GenerateDraftTanggapanOptions
): Promise<DraftTanggapanResponse> {
  const query = buildQueryString({
    profil: options?.profil ?? 'unit_bisnis_it',
    dengan_harmonisasi: options?.dengan_harmonisasi !== false ? 'true' : 'false',
  });
  const endpoint = `/api/v1/ml/tanggapan/${documentId}${query}`;

  return apiJson<DraftTanggapanResponse>(
    'POST',
    endpoint,
    options?.sudah,
    {
      signal: options?.signal,
      timeout: options?.timeout ?? ANALISA_TIMEOUT_MS,
    }
  );
}

/**
 * Mengekspor naskah resmi Catatan Dinas Draft Tanggapan PoV ke DOCX atau PDF.
 *
 * Mendukung dua mode ekspor (Issue #80, KONTRAK-API-FASE1.md 11.11 & 11.12):
 * - Mode 1 (Editor saat ini): Mengirim dictionary `sudah` pada payload, tanpa query `versi`.
 * - Mode 2 (Versi historis): Mengirim query `versi=n`, field `sudah` pada payload otomatis di-set ke null.
 *
 * Membaca header respons:
 * - `Content-Disposition`: untuk nama berkas unduhan
 * - `X-Tanggapan-Harmonisasi-Disaring`: penanda apakah temuan harmonisasi disaring karena batasan hak akses
 *
 * Membutuhkan izin `ANALISA_EKSPOR`.
 */
export async function exportDraftTanggapan(
  documentId: number,
  payload: Partial<TanggapanPovExportPayload> = {},
  options?: ExportDraftTanggapanOptions
): Promise<TanggapanPovExportResult> {
  const hasVersi = typeof options?.versi === 'number' && options.versi >= 1;
  const normalizedPayload: Record<string, unknown> = {
    format: payload.format ?? 'docx',
    ...payload,
  };

  if (hasVersi) {
    // PENTING: Backend mensyaratkan properti `sudah` benar-benar dihilangkan dari body
    // (bukan dikirim sebagai `sudah: null`) saat query parameter `versi` digunakan,
    // agar serialisasi JSON tidak menyertakan key "sudah" dan tidak memicu 422 `versi_dan_sudah`.
    delete normalizedPayload.sudah;
  } else if (!('sudah' in normalizedPayload)) {
    normalizedPayload.sudah = null;
  }
  const query = buildQueryString({
    profil: options?.profil ?? 'unit_bisnis_it',
    dengan_harmonisasi: options?.dengan_harmonisasi !== false ? 'true' : 'false',
    ...(hasVersi ? { versi: String(options!.versi) } : {}),
  });
  const endpoint = `/api/v1/ml/tanggapan/${documentId}/ekspor${query}`;
  const url = `${API_BASE_URL}${endpoint}`;
  const token = getAuthTokenFromStorage();

  const headers = new Headers({
    'Content-Type': 'application/json',
    Accept: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document, application/pdf, */*',
  });
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const timeout = options?.timeout ?? ANALISA_TIMEOUT_MS;
  const controller = new AbortController();
  const timeoutId = timeout > 0
    ? setTimeout(() => {
        controller.abort(new Error(`Permintaan ekspor ke ${url} melebihi batas waktu (${timeout} ms)`));
      }, timeout)
    : undefined;

  const onExternalAbort = () => {
    if (timeoutId) clearTimeout(timeoutId);
    controller.abort(options?.signal?.reason);
  };

  if (options?.signal) {
    if (options.signal.aborted) {
      if (timeoutId) clearTimeout(timeoutId);
      controller.abort(options.signal.reason);
    } else {
      options.signal.addEventListener('abort', onExternalAbort);
    }
  }

  let response: Response;
  try {
    response = await fetch(url, {
      method: 'POST',
      headers,
      body: JSON.stringify(normalizedPayload),
      signal: controller.signal,
    });
  } catch (err: unknown) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    if (err instanceof Error && err.name === 'AbortError') {
      throw err;
    }
    const message = err instanceof Error ? err.message : String(err);
    const friendlyMessage =
      message.toLowerCase().includes('failed to fetch') || message.toLowerCase().includes('fetch failed')
        ? 'Gagal terhubung ke peladen backend. Pastikan server backend sedang aktif di ' + (API_BASE_URL || 'http://localhost:8000') + '.'
        : message || 'Gagal terhubung ke peladen API backend.';
    throw new ApiError(0, friendlyMessage);
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
    if (options?.signal) {
      options.signal.removeEventListener('abort', onExternalAbort);
    }
  }

  if (!response.ok) {
    let errorDetail: unknown = null;
    const contentType = response.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      try {
        const bodyData = await response.json();
        errorDetail =
          bodyData && typeof bodyData === 'object' && 'detail' in (bodyData as Record<string, unknown>)
            ? (bodyData as Record<string, unknown>).detail
            : bodyData;
      } catch {
        errorDetail = null;
      }
    }
    if (!errorDetail) {
      errorDetail = response.statusText || `Galat HTTP ${response.status}`;
    }
    throw new ApiError(response.status, errorDetail, { headers: response.headers });
  }

  const contentDisp = response.headers.get('content-disposition');
  const fallbackExt = normalizedPayload.format === 'pdf' ? 'pdf' : 'docx';
  const profilName = options?.profil || 'unit_bisnis_it';
  const versiSuffix = hasVersi ? `_v${options!.versi}` : '';
  const filename = parseContentDispositionFilename(contentDisp) || `Draft_Tanggapan_${profilName}_dokumen_${documentId}${versiSuffix}.${fallbackExt}`;
  const harmonisasiDisaringHeader = response.headers.get('x-tanggapan-harmonisasi-disaring');
  const harmonisasiDisaring = harmonisasiDisaringHeader?.toLowerCase() === 'true';
  const blob = await response.blob();

  return { blob, filename, harmonisasiDisaring };
}

/**
 * Menyimpan tanggapan analis per pasal (`sudah`) sebagai versi baru draft tanggapan (riwayat tambah-saja).
 *
 * Nomor versi berurutan mulai 1 per (dokumen, profil).
 * - Menghasilkan HTTP 201 (`baru: true`) bila berbeda dari versi terakhir.
 * - Menghasilkan HTTP 200 (`baru: false`) bila identik dengan versi terakhir.
 *
 * Membutuhkan izin `ANALISA_JALANKAN`.
 */
export async function simpanVersiTanggapan(
  documentId: number,
  payload: SimpanVersiPayload,
  options?: SimpanVersiOptions
): Promise<TanggapanVersiSimpan> {
  const endpoint = `/api/v1/ml/tanggapan/${documentId}/versi`;
  return apiJson<TanggapanVersiSimpan>(
    'POST',
    endpoint,
    {
      profil: payload.profil.trim(),
      sudah: payload.sudah,
      catatan_versi: payload.catatan_versi?.trim() || null,
    },
    {
      signal: options?.signal,
      timeout: options?.timeout ?? 15000,
    }
  );
}

/**
 * Mengambil daftar riwayat versi draft tanggapan untuk satu profil PoV (terbaru di atas, tanpa isi `sudah`).
 *
 * Membutuhkan izin `ANALISA_JALANKAN`.
 */
export async function fetchRiwayatVersiTanggapan(
  documentId: number,
  profil: string,
  options?: FetchRiwayatVersiOptions
): Promise<TanggapanVersiRingkas[]> {
  const query = buildQueryString({ profil: profil.trim() });
  const endpoint = `/api/v1/ml/tanggapan/${documentId}/versi${query}`;
  return apiFetch<TanggapanVersiRingkas[]>(endpoint, {
    signal: options?.signal,
    timeout: options?.timeout ?? 15000,
  });
}

/**
 * Mengambil detail snapshot satu versi lengkap beserta dictionary `sudah`
 * untuk mengisi kembali editor tanggapan per pasal.
 *
 * Membutuhkan izin `ANALISA_JALANKAN`.
 */
export async function fetchDetailVersiTanggapan(
  documentId: number,
  nomorVersi: number,
  profil: string,
  options?: FetchDetailVersiOptions
): Promise<TanggapanVersiDetail> {
  const query = buildQueryString({ profil: profil.trim() });
  const endpoint = `/api/v1/ml/tanggapan/${documentId}/versi/${nomorVersi}${query}`;
  return apiFetch<TanggapanVersiDetail>(endpoint, {
    signal: options?.signal,
    timeout: options?.timeout ?? 15000,
  });
}

// ============================================================================
// Penanganan Error Ramah Pengguna
// ============================================================================

export interface PesanGalat {
  judul: string;
  pesan: string;
}

function kodeGalat(err: ApiError): string | null {
  const d = err.detail;
  if (d && typeof d === 'object' && !Array.isArray(d)) {
    const code = (d as Record<string, unknown>).code;
    return typeof code === 'string' ? code : null;
  }
  return null;
}

/**
 * Mengubah galat HTTP/ApiError menjadi pesan judul dan deskripsi yang ramah pengguna.
 */
export function pesanGalatTanggapan(err: unknown): PesanGalat {
  if (!(err instanceof ApiError)) {
    return {
      judul: 'Gagal memproses tanggapan',
      pesan: 'Terjadi kesalahan tak terduga. Silakan coba lagi.',
    };
  }

  const kode = kodeGalat(err);
  const detail = err.detail;
  const teks = typeof detail === 'string'
    ? detail
    : (detail && typeof detail === 'object' ? JSON.stringify(detail) : '');

  switch (err.status) {
    case 401:
      return {
        judul: 'Sesi berakhir',
        pesan: 'Sesi berakhir atau Anda belum masuk. Silakan masuk kembali.',
      };
    case 403:
      if (kode === 'akses_ditolak') {
        return {
          judul: 'Akses ditolak',
          pesan: 'Peran Anda tidak memiliki izin untuk menyusun atau mengekspor draft tanggapan.',
        };
      }
      return {
        judul: 'Akses ditolak',
        pesan: 'Anda tidak memiliki hak akses yang memadai untuk dokumen ini.',
      };
    case 404:
      if (kode === 'versi_tidak_ditemukan' || teks.includes('versi_tidak_ditemukan')) {
        return {
          judul: 'Versi tidak ditemukan',
          pesan: 'Versi tanggapan yang diminta tidak ditemukan untuk profil ini.',
        };
      }
      if (kode === 'profil_tidak_dikenal' || teks.includes('profil')) {
        return {
          judul: 'Profil PoV tidak dikenal',
          pesan: 'Profil sudut pandang (PoV) yang dipilih tidak terdaftar di sistem.',
        };
      }
      if (kode === 'dokumen_nonaktif' || teks.includes('nonaktif')) {
        return {
          judul: 'Dokumen nonaktif',
          pesan: 'Dokumen ini sudah dinonaktifkan sehingga tidak dapat ditelaah.',
        };
      }
      if (teks.includes('tidak ditemukan')) {
        return {
          judul: 'Dokumen tidak ditemukan',
          pesan: 'Dokumen tidak ditemukan di peladen.',
        };
      }
      return {
        judul: 'Dokumen belum siap',
        pesan: 'Naskah draft belum tersedia di layanan analisa. Silakan coba beberapa saat lagi.',
      };
    case 422:
      if (kode === 'bukan_draft' || teks.includes('bukan_draft')) {
        return {
          judul: 'Bukan dokumen draft',
          pesan: 'Penyusunan draft tanggapan hanya dapat dilakukan untuk dokumen draft kajian.',
        };
      }
      if (kode === 'versi_dan_sudah' || teks.includes('versi_dan_sudah')) {
        return {
          judul: 'Konflik sumber tanggapan',
          pesan: 'Pilih salah satu: ekspor versi tersimpan atau tanggapan editor saat ini.',
        };
      }
      if (kode === 'profil_wajib' || teks.includes('profil_wajib')) {
        return {
          judul: 'Profil PoV wajib',
          pesan: 'Profil sudut pandang (PoV) wajib ditentukan untuk mengelola versi tanggapan.',
        };
      }
      if (
        kode === 'catatan_versi_tidak_valid' ||
        kode === 'catatan_versi' ||
        teks.includes('catatan_versi')
      ) {
        return {
          judul: 'Catatan versi terlalu panjang',
          pesan: 'Catatan versi melebihi batas maksimum 500 karakter.',
        };
      }
      if (kode === 'sudah_tidak_valid' || teks.includes('sudah_tidak_valid')) {
        return {
          judul: 'Isian tanggapan tidak valid',
          pesan: 'Format atau panjang teks tanggapan per pasal melebihi batas yang diizinkan (maksimal 4.000 karakter per pasal).',
        };
      }
      return {
        judul: 'Data tidak valid',
        pesan: err.message || 'Parameter atau isian formulir tidak valid. Periksa kembali masukan Anda.',
      };
    case 502:
      if (kode === 'surat_tidak_tersedia' || teks.includes('surat_tidak_tersedia')) {
        return {
          judul: 'Format surat tidak tersedia',
          pesan: 'Layanan analisa tidak memuat susunan naskah dinas resmi untuk tanggapan ini.',
        };
      }
      return {
        judul: 'Jawaban layanan analisa tidak terbaca',
        pesan: 'Layanan analisa mengirimkan respons yang tidak dapat dibaca. Silakan coba lagi.',
      };
    case 503:
      return {
        judul: 'Layanan analisa tidak tersedia',
        pesan: 'Layanan analisa tanggapan sedang tidak aktif atau belum siap. Silakan coba beberapa saat lagi.',
      };
    case 504:
      return {
        judul: 'Waktu proses habis',
        pesan: 'Penyusunan draft tanggapan membutuhkan waktu terlalu lama. Silakan coba lagi.',
      };
    case 0:
      if (/batas waktu/i.test(err.message)) {
        return {
          judul: 'Waktu proses habis',
          pesan: 'Permintaan ke peladen melebihi batas waktu. Silakan periksa koneksi Anda.',
        };
      }
      return {
        judul: 'Tidak dapat terhubung',
        pesan: 'Tidak dapat terhubung ke peladen backend. Pastikan server backend sedang aktif.',
      };
    default:
      return {
        judul: 'Gagal memproses tanggapan',
        pesan: `Permintaan gagal diproses (HTTP ${err.status}). Silakan coba lagi.`,
      };
  }
}

// ============================================================================
// Helper Utilitas Tampilan
// ============================================================================

/**
 * Menentukan apakah seluruh pasal wajib telah ditanggapi.
 */
export function isTanggapanLengkap(kelengkapan?: KelengkapanTanggapan | null): boolean {
  if (!kelengkapan) return false;
  return kelengkapan.lengkap === true || kelengkapan.belum === 0;
}

/**
 * Pemetaan warna tone badge tingkat dampak pasal.
 */
export function warnaTingkatDampak(tingkat?: string | null): 'merah' | 'amber' | 'biru' | 'netral' {
  switch (tingkat?.toLowerCase()) {
    case 'tinggi':
      return 'merah';
    case 'sedang':
      return 'amber';
    case 'rendah':
      return 'biru';
    default:
      return 'netral';
  }
}
