/**
 * Client API Analisa Regulasi HERO
 * 
 * Modul ini menyediakan fungsi pemanggilan dan kontrak tipe TypeScript aktual untuk:
 * 1. Layanan ML Lapisan Data (prefix /api/v1/ml/* atau VITE_ML_API_BASE_URL):
 *    - GET /health: Kesiapan korpus, vektor, dan mesin analisa
 *    - GET /analisa/{document_id}: Hasil intisari, norma, sanksi, dan struktur pasal
 *    - GET /dokumen: Daftar dokumen draf atau korpus yang siap dianalisis
 * 2. Backend FastAPI Ingest & Dokumen:
 *    - POST /api/v1/ingest/upload-pdf (via uploadManualPdf): Unggah draf regulasi non-publik
 *    - GET /api/v1/documents/{document_id}: Pengecekan status ekstraksi dan ketersediaan pasal
 */

import { apiFetch, apiJson, apiFetchBlob, apiUpload, ApiError, API_BASE_URL, buildQueryString } from './api';
import type { DocumentsResponse, DocumentItem, DocumentBlob } from './api';
import { uploadManualPdf, type IngestUploadResponse, type UploadProgressEvent } from './ingestApi';
import { formatUploadLimitErrorMessage, DEFAULT_MAX_UPLOAD_MB } from './configApi';
import { labelAlasanGagal } from './labelStatus';
export type { UploadProgressEvent };

// ============================================================================
// 1. Konfigurasi URL Layanan ML
// ============================================================================

/**
 * Base URL layanan ML Lapisan Data.
 * - Bila VITE_ML_API_BASE_URL ditentukan (mis. http://localhost:8100 saat pengujian mandiri tanpa proxy),
 *   URL tersebut yang diprioritaskan.
 * - Bila tidak ditentukan, fallback ke `${API_BASE_URL}/api/v1/ml` (mode standar reverse proxy Caddy/Nginx).
 */
const rawMlUrl = (typeof import.meta !== 'undefined' && import.meta.env?.VITE_ML_API_BASE_URL) || '';
export const ML_API_BASE_URL: string = rawMlUrl
  ? rawMlUrl.replace(/\/+$/, '')
  : `${API_BASE_URL}/api/v1/ml`;

/**
 * Batas waktu request analisa & ekspor (ms). `0` = tanpa batas.
 * Backend (ML_TIMEOUT_SECONDS=0) juga menunggu layanan ML sampai menjawab, jadi analisis
 * dokumen tebal tidak terpotong. Pengguna tetap dapat membatalkan lewat AbortSignal.
 */
export const ANALISA_TIMEOUT_MS = 0;

// ============================================================================
// 2. Tipe Data Kontrak ML Health (GET /api/v1/ml/health)
// ============================================================================

export interface MlHealthCorpus {
  dokumen: number;
  pasal: number;
  pasal_berhalaman: number;
  dokumen_terpeta_ke_backend: number;
}

export interface MlHealthVector {
  lexical: boolean;
  lsa: boolean;
  semantic: boolean;
  hybrid: boolean;
}

export interface MlHealthResponse {
  status: 'siap' | 'belum-siap';
  korpus: MlHealthCorpus;
  vektor: MlHealthVector;
  mode_ai: boolean;
  langkah_berikutnya: string[];
  catatan: string;
}

// ============================================================================
// 3. Tipe Data Kontrak Analisa Regulasi (GET /api/v1/ml/analisa/{document_id})
// ============================================================================

export interface MlAnalisaPoint {
  id: string | number;
  kategori: string;
  topik?: string;
  pasal?: string;
  ref?: string;
  halaman: number | null;
  teks: string;
  poin?: string;
  prioritas?: number;
  urgensi?: string;
  subjek?: string | null;
  terpotong?: boolean;
  /** Hanya ada bila mode AI berhasil; null untuk poin yang tidak diparafrase AI */
  parafrase?: string | null;
}

export interface MlAnalisaSummarySentence {
  kalimat: string;
  rujukan: string[];
  fakta: string[];
}

export interface MlAnalisaFrameworkChapter {
  bab: string;
  judul: string;
  /** Daftar pasal ternormalisasi oleh normalisasiKerangka, mis. ["Pasal 1", "Pasal 2"] */
  pasal: string[];
  /** Nilai `pasal` asli dari layanan ML bila berupa string (mis. rentang "Pasal 1–5") */
  pasal_sumber?: string;
}

export interface MlAnalisaIdentity {
  doc_type?: string;
  number?: string;
  year?: number;
  date?: string;
  issuer?: string;
  title?: string;
  nomor?: string;
  tahun?: number;
  jenis?: string;
  tanggal?: string;
  tanggal_terbit?: string;
  tentang?: string;
  status?: string;
  penerbit?: string;
  jumlah_pasal?: number;
  jumlah_diktum?: number;
  tanggal_berlaku?: string | null;
}

/** Satu kalimat narasi AI (pipeline AiResult.ringkasan): menunjuk id fakta dan pasal asalnya */
export interface MlAnalisaAiSentence {
  kalimat: string;
  fakta?: string[];
  rujukan?: string[];
}

/** Bentuk AiResult.to_dict() di pipeline/hero/analysis/ai.py */
export interface MlAnalisaAiDetails {
  /** 'ai' bila narasi AI terverifikasi dipakai; 'deterministik' bila AI tidak dipakai (lihat alasan) */
  status?: 'ai' | 'deterministik' | string;
  alasan?: string | null;
  /** Pipeline mengirim list kalimat; string diterima untuk data lama */
  ringkasan?: string | MlAnalisaAiSentence[];
  /** id fakta (mis. "F1") -> parafrase */
  poin_kunci?: Record<string, string>;
  model?: string | null;
  pelanggaran?: string[];
  usage?: Record<string, unknown>;
  dari_cache?: boolean;
}

export interface MlAnalisaMetrics {
  waktu_ms?: number;
  jumlah_poin?: number;
  kata_ringkasan?: number;
  jumlah_pasal?: number;
  jumlah_ayat?: number;
  jumlah_bab?: number;
  jumlah_kewajiban?: number;
  jumlah_larangan?: number;
  [key: string]: unknown;
}

export interface MlAnalisaCache {
  hit?: boolean;
  dibuat?: string | null;
  basi?: boolean;
  mode_tersimpan?: string;
  run_id?: number | null;
}

export interface MlAnalisaResponse {
  document_id: number;
  pdf?: string | null;
  identitas?: MlAnalisaIdentity;
  kerangka?: MlAnalisaFrameworkChapter[];
  subjek_diatur?: Array<{ subjek: string; jumlah: number }> | string[];
  poin_utama?: MlAnalisaPoint[];
  jumlah_poin?: number;
  sanksi?: string[];
  dasar_hukum?: string[];
  lampiran?: {
    profil?: string;
    tabel?: number;
  } | string[];
  ringkasan?: MlAnalisaSummarySentence[];
  ringkasan_teks?: string;
  metrik?: MlAnalisaMetrics;
  mode_diminta?: 'deterministik' | 'ai';
  mode_dipakai?: 'deterministik' | 'ai';
  ai?: MlAnalisaAiDetails | null;
  /** Ada bila mode_dipakai = 'ai'. Pipeline mengirim list kalimat; string diterima untuk data lama */
  ringkasan_ai?: string | MlAnalisaAiSentence[];
  catatan?: string;
  cache?: MlAnalisaCache;
  /** Jumlah item yang disaring gateway karena hak akses */
  disaring_backend?: number;
}

// ============================================================================
// 4. Tipe Data Kontrak Dokumen ML (GET /api/v1/ml/dokumen)
// ============================================================================

export interface MlDokumenItem {
  document_id: number;
  judul: string;
  jenis?: string;
  nomor?: string;
  tahun?: number;
  status?: string;
  peran?: 'corpus_eksisting' | 'draft_kajian';
}

export interface MlDokumenListResponse {
  total: number;
  items: MlDokumenItem[];
}

// ============================================================================
// 5. Tipe Data Status Dokumen Backend (GET /api/v1/documents/{document_id})
// ============================================================================

export type ProcessingStatus =
  | 'diterima'
  | 'diproses'
  | 'perlu_koreksi'
  | 'terindeks'
  | 'gagal'
  | 'ditolak';

export interface DocumentArticleSummary {
  id: number;
  level: string;
  chapter_title: string;
  article_number: string;
  content_text: string;
  order_index: number;
  page: number | null;
}

