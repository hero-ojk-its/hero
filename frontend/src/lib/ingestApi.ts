import { apiFetch, apiJson, apiFetchBlob, apiUpload, type UploadProgressEvent, buildQueryString, type DocumentBlob, type DocumentItem } from './api';
export type { UploadProgressEvent };
import type { components } from './openapi';

// Re-export core schema types directly from openapi
export type ScrapingSourceCreate = components['schemas']['ScrapingSourceCreate'];
export type ScrapingSourceResponse = components['schemas']['ScrapingSourceResponse'];
export type ScrapingSourceUpdate = components['schemas']['ScrapingSourceUpdate'];
export type ScrapingSourceRunRequest = components['schemas']['ScrapingSourceRunRequest'];
export type FolderOptionItem = components['schemas']['FolderOptionItem'];
export type FolderOptionsResponse = components['schemas']['FolderOptionsResponse'];

export type ScanCreate = components['schemas']['ScanCreate'];
export type ScanSessionResponse = components['schemas']['ScanSessionResponse'];
export type ScanListResponse = components['schemas']['ScanListResponse'];
export type ScanSummaryCount = components['schemas']['ScanSummaryCount'];
export type ScanSelectionUpdate = components['schemas']['ScanSelectionUpdate'];
export type ScanSelectionResponse = components['schemas']['ScanSelectionResponse'];
export type ScanPullRequest = components['schemas']['ScanPullRequest'];
export type PullProgress = components['schemas']['PullProgress'];
export type RejectedSelection = components['schemas']['RejectedSelection'];

export type CandidateListResponse = components['schemas']['CandidateListResponse'];
export type CandidateResponse = components['schemas']['CandidateResponse'];
export type CandidateMatchDocument = components['schemas']['CandidateMatchDocument'];

export type NamingComponentsResponse = components['schemas']['NamingComponentsResponse'];
export type NamingComponentItem = components['schemas']['NamingComponentItem'];
export type NamingPreviewRequest = components['schemas']['NamingPreviewRequest'];
export type NamingPreviewResponse = components['schemas']['NamingPreviewResponse'];
export type NamingSampleInput = components['schemas']['NamingSampleInput'];

export type CategoryDetailResponse = components['schemas']['CategoryDetailResponse'];

export type UpdateMetadataIn = components['schemas']['UpdateMetadataIn'];
export type PersetujuanPublikIn = components['schemas']['PersetujuanPublikIn'];
export type UpdateDocumentStatusIn = components['schemas']['UpdateDocumentStatusIn'];
export type UpdateDocumentStatusResponse = components['schemas']['UpdateDocumentStatusResponse'];
export type StatusKeberlakuan = components['schemas']['StatusKeberlakuan'];

export type JenisSumber = components['schemas']['JenisSumber'];
export type StatusPindai = components['schemas']['StatusPindai'];
export type StatusKandidat = components['schemas']['StatusKandidat'];
export type TujuanTarik = components['schemas']['TujuanTarik'];
export type KlasifikasiAkses = components['schemas']['KlasifikasiAkses'];
export type PeranDokumen = components['schemas']['PeranDokumen'];

export interface ScanPullAcceptedResponse {
  job_id?: number;
  status: string;
  message: string;
}

export interface CandidateQueryParams {
  skip?: number;
  limit?: number;
  match_status?: string;
  doc_kind?: string;
  selected?: boolean;
  q?: string;
}

// ============================================================================
// 1. Scraping Sources API (/api/v1/scraping-sources/)
// ============================================================================

export interface ScrapingSourceQueryParams {
  is_active?: boolean;
  source_type?: JenisSumber;
}

export async function getScrapingSources(
  paramsOrSignal?: ScrapingSourceQueryParams | AbortSignal,
  signal?: AbortSignal
): Promise<ScrapingSourceResponse[]> {
  if (paramsOrSignal instanceof AbortSignal) {
    return apiFetch<ScrapingSourceResponse[]>('/api/v1/scraping-sources/', { signal: paramsOrSignal });
  }
  const qs = paramsOrSignal ? buildQueryString(paramsOrSignal as Record<string, unknown>) : '';
  return apiFetch<ScrapingSourceResponse[]>(`/api/v1/scraping-sources/${qs}`, { signal });
}