export interface DocumentStatusResponse {
  id: number;
  title: string;
  regulation_number: string | null;
  regulation_type?: string | null;
  release_date?: string | null;
  regulation_year?: number | null;
  bidang?: string | null;
  access_classification: 'publik' | 'non_publik';
  document_role: 'corpus_eksisting' | 'draft_kajian';
  status_keberlakuan: 'berlaku' | 'belum_berlaku' | 'diubah' | 'dicabut' | 'tidak_diketahui';
  processing_status: ProcessingStatus;
  pdf_url: string;
  text_url: string;
  full_text_length: number;
  articles: DocumentArticleSummary[];
  is_active?: boolean;
  legal_references?: Array<{
    id: number;
    cited_text: string;
    reference_type: string;
    referenced_document_id?: number | null;
    referenced_document_status?: string | null;
    created_at?: string;
  }>;
  job_id?: number | null;
  created_at?: string;
  updated_at?: string;
}

// ============================================================================
// 6. Tipe Data Hasil Unggah Draf Regulasi
// ============================================================================

export interface DraftUploadMetadata {
  title?: string;
  regulation_number?: string;
  regulation_type?: string;
  bidang?: string;
  release_date?: string;
  access_classification?: 'publik' | 'non_publik';
  persetujuan_publik_oleh?: string;
  persetujuan_publik_alasan?: string;
}

export interface ExtractedMetadata {
  title?: string | null;
  regulation_number?: string | null;
  regulation_type?: string | null;
  regulation_year?: number | null;
  bidang?: string | null;
  release_date?: string | null;
  page_count?: number;
  raw_preview?: string | null;
  /**
   * Peringatan isi berkas (KONTRAK §6.1): `bukan_dokumen_regulasi` | `teks_tidak_terbaca` | null.
   * Pratinjau tidak menolak berkas; `bukan_dokumen_regulasi` berarti unggahan akan ditolak backend.
   */
  peringatan_isi?: string | null;
}

export interface RegulationTypeOption {
  value: string;
  label: string;
}

/**
 * Daftar baku jenis regulasi sesuai pola deteksi backend (`REGULATION_TYPE_PATTERNS`).
 */
export const REGULATION_TYPE_OPTIONS: readonly RegulationTypeOption[] = [
  { value: 'POJK', label: 'POJK (Peraturan Otoritas Jasa Keuangan)' },
  { value: 'SEOJK', label: 'SEOJK (Surat Edaran OJK)' },
  { value: 'PDK', label: 'PDK (Peraturan Dewan Komisioner)' },
  { value: 'SEDK', label: 'SEDK (Surat Edaran Dewan Komisioner)' },
  { value: 'PADK', label: 'PADK (Peraturan Anggota Dewan Komisioner)' },
  { value: 'KEPDK', label: 'KEPDK (Keputusan Dewan Komisioner)' },
  { value: 'PBI', label: 'PBI (Peraturan Bank Indonesia)' },
  { value: 'SEBI', label: 'SEBI (Surat Edaran Bank Indonesia)' },
  { value: 'UU', label: 'UU (Undang-Undang)' },
  { value: 'PP', label: 'PP (Peraturan Pemerintah)' },
  { value: 'PERPRES', label: 'Perpres (Peraturan Presiden)' },
  { value: 'PERMEN', label: 'Permen (Peraturan Menteri)' },
  { value: 'PMK', label: 'PMK (Peraturan Menteri Keuangan)' },
  { value: 'PERPPU', label: 'Perppu (Peraturan Pemerintah Pengganti UU)' },
  { value: 'PERDA', label: 'Perda (Peraturan Daerah)' },
];

export type MetadataAutoFieldKey =
  | 'title'
  | 'regulation_number'
  | 'regulation_type'
  | 'regulation_year'
  | 'bidang'
  | 'release_date';

export type MetadataExtractionStatus = 'success' | 'partial' | 'empty' | 'error';

export interface NormalizedExtractedMetadata {
  title: string | null;
  regulationNumber: string | null;
  regulationType: string | null;
  regulationYear: number | null;
  bidang: string | null;
  releaseDate: string | null;
  detectedFields: MetadataAutoFieldKey[];
  status: Exclude<MetadataExtractionStatus, 'error'>;
}

/**
 * Menormalkan kode jenis regulasi dari backend agar cocok dengan opsi dropdown (case-insensitive)
 * tanpa menghilangkan nilai valid baru dari backend.
 */
export function normalizeRegulationType(
  rawType: string | null | undefined,
  extraValues: readonly string[] = []
): string | null {
  if (!rawType || !rawType.trim()) return null;
  const trimmed = rawType.trim();
  const upper = trimmed.toUpperCase();

  const knownMatch = REGULATION_TYPE_OPTIONS.find((opt) => opt.value.toUpperCase() === upper);
  if (knownMatch) return knownMatch.value;

  const extraMatch = extraValues.find((val) => val.toUpperCase() === upper);
  if (extraMatch) return extraMatch;

  return upper;
}

/**
 * Mengevaluasi respons `/extract-metadata` dan memetakan field yang benar-benar teridentifikasi
 * (membedakan hasil lengkap, sebagian, dan kosong).
 */
export function normalizeExtractedMetadata(
  extracted: ExtractedMetadata | null | undefined,
  fallbackFilenameBase?: string
): NormalizedExtractedMetadata {
  const cleanTitle =
    typeof extracted?.title === 'string' && extracted.title.trim() !== ''
      ? extracted.title.trim()
      : null;
  const cleanRegNumber =
    typeof extracted?.regulation_number === 'string' && extracted.regulation_number.trim() !== ''
      ? extracted.regulation_number.trim()
      : null;
  const cleanRegType = normalizeRegulationType(extracted?.regulation_type, ['Lainnya', 'Internal']);
  const cleanYear =
    typeof extracted?.regulation_year === 'number' && Number.isInteger(extracted.regulation_year)
      ? extracted.regulation_year
      : null;
  const cleanBidang =
    typeof extracted?.bidang === 'string' && extracted.bidang.trim() !== ''
      ? extracted.bidang.trim()
      : null;
  const cleanReleaseDate =
    typeof extracted?.release_date === 'string' &&
    /^\d{4}-\d{2}-\d{2}$/.test(extracted.release_date.trim())
      ? extracted.release_date.trim()
      : null;

  const detectedFields: MetadataAutoFieldKey[] = [];
  if (cleanTitle) detectedFields.push('title');
  if (cleanRegNumber) detectedFields.push('regulation_number');
  if (cleanRegType) detectedFields.push('regulation_type');
  if (cleanYear !== null) detectedFields.push('regulation_year');
  if (cleanBidang) detectedFields.push('bidang');
  if (cleanReleaseDate) detectedFields.push('release_date');

  const isSubstantialTitle = Boolean(
    cleanTitle && (!fallbackFilenameBase || cleanTitle.toLowerCase() !== fallbackFilenameBase.toLowerCase())
  );

  let status: Exclude<MetadataExtractionStatus, 'error'> = 'empty';
  if (detectedFields.length > 0) {
    const hasCoreIdentity = Boolean(isSubstantialTitle && cleanRegNumber);
    const hasClassificationOrDate = Boolean(
      cleanRegType || cleanReleaseDate || cleanYear !== null || cleanBidang
    );

    status = hasCoreIdentity && hasClassificationOrDate ? 'success' : 'partial';
  }

  return {
    title: cleanTitle,
    regulationNumber: cleanRegNumber,
    regulationType: cleanRegType,
    regulationYear: cleanYear,
    bidang: cleanBidang,
    releaseDate: cleanReleaseDate,
    detectedFields,
    status,
  };
}

export interface MetadataFieldBadgeInfo {
  label: string;
  className: string;
}

/**
 * Mengembalikan label dan kelas badge konsisten untuk membedakan field hasil ekstraksi
 * otomatis, koreksi manual pengguna, dan yang belum teridentifikasi.
 */
export function getMetadataFieldBadgeInfo(
  field: MetadataAutoFieldKey,
  autoFields: ReadonlySet<MetadataAutoFieldKey>,
  editedFields: ReadonlySet<MetadataAutoFieldKey>,
  hasSelectedSingleFile: boolean
): MetadataFieldBadgeInfo | null {
  if (!hasSelectedSingleFile) return null;
  if (editedFields.has(field)) {
    return {
      label: 'Diedit manual',
      className: 'bg-gray-100 text-gray-700 border-gray-200',
    };
  }
  if (autoFields.has(field)) {
    return {
      label: 'Otomatis',
      className: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    };
  }
  return {
    label: 'Belum teridentifikasi',
    className: 'bg-amber-50/80 text-amber-700 border-amber-200',
  };
}

export interface PesanErrorUnggah {
  judul: string;
  deskripsi: string;
  solusi: string;
}

/**
 * Error khusus ketika item unggah PDF ditolak pada detail respons `/api/v1/ingest/upload-pdf`
 * dengan `status: 'failed'`, agar `reason_code` asli backend tetap terbawa ke UI.
 */
export class UploadDraftError extends Error {
  reasonCode: string | null;
  backendMessage: string | null;

  constructor(message: string, reasonCode?: string | null, backendMessage?: string | null) {
    super(message);
    this.name = 'UploadDraftError';
    this.reasonCode = reasonCode ?? null;
    this.backendMessage = backendMessage ?? null;
  }
}

export interface UploadDraftResult {
  documentId: number;
  status: 'success' | 'duplicate';
  filename: string;
  isDuplicate: boolean;
  duplicateOfDocumentId?: number | null;
  /** Judul dokumen lama bila hasil unggah adalah duplikat byte-identik (bisa null) */
  duplicateTitle?: string | null;
  /** Nomor regulasi dokumen lama bila tersedia dari backend */
  duplicateRegulationNumber?: string | null;
  /** Ukuran berkas dalam byte bila tersedia dari backend */
  fileSizeBytes?: number | null;
  /** Pesan backend untuk hasil duplikat (menjelaskan tindakan yang diambil) */
  duplicateMessage?: string | null;
  /** Peran dokumen yang sudah ada: 'draft_kajian' | 'corpus_eksisting'; null = backend lama */
  duplicatePeran?: string | null;
  /** Status aktif dokumen yang sudah ada sesudah unggahan ini; null = backend lama */
  duplicateAktif?: boolean | null;
  /** true bila unggahan ini mengaktifkan kembali draf yang sebelumnya nonaktif */
  diaktifkanKembali?: boolean | null;
  failureId?: number | null;
  /** Peringatan isi untuk berkas yang tetap diterima (mis. teks_tidak_terbaca); null = tidak ada */
  peringatan?: { kode: string; pesan: string } | null;
  jobId: number;
  originalResponse: IngestUploadResponse;
}

// ============================================================================
// 7. Fungsi-Fungsi API Client
// ============================================================================

/**
 * Ekstraksi metadata otomatis dari file PDF regulasi sebelum proses simpan / unggah.
 * Memanggil backend /api/v1/documents/extract-metadata (fallback: /api/v1/ingest/extract-metadata).
 */
export async function extractMetadataFromPdf(
  file: File,
  signal?: AbortSignal
): Promise<ExtractedMetadata> {
  const formData = new FormData();
  formData.append('file', file);
  try {
    return await apiUpload<ExtractedMetadata>('/api/v1/documents/extract-metadata', formData, {
      signal,
      timeout: 30000,
    });
  } catch (err) {
    if (signal?.aborted) {
      throw err;
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    if (err instanceof Error && err.name === 'AbortError') {
      throw err;
    }
    if (
      err instanceof ApiError &&
      (err.status === 400 ||
        err.status === 401 ||
        err.status === 403 ||
        err.status === 413 ||
        err.status === 422)
    ) {
      throw err;
    }
    try {
      return await apiUpload<ExtractedMetadata>('/api/v1/ingest/extract-metadata', formData, {
        signal,
        timeout: 30000,
      });
    } catch {
      throw err;
    }
  }
}

/**
 * Pengecekan status kesiapan layanan ML Lapisan Data.
 * Endpoint: GET /health
 */
export async function checkMlHealth(signal?: AbortSignal): Promise<MlHealthResponse> {
  return apiFetch<MlHealthResponse>(`${ML_API_BASE_URL}/health`, { signal });
}

/**
 * Mengunggah berkas PDF draf regulasi baru untuk ditelaah.
 * 
 * Ketentuan Kepatuhan & Arsitektur:
 * - Menggunakan kembali uploadManualPdf (/api/v1/ingest/upload-pdf) dari ingestApi.ts.
 * - Menggunakan access_classification='publik' secara bawaan agar Summary dan Workspace dapat dibuka bebas.
 * - WAJIB menyematkan document_role='draft_kajian' agar tidak disimpan sebagai regulasi eksisting KBS.
 * - Memvalidasi details[0] dan mengekstrak document_id / duplicate_of_document_id secara ketat.
 * - TIDAK PERNAH menggunakan job_id sebagai document_id.
 */
export async function uploadDraftPdf(
  file: File,
  metadata?: DraftUploadMetadata,
  signal?: AbortSignal,
  onProgress?: (progress: UploadProgressEvent) => void
): Promise<UploadDraftResult> {
  const formData = new FormData();
  formData.append('files', file);
  formData.append('access_classification', metadata?.access_classification || 'publik');
  formData.append('document_role', 'draft_kajian');

  // Persetujuan opsional jika dikirimkan
  if (metadata?.persetujuan_publik_oleh?.trim()) {
    formData.append('persetujuan_publik_oleh', metadata.persetujuan_publik_oleh.trim());
  }
  if (metadata?.persetujuan_publik_alasan?.trim()) {
    formData.append('persetujuan_publik_alasan', metadata.persetujuan_publik_alasan.trim());
  }

  if (metadata?.title && metadata.title.trim() !== '') {
    formData.append('title', metadata.title.trim());
  }
  if (metadata?.regulation_number && metadata.regulation_number.trim() !== '') {
    formData.append('regulation_number', metadata.regulation_number.trim());
  }
  if (metadata?.regulation_type && metadata.regulation_type.trim() !== '') {
    formData.append('regulation_type', metadata.regulation_type.trim());
  }
  if (metadata?.bidang && metadata.bidang.trim() !== '') {
    formData.append('bidang', metadata.bidang.trim());
  }
  if (metadata?.release_date && metadata.release_date.trim() !== '') {
    formData.append('release_date', metadata.release_date.trim());
  }

  const uploadRes = await uploadManualPdf(formData, signal, onProgress);

  if (!uploadRes.details || uploadRes.details.length === 0) {
    throw new Error('Respons backend tidak memuat rincian item unggahan (details kosong).');
  }

  const detail = uploadRes.details[0];

  if (detail.status === 'failed') {
    const errorMsg =
      detail.error ||
      detail.message ||
      (detail.reason_code ? labelAlasanGagal(detail.reason_code) : null) ||
      'Gagal memproses berkas draf regulasi.';
    throw new UploadDraftError(
      `Unggah draf gagal: ${errorMsg}`,
      detail.reason_code ?? null,
      errorMsg
    );
  }

  const documentId = detail.document_id ?? detail.duplicate_of_document_id ?? null;

  if (typeof documentId !== 'number' || documentId <= 0) {
    throw new Error(
      'Backend tidak mengembalikan ID dokumen yang valid pada rincian hasil unggahan. ' +
      'ID pekerjaan ingest (job_id) tidak dapat digunakan sebagai ID dokumen.'
    );
  }

  return {
    documentId,
    status: detail.status === 'duplicate' ? 'duplicate' : 'success',
    filename: detail.filename,
    isDuplicate: detail.status === 'duplicate',
    duplicateOfDocumentId: detail.duplicate_of_document_id ?? null,
    duplicateTitle: detail.status === 'duplicate' && typeof detail.title === 'string' && detail.title.trim() !== ''
      ? detail.title.trim()
      : null,
    duplicateRegulationNumber: detail.status === 'duplicate' && typeof detail.regulation_number === 'string' && detail.regulation_number.trim() !== ''
      ? detail.regulation_number.trim()
      : null,
    fileSizeBytes: typeof detail.file_size_bytes === 'number' ? detail.file_size_bytes : null,
    duplicateMessage: detail.status === 'duplicate' && typeof detail.message === 'string' && detail.message.trim() !== ''
      ? detail.message.trim()
      : null,
    duplicatePeran: detail.duplikat_peran ?? null,
    duplicateAktif: typeof detail.duplikat_aktif === 'boolean' ? detail.duplikat_aktif : null,
    diaktifkanKembali: detail.diaktifkan_kembali === true,
    failureId: detail.failure_id ?? null,
    peringatan: detail.peringatan ?? null,
    jobId: uploadRes.job_id,
    originalResponse: uploadRes,
  };
}

/**
 * Mengambil status detail dokumen dari Backend FastAPI untuk memantau kemajuan ekstraksi teks dan pasal.
 * Endpoint: GET /api/v1/documents/{document_id}
 */
export async function getDocumentStatus(
  documentId: number,
  signal?: AbortSignal
): Promise<DocumentStatusResponse> {
  return apiFetch<DocumentStatusResponse>(`/api/v1/documents/${documentId}`, { signal });
}

/**
 * Mengambil ringkasan terstruktur dan poin kunci berbasis pasal dari layanan ML.
 * Endpoint: GET /analisa/{document_id}?mode={mode}&segar={segar}
 * 
 * Dukungan parameter:
 * - mode: 'deterministik' | 'ai'
 * - segar: boolean (Query param 'segar=true' didukung backend ml_gateway untuk memaksa kalkulasi ulang tanpa cache)
 */
export async function getMlAnalisa(
  documentId: number,
  mode: 'deterministik' | 'ai' = 'deterministik',
  segar: boolean = false,
  signal?: AbortSignal
): Promise<MlAnalisaResponse> {
  const query = new URLSearchParams();
  query.append('mode', mode);
  if (segar) {
    query.append('segar', 'true');
  }

  const headers: Record<string, string> = {};
  if (segar) {
    headers['Cache-Control'] = 'no-cache, no-store';
    headers['Pragma'] = 'no-cache';
  }

  const res = await apiFetch<MlAnalisaResponse>(
    `${ML_API_BASE_URL}/analisa/${documentId}?${query.toString()}`,
    {
      headers: Object.keys(headers).length > 0 ? headers : undefined,
      signal,
      timeout: ANALISA_TIMEOUT_MS,
    }
  );

  if (res && typeof res === 'object' && res.kerangka !== undefined && res.kerangka !== null) {
    return { ...res, kerangka: normalisasiKerangka(res.kerangka) };
  }
  return res;
}

// ============================================================================
// 7b. Analisa via Job Latar Belakang (POST .../mulai + GET .../analisa-job/{id})
// ============================================================================
//
// Mode AI bisa butuh waktu lebih lama dari batas proxy Cloudflare (~100 d) di
// depan domain publik, yang akan memutus permintaan sinkron sebelum model
// selesai menjawab. Jalur ini memulai analisa sebagai job dan memoll
// statusnya lewat permintaan pendek berulang — tidak pernah kena limit itu,
// dan tidak pernah menyerah/timeout menunggu job selesai.

export interface MlAnalisaJobStart {
  job_id: string;
  status: 'berjalan';
}

export interface MlAnalisaJobStatus {
  job_id: string;
  status: 'berjalan' | 'selesai' | 'gagal';
  berjalan_detik: number;
  hasil?: MlAnalisaResponse;
  error?: { status_code: number; detail: unknown };
}

/** Ambang tampilan info "masih berjalan" di UI — bukan batas tunggu, pemollan tetap berlanjut setelahnya. */
export const ANALISA_AI_INFO_LAMA_MS = 5 * 60 * 1000;

const ANALISA_JOB_POLL_MS = 3000;

function tunda(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal?.addEventListener('abort', () => {
      clearTimeout(timer);
      reject(new DOMException('Dibatalkan', 'AbortError'));
    }, { once: true });
  });
}