/**
 * Mengambil daftar opsi folder lokal yang tersedia via GET /api/v1/scraping-sources/folder-options
 */
export async function getFolderOptions(signal?: AbortSignal): Promise<FolderOptionsResponse> {
  return apiFetch<FolderOptionsResponse>('/api/v1/scraping-sources/folder-options', { signal });
}

export async function createScrapingSource(
  body: ScrapingSourceCreate,
  signal?: AbortSignal
): Promise<ScrapingSourceResponse> {
  return apiJson<ScrapingSourceResponse>('POST', '/api/v1/scraping-sources/', body, { signal });
}

export async function getScrapingSource(
  sourceId: number,
  signal?: AbortSignal
): Promise<ScrapingSourceResponse> {
  return apiFetch<ScrapingSourceResponse>(`/api/v1/scraping-sources/${sourceId}`, { signal });
}

export async function updateScrapingSource(
  sourceId: number,
  body: ScrapingSourceUpdate,
  signal?: AbortSignal
): Promise<ScrapingSourceResponse> {
  return apiJson<ScrapingSourceResponse>('PATCH', `/api/v1/scraping-sources/${sourceId}`, body, { signal });
}

export async function deleteScrapingSource(
  sourceId: number,
  signal?: AbortSignal
): Promise<{ message?: string }> {
  return apiJson<{ message?: string }>('DELETE', `/api/v1/scraping-sources/${sourceId}`, undefined, { signal });
}

export async function runScrapingSource(
  sourceId: number,
  body?: ScrapingSourceRunRequest,
  signal?: AbortSignal
): Promise<ScanSessionResponse> {
  return apiJson<ScanSessionResponse>('POST', `/api/v1/scraping-sources/${sourceId}/run`, body || {}, { signal });
}

// ============================================================================
// 2. Scans API (/api/v1/scans/)
// ============================================================================

export async function createScan(
  body: ScanCreate,
  signal?: AbortSignal
): Promise<{ scan_id: number; status: string; message: string }> {
  return apiJson<{ scan_id: number; status: string; message: string }>('POST', '/api/v1/scans/', body, { signal });
}

export async function getScan(
  scanId: number,
  signal?: AbortSignal
): Promise<ScanSessionResponse> {
  return apiFetch<ScanSessionResponse>(`/api/v1/scans/${scanId}`, { signal });
}

export async function listScans(
  params?: { limit?: number; skip?: number },
  signal?: AbortSignal
): Promise<ScanListResponse> {
  const qs = params ? buildQueryString(params) : '';
  return apiFetch<ScanListResponse>(`/api/v1/scans/${qs}`, { signal });
}

export async function cancelScan(
  scanId: number,
  signal?: AbortSignal
): Promise<ScanSessionResponse> {
  return apiJson<ScanSessionResponse>('POST', `/api/v1/scans/${scanId}/cancel`, undefined, { signal });
}

export async function getScanCandidates(
  scanId: number,
  params?: CandidateQueryParams,
  signal?: AbortSignal
): Promise<CandidateListResponse> {
  const qs = params ? buildQueryString(params as Record<string, unknown>) : '';
  return apiFetch<CandidateListResponse>(`/api/v1/scans/${scanId}/candidates${qs}`, { signal });
}

export async function updateScanSelection(
  scanId: number,
  body: ScanSelectionUpdate,
  signal?: AbortSignal
): Promise<ScanSelectionResponse> {
  return apiJson<ScanSelectionResponse>('PATCH', `/api/v1/scans/${scanId}/selection`, body, { signal });
}

export async function startScanPull(
  scanId: number,
  body: ScanPullRequest,
  wait: boolean = false,
  signal?: AbortSignal
): Promise<ScanPullAcceptedResponse | ScanSessionResponse> {
  const qs = wait ? '?wait=true' : '';
  return apiJson<ScanPullAcceptedResponse | ScanSessionResponse>(
    'POST',
    `/api/v1/scans/${scanId}/pull${qs}`,
    body,
    { signal }
  );
}

export async function downloadScanZip(
  scanId: number,
  signal?: AbortSignal
): Promise<DocumentBlob> {
  return apiFetchBlob(`/api/v1/scans/${scanId}/download`, { signal });
}

// ============================================================================
// 3. Naming Format API (/api/v1/naming/)
// ============================================================================