/**
 * Menjalankan analisa sebagai job latar belakang dan memoll sampai selesai.
 *
 * `onProgress` dipanggil setiap kali status dipoll (termasuk saat masih
 * berjalan) dengan detik berjalan sejauh ini, supaya UI bisa menampilkan
 * info "lebih dari 5 menit" tanpa membatalkan apa pun.
 */
export async function getMlAnalisaViaJob(
  documentId: number,
  mode: 'deterministik' | 'ai' = 'ai',
  segar: boolean = false,
  signal?: AbortSignal,
  onProgress?: (detikBerjalan: number) => void
): Promise<MlAnalisaResponse> {
  const query = new URLSearchParams();
  query.append('mode', mode);
  if (segar) query.append('segar', 'true');

  const mulai = await apiJson<MlAnalisaJobStart>(
    'POST',
    `${ML_API_BASE_URL}/analisa/${documentId}/mulai?${query.toString()}`,
    undefined,
    { signal }
  );

  for (;;) {
    const job = await apiFetch<MlAnalisaJobStatus>(
      `${ML_API_BASE_URL}/analisa-job/${mulai.job_id}`,
      { signal }
    );
    onProgress?.(job.berjalan_detik);

    if (job.status === 'selesai' && job.hasil) {
      const res = job.hasil;
      if (res && typeof res === 'object' && res.kerangka !== undefined && res.kerangka !== null) {
        return { ...res, kerangka: normalisasiKerangka(res.kerangka) };
      }
      return res;
    }
    if (job.status === 'gagal') {
      const detail = job.error?.detail;
      const pesan = typeof detail === 'object' && detail && 'message' in (detail as Record<string, unknown>)
        ? String((detail as Record<string, unknown>).message)
        : typeof detail === 'string' ? detail : 'Analisa gagal di layanan ML.';
      throw new Error(pesan);
    }

    await tunda(ANALISA_JOB_POLL_MS, signal);
  }
}

/**
 * Mengambil daftar dokumen yang siap dianalisis dari katalog Lapisan Data.
 * Endpoint: GET /dokumen
 */
export async function getMlDokumen(
  params?: { peran?: 'corpus_eksisting' | 'draft_kajian'; limit?: number },
  signal?: AbortSignal
): Promise<MlDokumenListResponse> {
  const query = new URLSearchParams();
  if (params?.peran) query.append('peran', params.peran);
  if (params?.limit) query.append('limit', String(params.limit));
  const qs = query.toString() ? `?${query.toString()}` : '';

  return apiFetch<MlDokumenListResponse>(`${ML_API_BASE_URL}/dokumen${qs}`, { signal });
}

/**
 * Mengambil daftar dokumen regulasi dari basis data Knowledge Base backend.
 * Endpoint: GET /api/v1/documents/
 */
export async function getKnowledgeBaseDocuments(
  params?: { q?: string; limit?: number; skip?: number; document_role?: string },
  signal?: AbortSignal
): Promise<DocumentsResponse> {
  const qs = params ? buildQueryString(params as Record<string, unknown>) : '';
  return apiFetch<DocumentsResponse>(`/api/v1/documents/${qs}`, { signal });
}

// ============================================================================
// 8. Ekspor Hasil Analisa Regulasi (GET /api/v1/documents/{document_id}/analisa/ekspor)
// ============================================================================

// ============================================================================
// 8b. Perbandingan Analisis Deterministik vs AI (GET /api/v1/documents/{document_id}/analisa/banding)
// ============================================================================

export interface ModeAnalysisDetail {
  dibuat?: string | null;
  basi?: boolean;
  ml_version?: string | null;
  hasil?: MlAnalisaResponse | null;
}

export interface DocumentAnalysisComparisonResponse {
  document_id: number;
  deterministik?: ModeAnalysisDetail | null;
  ai?: ModeAnalysisDetail | null;
  catatan: string;
}

/**
 * Mengambil data perbandingan analisa deterministik vs AI berdampingan (US-05 #49).
 * Endpoint: GET /api/v1/documents/{document_id}/analisa/banding
 */
export async function getDocumentAnalysisComparison(
  documentId: number,
  signal?: AbortSignal
): Promise<DocumentAnalysisComparisonResponse> {
  return apiFetch<DocumentAnalysisComparisonResponse>(
    `/api/v1/documents/${documentId}/analisa/banding`,
    { signal }
  );
}


export type AnalysisExportFormat = 'docx' | 'csv' | 'json';

export interface ExportDocumentAnalysisParams {
  format?: AnalysisExportFormat;
  mode?: 'deterministik' | 'ai';
  run_id?: number | null;
}

/**
 * Mengekspor hasil analisa regulasi (DOCX, CSV, JSON) langsung dari basis data backend (US-40).
 * Endpoint: GET /api/v1/documents/{document_id}/analisa/ekspor
 *
 * Parameter yang didukung:
 * - documentId: ID dokumen regulasi yang diekspor
 * - paramsOrFormat: Opsi ekspor ({ format, mode, run_id }) atau langsung string format ('docx' | 'csv' | 'json')
 * - mode: Mode analisa ('deterministik' | 'ai') jika parameter kedua berupa string format
 * - runId: ID eksekusi tertentu dari riwayat analisa (opsional)
 * - signal: AbortSignal untuk pembatalan fetch
 *
 * Mengembalikan DocumentBlob dengan properti .filename dan .contentType dari header response.
 */
export async function exportDocumentAnalysis(
  documentId: number,
  paramsOrFormat?: AnalysisExportFormat | ExportDocumentAnalysisParams,
  mode?: 'deterministik' | 'ai',
  runId?: number | null,
  signal?: AbortSignal
): Promise<DocumentBlob> {
  let formatVal: AnalysisExportFormat = 'docx';
  let modeVal: 'deterministik' | 'ai' | undefined = undefined;
  let runIdVal: number | null | undefined = undefined;
  let abortSignal: AbortSignal | undefined = signal;

  if (typeof paramsOrFormat === 'string') {
    formatVal = paramsOrFormat;
    modeVal = mode;
    runIdVal = runId;
    abortSignal = signal;
  } else if (paramsOrFormat && typeof paramsOrFormat === 'object') {
    if (paramsOrFormat.format) formatVal = paramsOrFormat.format;
    modeVal = paramsOrFormat.mode;
    runIdVal = paramsOrFormat.run_id;
    if (mode && typeof (mode as unknown) === 'object' && 'aborted' in (mode as unknown as Record<string, unknown>)) {
      abortSignal = mode as unknown as AbortSignal;
    }
  }

  const queryParams: Record<string, unknown> = {
    format: formatVal,
  };
  if (modeVal) {
    queryParams.mode = modeVal;
  }
  if (typeof runIdVal === 'number' && runIdVal > 0) {
    queryParams.run_id = runIdVal;
  }

  const qs = buildQueryString(queryParams);
  return apiFetchBlob(`/api/v1/documents/${documentId}/analisa/ekspor${qs}`, {
    signal: abortSignal,
    timeout: ANALISA_TIMEOUT_MS,
  });
}

// ============================================================================
// 9. Helper Penentu Kesiapan Dokumen untuk Polling
// ============================================================================

/**
 * Menentukan apakah dokumen telah selesai diekstraksi dan memiliki pasal sehingga siap dianalisis ML.
 */
export function isDocumentReadyForAnalysis(doc: DocumentStatusResponse): boolean {
  const isTerminalSuccess = doc.processing_status === 'terindeks' || doc.processing_status === 'perlu_koreksi';
  const hasContent = (Array.isArray(doc.articles) && doc.articles.length > 0) || (typeof doc.full_text_length === 'number' && doc.full_text_length > 0);
  return Boolean(isTerminalSuccess && hasContent);
}

/**
 * Menentukan apakah pemrosesan dokumen mengalami kegagalan terminal.
 */
export function isDocumentProcessingFailed(doc: DocumentStatusResponse): boolean {
  return doc.processing_status === 'gagal' || doc.processing_status === 'ditolak';
}

// ============================================================================
// 10. Helper Parsing & Normalisasi Referensi Pasal (US-37 / FR-ANL-06)
// ============================================================================

export interface ParsedPasalRef {
  /** Nomor pasal ternormalisasi (huruf kapital), misal "5", "5A", "12B". Null jika tidak dikenali */
  pasalNum: string | null;
  /** Nomor ayat jika tercantum dalam referensi, misal "2" dari "Pasal 3 ayat (2)" */
  ayatNum: string | null;
  /** Pengenal DOM canonical, misal "pasal-5a". Null jika nomor pasal tidak valid */
  canonicalId: string | null;
  /** String mentah rujukan asal */
  raw: string;
}

/**
 * Mem-parsing string rujukan pasal hukum secara presisi.
 * Mendukung format:
 * - "Pasal 5" -> { pasalNum: "5", ayatNum: null, canonicalId: "pasal-5" }
 * - "Pasal 5A" / "Pasal 5a" -> { pasalNum: "5A", ayatNum: null, canonicalId: "pasal-5a" }
 * - "Pasal 12B" -> { pasalNum: "12B", ayatNum: null, canonicalId: "pasal-12b" }
 * - "Pasal 3 ayat (2)" / "Pasal 3 ayat 2" -> { pasalNum: "3", ayatNum: "2", canonicalId: "pasal-3" }
 * - Format non-standar / "Teks dokumen (pasal tidak terbaca)" -> { pasalNum: null, ayatNum: null, canonicalId: null }
 */
export function parsePasalRef(str: string): ParsedPasalRef {
  if (!str || typeof str !== 'string') {
    return { pasalNum: null, ayatNum: null, canonicalId: null, raw: '' };
  }
  const trimmed = str.trim();

  // Pola 0: Diktum (misal "Diktum KESATU", "KESATU", "Diktum KEDUA", "KEDUA", dsb.)
  const diktumMatch = trimmed.match(/^(?:Diktum\s+)?(KE(?:SATU|DUA|TIGA|EMPAT|LIMA|ENAM|TUJUH|DELAPAN|SEMBILAN|SEPULUH|SEBELAS|DUA\s*BELAS|\d+))\b/i);
  if (diktumMatch) {
    const norm = diktumMatch[1].toUpperCase().replace(/\s+/g, '');
    return {
      pasalNum: norm,
      ayatNum: null,
      canonicalId: `diktum-${norm.toLowerCase()}`,
      raw: trimmed
    };
  }

  // Pola 1: "Pasal 5", "Pasal 5A", "Pasal 5-A", "Pasal 5 A" (di mana A adalah huruf tunggal, bukan awal kata seperti 'ayat')
  // diikuti opsional "ayat (2)" atau "ayat 2"
  const match = trimmed.match(/Pasal\s+([0-9]+)(?:[\s-]*([A-Za-z])(?![A-Za-z]))?(?:\s+ayat\s*\(?([0-9]+)\)?)?/i);
  if (match) {
    const baseNum = match[1].replace(/^0+(?=\d)/, '');
    const letter = match[2] ? match[2].toUpperCase() : '';
    const num = baseNum + letter;
    const ayat = match[3] || null;
    return {
      pasalNum: num,
      ayatNum: ayat,
      canonicalId: `pasal-${num.toLowerCase()}`,
      raw: trimmed
    };
  }

  // Pola 2: String numerik langsung dengan sufiks huruf opsional, misal "5", "5A", "05", "12B", "5 A", "5-A"
  const numOnlyMatch = trimmed.match(/^([0-9]+)(?:[\s-]*([A-Za-z])(?![A-Za-z]))?$/);
  if (numOnlyMatch) {
    const baseNum = numOnlyMatch[1].replace(/^0+(?=\d)/, '');
    const letter = numOnlyMatch[2] ? numOnlyMatch[2].toUpperCase() : '';
    const num = baseNum + letter;
    return {
      pasalNum: num,
      ayatNum: null,
      canonicalId: `pasal-${num.toLowerCase()}`,
      raw: trimmed
    };
  }

  return { pasalNum: null, ayatNum: null, canonicalId: null, raw: trimmed };
}

// ============================================================================
// 11. Normalisasi Kerangka Bab & Pasal dari Layanan ML
// ============================================================================

/** Rentang pasal, mis. "Pasal 1–5", "Pasal 1-5", "Pasal 1 s.d. 5", "Pasal 1 sampai dengan Pasal 5" */
const RENTANG_PASAL = /^Pasal\s+(\d+)\s*(?:[-–—]|s\.?\s*d\.?|sampai(?:\s+dengan)?)\s*(?:Pasal\s+)?(\d+)$/i;

/** Rentang lebih lebar dari ini dianggap tidak wajar dan tidak dipecah */
const MAKS_LEBAR_RENTANG = 1000;

/**
 * Memecah satu entri pasal kerangka menjadi daftar pasal.
 * - "Pasal 1–5" -> pasal dari `articles` yang nomornya 1..5 (termasuk sisipan seperti 5A);
 *   bila `articles` kosong atau tidak ada yang cocok, dipecah per nomor: Pasal 1, Pasal 2, ... Pasal 5
 * - Nomor polos "3" -> "Pasal 3"
 * - Selain itu dikembalikan apa adanya
 */