export async function getNamingComponents(signal?: AbortSignal): Promise<NamingComponentsResponse> {
  return apiFetch<NamingComponentsResponse>('/api/v1/naming/components', { signal });
}

export async function previewNaming(
  body: NamingPreviewRequest,
  signal?: AbortSignal
): Promise<NamingPreviewResponse> {
  return apiJson<NamingPreviewResponse>('POST', '/api/v1/naming/preview', body, { signal });
}

// ============================================================================
// 4. Categories API (/api/v1/categories/)
// ============================================================================

export async function getCategories(signal?: AbortSignal): Promise<CategoryDetailResponse[]> {
  return apiFetch<CategoryDetailResponse[]>('/api/v1/categories/', { signal });
}

// ============================================================================
// 5. Ingest Upload & Duplicate Check API (/api/v1/ingest/)
// ============================================================================

export type IngestUploadResponse = components['schemas']['IngestUploadResponse'];
export type IngestItemDetailResponse = components['schemas']['IngestItemDetailResponse'];
export type DuplicateCheckResponse = components['schemas']['DuplicateCheckResponse'];

export interface IngestJobItem {
  id: number;
  job_type: string;
  source_ref?: string | null;
  source_id?: number | null;
  status: string;
  started_at: string;
  finished_at?: string | null;
  success_count: number;
  duplicate_count: number;
  failed_count: number;
  total_found?: number | null;
  processed_count?: number;
  skipped_count?: number;
  open_failures_count?: number;
}

export interface IngestJobListResponse {
  total: number;
  items: IngestJobItem[];
}

export interface IngestJobQueryParams {
  skip?: number;
  limit?: number;
  status?: string;
  job_type?: string;
  source_id?: number;
}

/**
 * Menghitung hash SHA-256 dari berkas menggunakan Web Crypto API.
 * Mengembalikan string heksadesimal jika berhasil, atau null jika crypto.subtle tidak tersedia / gagal.
 */
export async function calculateFileHash(file: File): Promise<string | null> {
  if (typeof window === 'undefined' || !window.crypto || !window.crypto.subtle) {
    return null;
  }
  try {
    const arrayBuffer = await file.arrayBuffer();
    const hashBuffer = await window.crypto.subtle.digest('SHA-256', arrayBuffer);
    const hashArray = Array.from(new Uint8Array(hashBuffer));
    return hashArray.map((b) => b.toString(16).padStart(2, '0')).join('');
  } catch (err) {
    console.warn('Gagal menghitung SHA-256 berkas:', err);
    return null;
  }
}

/**
 * Pengecekan pra-unggah duplikasi berkas via GET /api/v1/ingest/check-duplicate
 */
export async function checkDuplicate(
  params: { file_hash?: string | null; file_size?: number | null },
  signal?: AbortSignal
): Promise<DuplicateCheckResponse> {
  const qs = buildQueryString(params as Record<string, unknown>);
  return apiFetch<DuplicateCheckResponse>(`/api/v1/ingest/check-duplicate${qs}`, { signal });
}

/**
 * Mengunggah berkas PDF secara manual via POST /api/v1/ingest/upload-pdf (multipart/form-data)
 * Menggunakan apiUpload (XHR) agar event kemajuan byte unggah aktual dapat dipantau secara riil.
 * Tanpa batas waktu: berkas besar tetap terunggah sampai selesai (dapat dibatalkan lewat `signal`).
 */
export async function uploadManualPdf(
  formData: FormData,
  signal?: AbortSignal,
  onProgress?: (progress: UploadProgressEvent) => void
): Promise<IngestUploadResponse> {
  return apiUpload<IngestUploadResponse>('/api/v1/ingest/upload-pdf', formData, {
    timeout: 0,
    signal,
    onProgress,
  });
}

/**
 * Mengambil riwayat pekerjaan ingest via GET /api/v1/ingest/jobs
 */
export async function getIngestJobs(
  params?: IngestJobQueryParams,
  signal?: AbortSignal
): Promise<IngestJobListResponse> {
  const qs = params ? buildQueryString(params as Record<string, unknown>) : '';
  return apiFetch<IngestJobListResponse>(`/api/v1/ingest/jobs${qs}`, { signal });
}

// ============================================================================
// 6. Ingest Job Detail & Failure Queue API (Bagian C)
// ============================================================================