function pecahRentangPasal(teks: string, articles?: DocumentArticleSummary[]): string[] {
  const trimmed = teks.trim();
  if (!trimmed) return [];

  const match = trimmed.match(RENTANG_PASAL);
  if (!match) {
    return [/^\d+[A-Za-z]?$/.test(trimmed) ? `Pasal ${trimmed.toUpperCase()}` : trimmed];
  }

  const awal = Number(match[1]);
  const akhir = Number(match[2]);
  if (akhir < awal || akhir - awal > MAKS_LEBAR_RENTANG) {
    return [trimmed];
  }

  if (articles && articles.length > 0) {
    const dariArticles: string[] = [];
    for (const a of articles) {
      const pasalNum = parsePasalRef(a.article_number).pasalNum;
      if (!pasalNum) continue;
      const nomor = parseInt(pasalNum, 10);
      const label = `Pasal ${pasalNum}`;
      if (nomor >= awal && nomor <= akhir && !dariArticles.includes(label)) {
        dariArticles.push(label);
      }
    }
    if (dariArticles.length > 0) return dariArticles;
  }

  return Array.from({ length: akhir - awal + 1 }, (_, i) => `Pasal ${awal + i}`);
}

/**
 * Menyeragamkan `kerangka[].pasal` menjadi string[].
 *
 * Layanan ML (pipeline/hero/analysis/structured.py `framework`) mengirim `pasal` sebagai satu string
 * rentang, mis. "Pasal 1–5" atau "Pasal 3", dan gateway backend meneruskannya apa adanya.
 * Fixture tes ekspor backend memakai string[] nomor polos (["1", "2"]). Keduanya diterima.
 *
 * Aman dipanggil ulang dengan `articles` setelah status dokumen dimuat: rentang dipecah ulang dari
 * `pasal_sumber` sehingga pasal sisipan (mis. 5A) ikut tercantum.
 */
export function normalisasiKerangka(
  kerangka: unknown,
  articles?: DocumentArticleSummary[]
): MlAnalisaFrameworkChapter[] {
  if (!Array.isArray(kerangka)) return [];

  return kerangka
    .filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === 'object')
    .map((item) => {
      const sumber = typeof item.pasal_sumber === 'string' ? item.pasal_sumber : item.pasal;

      let pasal: string[] = [];
      if (typeof sumber === 'string') {
        pasal = pecahRentangPasal(sumber, articles);
      } else if (Array.isArray(sumber)) {
        pasal = sumber
          .filter((p): p is string | number => typeof p === 'string' || typeof p === 'number')
          .flatMap((p) => pecahRentangPasal(String(p), articles));
      }

      const bab: MlAnalisaFrameworkChapter = {
        bab: typeof item.bab === 'string' ? item.bab : String(item.bab ?? ''),
        judul: typeof item.judul === 'string' ? item.judul : '',
        pasal,
      };
      if (typeof sumber === 'string') {
        bab.pasal_sumber = sumber;
      }
      return bab;
    });
}

// ============================================================================
// 12. Normalisasi Narasi Ringkasan AI
// ============================================================================

export type MlAnalisaAiSentenceNormal = Required<MlAnalisaAiSentence>;

function daftarTeks(nilai: unknown): string[] {
  return Array.isArray(nilai)
    ? nilai.filter((x): x is string => typeof x === 'string' && x.trim() !== '')
    : [];
}

/**
 * Menyeragamkan `ringkasan_ai` / `ai.ringkasan` menjadi daftar kalimat.
 * Menerima list {kalimat, fakta, rujukan} (bentuk pipeline), list string, atau satu string (data lama).
 * Item tanpa kalimat dibuang.
 */
export function normalisasiRingkasanAi(nilai: unknown): MlAnalisaAiSentenceNormal[] {
  const dariTeks = (teks: string): MlAnalisaAiSentenceNormal[] =>
    teks.trim() ? [{ kalimat: teks.trim(), fakta: [], rujukan: [] }] : [];

  if (typeof nilai === 'string') return dariTeks(nilai);
  if (!Array.isArray(nilai)) return [];

  return nilai.flatMap((item): MlAnalisaAiSentenceNormal[] => {
    if (typeof item === 'string') return dariTeks(item);
    if (!item || typeof item !== 'object') return [];
    const obj = item as Record<string, unknown>;
    if (typeof obj.kalimat !== 'string' || obj.kalimat.trim() === '') return [];
    return [{ kalimat: obj.kalimat.trim(), fakta: daftarTeks(obj.fakta), rujukan: daftarTeks(obj.rujukan) }];
  });
}

// ============================================================================
// 11. Manajemen Persistensi Workspace Analisa Regulasi (Pekerjaan B)
// ============================================================================

export interface StoredAnalisaWorkspace {
  documentId: number;
  mode: 'deterministik' | 'ai';
  stage?: 'summary' | 'analisa';
  selectedPasal?: string;
  activeTab?: 'ringkasan' | 'poin_utama' | 'dasar_hukum' | 'info_tambahan' | 'harmonisasi' | 'perbandingan';
  updatedAt?: number;
}

export const ANALISA_WORKSPACE_STORAGE_KEY = 'hero_analisa_active_workspace';

export function getStoredAnalisaWorkspace(): StoredAnalisaWorkspace | null {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return null;
    const raw = sessionStorage.getItem(ANALISA_WORKSPACE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.documentId === 'number' && parsed.documentId > 0) {
      return {
        documentId: parsed.documentId,
        mode: parsed.mode === 'ai' ? 'ai' : 'deterministik',
        stage: parsed.stage === 'analisa' ? 'analisa' : 'summary',
        selectedPasal: typeof parsed.selectedPasal === 'string' ? parsed.selectedPasal : undefined,
        activeTab: typeof parsed.activeTab === 'string' ? parsed.activeTab : undefined,
        updatedAt: typeof parsed.updatedAt === 'number' ? parsed.updatedAt : undefined,
      };
    }
  } catch {
    // Abaikan jika storage restricted / parsing gagal
  }
  return null;
}

export function saveStoredAnalisaWorkspace(state: Partial<StoredAnalisaWorkspace> & { documentId: number }): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    const existing = getStoredAnalisaWorkspace();
    const merged: StoredAnalisaWorkspace = {
      documentId: state.documentId,
      mode: state.mode ?? existing?.mode ?? 'deterministik',
      stage: state.stage ?? existing?.stage ?? 'summary',
      selectedPasal: state.selectedPasal !== undefined ? state.selectedPasal : existing?.selectedPasal,
      activeTab: state.activeTab !== undefined ? state.activeTab : existing?.activeTab,
      updatedAt: Date.now(),
    };
    sessionStorage.setItem(ANALISA_WORKSPACE_STORAGE_KEY, JSON.stringify(merged));
  } catch {
    // Abaikan kegagalan penulisan storage
  }
}

export function clearStoredAnalisaWorkspace(): void {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return;
    sessionStorage.removeItem(ANALISA_WORKSPACE_STORAGE_KEY);
  } catch {
    // Abaikan
  }
}

// ============================================================================
// 12. Riwayat Draft Regulasi & Riwayat Eksekusi Analisa (Langkah 21, US-10)
// ============================================================================

export interface ListDraftDocumentsParams {
  skip?: number;
  limit?: number;
  q?: string;
}

/**
 * Mengambil daftar dokumen draft kajian yang pernah diunggah.
 * Endpoint: GET /api/v1/documents?document_role=draft_kajian
 */
export async function listDraftDocuments(
  params?: ListDraftDocumentsParams,
  signal?: AbortSignal
): Promise<DocumentsResponse> {
  const queryParams: Record<string, string | number> = {
    document_role: 'draft_kajian',
    limit: params?.limit ?? 10,
    skip: params?.skip ?? 0,
    // Riwayat draft diurutkan dari yang terakhir diunggah. Tanpa ini backend memakai urutan
    // tanggal penetapan, sehingga draft baru (tanpa tanggal) tampil di halaman terakhir (temuan UAT 2.2).
    sort: 'created_desc',
  };
  if (params?.q) {
    queryParams.q = params.q;
  }
  const qs = buildQueryString(queryParams as Record<string, unknown>);
  return apiFetch<DocumentsResponse>(`/api/v1/documents${qs}`, { signal });
}

export interface AnalysisRunItem {
  run_id: number;
  kind: 'analisa' | 'harmonisasi';
  dibuat: string | null;
  oleh?: string | null;
  mode_diminta: 'deterministik' | 'ai';
  mode_dipakai?: 'deterministik' | 'ai' | null;
  sumber: string;
  segar: boolean;
  http_status: number;
  error_code?: string | null;
  ml_version?: string | null;
  ringkasan_output?: {
    jumlah_poin?: number;
    kata_ringkasan?: number;
    waktu_ms?: number;
    jumlah_temuan?: number;
    [key: string]: unknown;
  } | null;
  duration_ms?: number | null;
  fingerprint_sama_dengan_sekarang?: boolean;
}

export interface AnalysisRunsListResponse {
  document_id: number;
  total: number;
  items: AnalysisRunItem[];
  catatan?: string | null;
}

/**
 * Mengambil riwayat eksekusi analisa atau harmonisasi untuk dokumen tertentu.
 * Endpoint: GET /api/v1/documents/{documentId}/analisa/riwayat?kind={kind}
 */
export async function getDocumentAnalysisRuns(
  documentId: number,
  kind?: 'analisa' | 'harmonisasi',
  signal?: AbortSignal
): Promise<AnalysisRunsListResponse> {
  const qs = kind ? `?kind=${kind}` : '';
  return apiFetch<AnalysisRunsListResponse>(`/api/v1/documents/${documentId}/analisa/riwayat${qs}`, { signal });
}

// ============================================================================
// 13. Validasi Berkas PDF & Pemetaan Pesan Galat Unggah Draf (UAT 2.2)
// ============================================================================

/**
 * Memeriksa keberadaan header standar '%PDF-' pada 1.024 byte pertama berkas,
 * selaras dengan validasi magic bytes di backend (`file_validation.py`).
 */
export async function periksaHeaderPdf(file: File): Promise<boolean> {
  if (typeof file.slice !== 'function') {
    return true;
  }
  try {
    const headerBuffer = await file.slice(0, 1024).arrayBuffer();
    const bytes = new Uint8Array(headerBuffer);
    // Cari urutan byte '%PDF-' -> [0x25, 0x50, 0x44, 0x46, 0x2d]
    for (let i = 0; i <= bytes.length - 5; i++) {
      if (
        bytes[i] === 0x25 &&
        bytes[i + 1] === 0x50 &&
        bytes[i + 2] === 0x44 &&
        bytes[i + 3] === 0x46 &&
        bytes[i + 4] === 0x2d
      ) {
        return true;
      }
    }
    return false;
  } catch {
    return true;
  }
}

/**
 * Menyaring pesan mentah backend agar tidak menampilkan stack trace, JSON,
 * atau detail exception internal kepada pengguna.
 */
function sanitasiPesanBackend(teks: unknown): string | null {
  if (typeof teks !== 'string') return null;
  const bersih = teks.trim();
  if (!bersih) return null;
  if (
    /traceback|exception|stack|syntaxerror|typeerror|sqlalchemy|pydantic|file "|line \d+|^\s*[[{]/i.test(
      bersih
    )
  ) {
    return null;
  }
  return bersih;
}

/**
 * Memetakan kode alasan penolakan berkas resmi dari backend (`FileRejectCode` / `REASON_CODE_MAP`)
 * ke pesan terstruktur (judul, deskripsi, solusi).
 */
export function pesanErrorDariKodeBerkas(
  reasonCode: string | null | undefined,
  maxUploadMb: number = DEFAULT_MAX_UPLOAD_MB
): PesanErrorUnggah | null {
  if (!reasonCode) return null;
  switch (reasonCode.trim().toLowerCase()) {
    case 'format_tidak_didukung':
      return {
        judul: 'Berkas tidak dapat diproses',
        deskripsi: 'Pastikan berkas yang diunggah merupakan dokumen peraturan dalam format PDF.',
        solusi: 'Periksa kembali file yang dipilih, lalu unggah ulang dokumen PDF peraturan yang sesuai.',
      };
    case 'berkas_kosong':
      return {
        judul: 'Berkas tidak dapat diproses',
        deskripsi: 'Berkas yang dipilih kosong (0 byte) sehingga tidak memiliki isi naskah peraturan.',
        solusi: 'Periksa kembali file yang dipilih, lalu unggah ulang dokumen PDF peraturan yang utuh dan tidak kosong.',
      };
    case 'ukuran_melebihi_batas':
      return {
        judul: 'Ukuran berkas melebihi batas',
        deskripsi: formatUploadLimitErrorMessage(maxUploadMb),
        solusi: 'Kompres ukuran berkas PDF Anda atau pilih berkas yang lebih kecil dari batas maksimal, lalu unggah ulang.',
      };
    case 'pdf_rusak':
      return {
        judul: 'Berkas PDF rusak atau tidak dapat dibaca',
        deskripsi: 'Struktur berkas PDF rusak, tidak lengkap, atau tidak memiliki halaman yang valid.',
        solusi: 'Unduh ulang berkas PDF peraturan asli atau ekspor ulang sebagai PDF yang utuh, lalu unggah kembali.',
      };
    case 'bukan_dokumen_regulasi':
      return {
        judul: 'Berkas bukan dokumen peraturan',
        deskripsi:
          'Isi berkas tidak memuat penanda dokumen peraturan (misalnya jenis dan nomor peraturan, Pasal, atau BAB) maupun Catatan/Nota Dinas.',
        solusi:
          'Pastikan yang diunggah adalah dokumen peraturan resmi, rancangan peraturan, atau Catatan/Nota Dinas dalam format PDF, lalu unggah ulang.',
      };
    case 'pdf_terenkripsi':
      return {
        judul: 'Berkas PDF terkunci kata sandi',
        deskripsi: 'Berkas PDF dilindungi kata sandi sehingga isi peraturan tidak dapat diekstrak oleh sistem.',
        solusi: 'Hapus proteksi kata sandi pada berkas PDF terlebih dahulu, lalu unggah ulang dokumen tersebut.',
      };
    case 'pdf_tidak_aman':
      return {
        judul: 'Berkas PDF tidak aman',
        deskripsi:
          'PDF memuat perintah untuk menjalankan program atau menyisipkan berkas program, sehingga ditolak demi keamanan.',
        solusi:
          'Gunakan berkas PDF peraturan asli dari sumber resmi, atau cetak ulang/ekspor ulang dokumen menjadi PDF biasa, lalu unggah kembali.',
      };
    case 'teks_kosong':
    case 'teks_kosong_ocr':
      return {
        judul: 'Teks peraturan tidak ditemukan dalam berkas',
        deskripsi: 'Sistem tidak menemukan teks peraturan yang dapat diproses dari dokumen PDF ini.',
        solusi: 'Pastikan berkas merupakan dokumen PDF peraturan yang terbaca jelas (bukan berkas kosong atau pindaian buram), lalu unggah ulang.',
      };
    case 'kategori_tidak_ditemukan':
      return {
        judul: 'Kategori dokumen tidak ditemukan',
        deskripsi: 'Kategori tujuan yang dipilih tidak tersedia pada pangkalan data.',
        solusi: 'Muat ulang halaman lalu coba unggah kembali, atau hubungi administrator sistem.',
      };
    default:
      return null;
  }
}

/**
 * Memeriksa apakah error dari `/extract-metadata` secara spesifik menandakan
 * berkas PDF tidak valid/terenkripsi/terlalu besar (berbeda dari kasus offline
 * atau PDF hasil pindai yang hanya gagal dibaca metadatanya).
 */
export function deteksiGalatValidasiEkstraksiMetadata(
  err: unknown,
  maxUploadMb: number = DEFAULT_MAX_UPLOAD_MB
): PesanErrorUnggah | null {
  if (!(err instanceof ApiError)) return null;

  if (err.status === 413) {
    return pesanErrorDariKodeBerkas('ukuran_melebihi_batas', maxUploadMb);
  }

  const rawDetail = typeof err.detail === 'string' ? err.detail : err.message;
  const lower = rawDetail.toLowerCase();

  if (err.status === 400 && lower.includes('harus berupa berkas pdf')) {
    return pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb);
  }

  if (err.status === 422) {
    if (lower.includes('terenkripsi') || lower.includes('kata sandi')) {
      return pesanErrorDariKodeBerkas('pdf_terenkripsi', maxUploadMb);
    }
    // pdf_tidak_aman dicek sebelum "program atau arsip" karena keduanya memuat kata "program".
    if (lower.includes('menjalankan program') || lower.includes('menyisipkan berkas program')) {
      return pesanErrorDariKodeBerkas('pdf_tidak_aman', maxUploadMb);
    }
    if (lower.includes('program atau arsip')) {
      return pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb);
    }
    if (lower.includes('berkas pdf rusak') || lower.includes('tidak memiliki halaman')) {
      return pesanErrorDariKodeBerkas('pdf_rusak', maxUploadMb);
    }
    if (lower.includes('bukan pdf yang valid') || lower.includes('hanya berkas pdf yang diterima')) {
      return pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb);
    }
    if (lower.includes('kosong (0 byte)')) {
      return pesanErrorDariKodeBerkas('berkas_kosong', maxUploadMb);
    }
  }

  return null;
}