export interface JobSourceInfo {
  id: number;
  name: string;
  source_type: string;
  base_url?: string | null;
}

export interface JobDocumentSummary {
  id: number;
  title: string;
  regulation_number?: string | null;
  document_role?: string;
  match_status?: string;
  processing_status?: string | null;
}

export interface JobFailureSummary {
  id: number;
  original_filename: string;
  failure_type: string;
  reason_code: string;
  message: string;
  is_retryable: boolean;
  quarantine_path?: string | null;
  attempt_count: number;
  follow_up_status: string;
  duplicate_of_document_id?: number | null;
  duplicate_of_document?: {
    id: number;
    title: string;
    regulation_number?: string | null;
  } | null;
}

export interface JobDetailResponse {
  id: number;
  job_type: string;
  source_ref?: string | null;
  source_id?: number | null;
  source?: JobSourceInfo | null;
  retry_of_failure_id?: number | null;
  triggered_by?: string | null;
  status: string;
  started_at: string;
  finished_at?: string | null;
  duration_seconds?: number | null;
  success_count: number;
  duplicate_count: number;
  failed_count: number;
  total_found?: number | null;
  processed_count?: number;
  skipped_count?: number;
  progress_percent?: number | null;
  documents: JobDocumentSummary[];
  failures: JobFailureSummary[];
}

export type JenisKegagalan =
  | 'format_tidak_didukung'
  | 'duplikat'
  | 'ekstraksi_gagal'
  | 'ocr_gagal'
  | 'metadata_tidak_lengkap'
  | 'sumber_tidak_dapat_diakses'
  | 'kesalahan_internal';

export interface DuplicateDocumentInfo {
  id: number;
  title: string;
  regulation_number?: string | null;
}

export interface FailureResponse {
  id: number;
  job_id: number;
  original_filename: string;
  source_url?: string | null;
  failure_type: string;
  reason_code: string;
  message: string;
  is_retryable: boolean;
  quarantine_path?: string | null;
  file_hash?: string | null;
  file_size_bytes?: number | null;
  duplicate_of_document_id?: number | null;
  duplicate_of_document?: DuplicateDocumentInfo | null;
  ingest_options?: Record<string, unknown>;
  follow_up_status: string;
  attempt_count: number;
  last_retry_at?: string | null;
  last_retry_job_id?: number | null;
  resolved_document_id?: number | null;
  handled_by_user_id?: number | null;
  handling_note?: string | null;
  created_at: string;
  updated_at: string;
}

export interface FailureListResponse {
  total: number;
  items: FailureResponse[];
}

export interface IngestFailureQueryParams {
  job_id?: number;
  failure_type?: string;
  /** Satu atau lebih reason_code (dikirim berulang: ?reason_code=a&reason_code=b) */
  reason_code?: string[];
  /** Kegagalan dari sumber ini (via job.source_id atau scan_candidates.failure_id) */
  source_id?: number;
  /**
   * Hanya kegagalan tanpa sumber / unggah manual (Langkah 32). Backend lama MENGABAIKANNYA diam-diam
   * (mengembalikan semua sumber), jadi pakai hanya setelah kapabilitasnya dipastikan. Tidak boleh
   * digabung dengan source_id (422).
   */
  tanpa_sumber?: boolean;
  follow_up_status?: 'belum_ditangani' | 'diproses_ulang' | 'diabaikan' | 'all';
  include_duplicates?: boolean;
  skip?: number;
  limit?: number;
}

export interface FailureStatusUpdateRequest {
  follow_up_status: 'belum_ditangani' | 'diabaikan';
  handling_note?: string | null;
}

export interface FailureRetryRequest {
  category_id?: number | null;
  access_classification?: string | null;
  document_role?: string | null;
}

export interface FailureRetryResponse {
  failure: FailureResponse;
  outcome: string;
  document_id?: number | null;
  job_id: number;
  message: string;
}

export interface FailureBatchRetryRequest {
  failure_ids: number[];
}

export interface BatchRetryResponse {
  results: FailureRetryResponse[];
  success_count: number;
  duplicate_count: number;
  failed_count: number;
  skipped_count: number;
}

/**
 * Mengambil detail satu pekerjaan ingest via GET /api/v1/ingest/jobs/{job_id}
 */
export async function getIngestJobDetail(
  jobId: number,
  signal?: AbortSignal
): Promise<JobDetailResponse> {
  return apiFetch<JobDetailResponse>(`/api/v1/ingest/jobs/${jobId}`, { signal });
}

/**
 * Mengambil antrean kegagalan ingest via GET /api/v1/ingest/failures
 */
export async function getIngestFailures(
  params?: IngestFailureQueryParams,
  signal?: AbortSignal
): Promise<FailureListResponse> {
  const qs = params ? buildQueryString(params as Record<string, unknown>) : '';
  return apiFetch<FailureListResponse>(`/api/v1/ingest/failures${qs}`, { signal });
}

/**
 * Mengambil detail satu kegagalan via GET /api/v1/ingest/failures/{failure_id}
 */
export async function getIngestFailureDetail(
  failureId: number,
  signal?: AbortSignal
): Promise<FailureResponse> {
  return apiFetch<FailureResponse>(`/api/v1/ingest/failures/${failureId}`, { signal });
}

/**
 * Memperbarui status tindak lanjut kegagalan via PATCH /api/v1/ingest/failures/{failure_id}
 */
export async function updateIngestFailureStatus(
  failureId: number,
  body: FailureStatusUpdateRequest,
  signal?: AbortSignal
): Promise<FailureResponse> {
  return apiJson<FailureResponse>('PATCH', `/api/v1/ingest/failures/${failureId}`, body, { signal });
}

/**
 * Memproses ulang (retry) satu kegagalan via POST /api/v1/ingest/failures/{failure_id}/retry
 */
export async function retryIngestFailure(
  failureId: number,
  body?: FailureRetryRequest,
  signal?: AbortSignal
): Promise<FailureRetryResponse> {
  return apiJson<FailureRetryResponse>('POST', `/api/v1/ingest/failures/${failureId}/retry`, body || {}, {
    timeout: 0,
    signal,
  });
}

/**
 * Memproses ulang beberapa kegagalan secara massal via POST /api/v1/ingest/failures/retry
 */
export async function batchRetryIngestFailures(
  body: FailureBatchRetryRequest,
  signal?: AbortSignal
): Promise<BatchRetryResponse> {
  return apiJson<BatchRetryResponse>('POST', '/api/v1/ingest/failures/retry', body, {
    timeout: 0,
    signal,
  });
}

// ============================================================================
// 8. Document Metadata & Status Management API (/api/v1/documents/)
// ============================================================================

/** Hasil PlacementService.place() pada koreksi metadata (routers/documents.py patch_document_metadata) */
export interface PenempatanDokumen {
  /** Tidak dikirim pada placement eksplisit metadata_belum_cukup (Langkah 32) */
  document_id?: number;
  placed: boolean;
  /** "ditempatkan" | "relokasi" | "metadata_belum_cukup" (Langkah 32); nilai lain mungkin muncul */
  reason: string;
  old_path?: string | null;
  new_path?: string | null;
  category_id?: number | null;
  /** Bisa [] bila dokumen tanpa kategori */
  category_path?: string[] | null;
}

/**
 * Respons PATCH metadata: dokumen lengkap + info koreksi. `placement` null bila tidak ada field
 * penempatan yang berubah atau metadata belum cukup untuk ditempatkan.
 */
export type UpdateMetadataResponse = DocumentItem & {
  changed_fields?: string[];
  placement?: PenempatanDokumen | null;
  duplikat?: unknown;
};

/**
 * Memperbarui metadata dokumen via PATCH /api/v1/documents/{id}/metadata
 */
export async function updateDocumentMetadata(
  id: number,
  body: UpdateMetadataIn,
  signal?: AbortSignal
): Promise<UpdateMetadataResponse> {
  return apiJson<UpdateMetadataResponse>('PATCH', `/api/v1/documents/${id}/metadata`, body, { signal });
}

/**
 * Memperbarui status keberlakuan dokumen via PUT /api/v1/documents/{id}/status
 */
export async function updateDocumentStatus(
  id: number,
  body: UpdateDocumentStatusIn,
  signal?: AbortSignal
): Promise<UpdateDocumentStatusResponse> {
  return apiJson<UpdateDocumentStatusResponse>('PUT', `/api/v1/documents/${id}/status`, body, { signal });
}