/**
 * Memetakan error ekstraksi metadata non-penolakan-file (jaringan, 401/403, 5xx, atau
 * metadata tidak terbaca) menjadi pesan ramah pengguna agar UI dapat menawarkan Ekstrak Ulang.
 */
export function pesanGalatEkstraksiMetadata(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 0) {
      return 'Tidak dapat terhubung ke peladen saat mengekstrak metadata. Periksa koneksi jaringan atau coba Ekstrak Ulang.';
    }
    if (err.status === 401) {
      return 'Sesi login Anda berakhir sehingga ekstraksi metadata gagal. Silakan masuk kembali.';
    }
    if (err.status === 403) {
      return 'Peran akun Anda tidak memiliki izin untuk mengekstrak metadata dokumen.';
    }
    if (err.status >= 500) {
      return `Peladen mengalami gangguan (HTTP ${err.status}) saat membaca metadata PDF. Anda dapat mencoba Ekstrak Ulang atau mengisi secara manual.`;
    }
    const clean = sanitasiPesanBackend(err.message);
    if (clean) {
      return `${clean}. Anda tetap dapat mengisi metadata secara manual atau mencoba Ekstrak Ulang.`;
    }
  }
  return 'Ekstraksi metadata otomatis gagal dijalankan. Silakan coba Ekstrak Ulang atau lengkapi kolom metadata secara manual.';
}

/**
 * Menyusun pesan error unggah draf yang komunikatif, aman, dan berorientasi solusi.
 * Tidak menganggap semua HTTP 400/422/500 sebagai galat format berkas.
 */
export function pesanGalatUnggahDraf(
  err: unknown,
  maxUploadMb: number = DEFAULT_MAX_UPLOAD_MB
): PesanErrorUnggah {
  if (err instanceof UploadDraftError) {
    const terpetakan = pesanErrorDariKodeBerkas(err.reasonCode, maxUploadMb);
    // bukan_dokumen_regulasi: pesan lengkap (penyebab + solusi) dikirim backend di field `error`
    if (terpetakan && err.reasonCode === 'bukan_dokumen_regulasi' && err.backendMessage?.trim()) {
      return {
        ...terpetakan,
        deskripsi: err.backendMessage.trim(),
        solusi: 'Pilih berkas PDF yang sesuai, lalu unggah ulang.',
      };
    }
    if (terpetakan) return terpetakan;

    return {
      judul: 'Gagal memproses berkas',
      deskripsi: 'Peladen belum berhasil menyelesaikan pemrosesan berkas yang diunggah.',
      solusi: 'Silakan coba unggah ulang beberapa saat lagi atau hubungi administrator apabila kendala berlanjut.',
    };
  }

  if (err instanceof ApiError) {
    const detailObj =
      err.detail && typeof err.detail === 'object' && !Array.isArray(err.detail)
        ? (err.detail as Record<string, unknown>)
        : null;
    const kode = typeof detailObj?.code === 'string' ? detailObj.code : null;

    const terpetakanDariKode = pesanErrorDariKodeBerkas(kode, maxUploadMb);
    if (terpetakanDariKode) return terpetakanDariKode;

    if (err.status === 0) {
      return {
        judul: 'Tidak dapat terhubung ke peladen',
        deskripsi: 'Koneksi ke peladen backend terputus atau peladen belum merespons saat mengunggah berkas.',
        solusi: 'Periksa koneksi jaringan Anda dan pastikan layanan backend aktif, lalu coba kembali.',
      };
    }

    if (err.status === 401) {
      return {
        judul: 'Sesi autentikasi berakhir',
        deskripsi: 'Anda belum masuk atau sesi login Anda sudah tidak aktif.',
        solusi: 'Silakan masuk kembali ke akun Anda, lalu ulangi proses unggah berkas.',
      };
    }

    if (err.status === 403) {
      return {
        judul: 'Akses unggah tidak diizinkan',
        deskripsi: 'Akun atau peran Anda tidak memiliki izin untuk mengunggah dokumen regulasi.',
        solusi: 'Hubungi administrator sistem apabila Anda memerlukan hak akses pengunggahan dokumen.',
      };
    }

    if (err.status === 413) {
      const batas =
        typeof detailObj?.batas_mb === 'number' && detailObj.batas_mb > 0
          ? detailObj.batas_mb
          : maxUploadMb;
      return pesanErrorDariKodeBerkas('ukuran_melebihi_batas', batas)!;
    }

    if (err.status === 422) {
      if (kode === 'draft_publik_butuh_persetujuan') {
        const msgBersih = sanitasiPesanBackend(detailObj?.message);
        return {
          judul: 'Persetujuan publikasi diperlukan',
          deskripsi:
            msgBersih ||
            'Dokumen draft kajian memerlukan data persetujuan publikasi sebelum dapat diunggah.',
          solusi: 'Lengkapi informasi persetujuan publikasi atau hubungi administrator untuk pengaturan akses dokumen.',
        };
      }

      const rawText =
        typeof detailObj?.message === 'string'
          ? detailObj.message
          : typeof err.detail === 'string'
          ? err.detail
          : '';
      const lower = rawText.toLowerCase();

      // Hanya klasifikasikan sebagai galat file jika pesan validasi spesifik merujuk ke PDF
      if (lower.includes('bukan pdf') || lower.includes('ekstensi .pdf') || lower.includes('berkas pdf')) {
        return pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb)!;
      }

      if (
        lower.includes('tanggal') ||
        lower.includes('category_id') ||
        lower.includes('metadata per-dokumen') ||
        Array.isArray(err.detail)
      ) {
        const msgBersih = sanitasiPesanBackend(rawText);
        return {
          judul: 'Data formulir belum sesuai',
          deskripsi: msgBersih || 'Sebagian isian metadata dokumen belum sesuai dengan format yang diminta.',
          solusi: 'Periksa kembali kolom judul, nomor regulasi, dan tanggal kajian, lalu coba kirim ulang.',
        };
      }

      return {
        judul: 'Permintaan tidak dapat divalidasi',
        deskripsi: 'Berkas atau data formulir yang dikirimkan belum memenuhi ketentuan validasi sistem.',
        solusi: 'Periksa kembali berkas PDF dan seluruh isian formulir, lalu coba ulang. Jika kendala berlanjut, hubungi administrator.',
      };
    }

    if (err.status === 400) {
      const rawText = typeof err.detail === 'string' ? err.detail : String(detailObj?.message ?? '');
      const lower = rawText.toLowerCase();
      if (lower.includes('harus berupa berkas pdf')) {
        return pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb)!;
      }
      if (lower.includes('tidak ada file yang diunggah')) {
        return {
          judul: 'Berkas belum dipilih',
          deskripsi: 'Tidak ada berkas yang diterima oleh peladen pada permintaan unggah ini.',
          solusi: 'Pilih kembali berkas PDF peraturan Anda, lalu klik tombol Mulai Analisis Regulasi.',
        };
      }
      return {
        judul: 'Permintaan unggah tidak dapat diproses',
        deskripsi: sanitasiPesanBackend(rawText) || 'Permintaan unggah tidak memenuhi syarat yang diharapkan peladen.',
        solusi: 'Periksa kembali berkas dan isian Anda, lalu coba unggah ulang atau hubungi administrator.',
      };
    }

    if (err.status >= 500) {
      return {
        judul: 'Terjadi gangguan pada peladen',
        deskripsi: 'Peladen mengalami kendala teknis internal saat memproses permintaan Anda.',
        solusi: 'Tunggu beberapa saat lalu coba kembali. Jika gangguan terus berulang, hubungi administrator sistem.',
      };
    }
  }

  return {
    judul: 'Gagal memproses permintaan',
    deskripsi: 'Terjadi kendala yang tidak terduga saat memproses permintaan unggah berkas.',
    solusi: 'Silakan coba kembali beberapa saat lagi atau hubungi administrator sistem jika masalah berlanjut.',
  };
}

export type { DocumentsResponse, DocumentItem, DocumentBlob };
