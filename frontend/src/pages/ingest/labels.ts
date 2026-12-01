/**
 * Pemetaan label tunggal bahasa Indonesia untuk seluruh enum backend HERO.
 * Berdasarkan KONTRAK-API-FASE1.md §11.
 */

import type { components } from '../../lib/openapi';
import { ApiError } from '../../lib/api';

export type JenisJobIngest = components['schemas']['JenisJobIngest'];

export const MATCH_STATUS_LABELS: Record<string, string> = {
  baru: 'Baru',
  sudah_ada: 'Sudah Ada',
  mungkin_ada: 'Mungkin Ada',
};

// Status keberlakuan: sumber kebenaran di lib/labelStatus.ts (di-re-export agar import lama tetap jalan)
export {
  STATUS_KEBERLAKUAN_LABELS,
  labelStatusKeberlakuan as getStatusKeberlakuanLabel,
  kelasBadgeStatusKeberlakuan as getStatusKeberlakuanBadgeClass,
} from '../../lib/labelStatus';

export const DOC_KIND_LABELS: Record<string, string> = {
  utama: 'Peraturan Utama',
  lampiran: 'Lampiran',
  perubahan: 'Peraturan Perubahan',
  pencabutan: 'Peraturan Pencabutan',
};

export const STATUS_PINDAI_LABELS: Record<string, string> = {
  antrian: 'Dalam Antrian',
  memindai: 'Sedang Memindai',
  siap_dipilih: 'Siap Dipilih',
  menarik: 'Sedang Menarik',
  selesai: 'Selesai',
  gagal: 'Gagal',
  dibatalkan: 'Dibatalkan',
};

export const STATUS_JOB_INGEST_LABELS: Record<string, string> = {
  antrian: 'Antrian',
  berjalan: 'Berjalan',
  selesai: 'Selesai',
  gagal: 'Gagal',
};

// Jenis & alasan kegagalan: sumber kebenaran di lib/labelStatus.ts
export {
  JENIS_KEGAGALAN_LABELS,
  labelJenisKegagalan as getJenisKegagalanLabel,
  labelAlasanGagal,
  alasanTambahanGagal,
} from '../../lib/labelStatus';

export const JENIS_SUMBER_LABELS: Record<string, string> = {
  situs_web: 'Situs Web',
  folder_lokal: 'Folder Lokal',
  onedrive_public: 'OneDrive Publik',
};

export const KLASIFIKASI_AKSES_LABELS: Record<string, string> = {
  publik: 'Publik',
  non_publik: 'Non-Publik',
};

export const PERAN_DOKUMEN_LABELS: Record<string, string> = {
  corpus_eksisting: 'Corpus Eksisting',
  draft_kajian: 'Draft Kajian',
};

export const TUJUAN_TARIK_LABELS: Record<string, string> = {
  knowledge_base: 'Knowledge Base',
  unduh_folder: 'Unduh Folder (ZIP)',
};

export const HASIL_TARIK_LABELS: Record<string, string> = {
  berhasil: 'Berhasil',
  duplikat: 'Duplikat',
  gagal: 'Gagal',
  diunduh: 'Diunduh',
};

/**
 * Format label match_status dengan fallback aman.
 */
export function getMatchStatusLabel(status: string | null | undefined): string {
  if (!status) return '-';
  return MATCH_STATUS_LABELS[status] || status;
}

/**
 * Format label doc_kind dengan fallback aman.
 */
export function getDocKindLabel(kind: string | null | undefined): string {
  if (!kind) return 'Peraturan Utama';
  return DOC_KIND_LABELS[kind] || kind;
}

/**
 * Format label status pemindaian.
 */
export function getStatusPindaiLabel(status: string | null | undefined): string {
  if (!status) return '-';
  return STATUS_PINDAI_LABELS[status] || status;
}

/**
 * Helper kelas warna badge match_status.
 */
export function getMatchStatusBadgeClass(status: string | null | undefined): string {
  switch (status) {
    case 'baru':
      return 'bg-blue-50 text-blue-700 border-blue-200';
    case 'sudah_ada':
      return 'bg-gray-100 text-gray-600 border-gray-200';
    case 'mungkin_ada':
      return 'bg-amber-50 text-amber-700 border-amber-200';
    default:
      return 'bg-gray-50 text-gray-600 border-gray-200';
  }
}

export const FOLLOW_UP_STATUS_LABELS: Record<string, string> = {
  belum_ditangani: 'Belum Ditangani',
  diproses_ulang: 'Diproses Ulang',
  diabaikan: 'Diabaikan',
};

export const JENIS_JOB_INGEST_LABELS: Record<JenisJobIngest, string> = {
  scraping: 'Scraping / Pindai Situs',
  unggah_manual: 'Unggah Manual',
  sinkron_folder: 'Sinkronisasi Folder',
};

export function getJenisJobIngestLabel(type: string | null | undefined): string {
  if (!type) return '-';
  return (JENIS_JOB_INGEST_LABELS as Record<string, string>)[type] || type;
}

export function getFollowUpStatusLabel(status: string | null | undefined): string {
  if (!status) return 'Belum Ditangani';
  return FOLLOW_UP_STATUS_LABELS[status] || status;
}

export function getFollowUpStatusBadgeClass(status: string | null | undefined): string {
  switch (status) {
    case 'belum_ditangani':
      return 'bg-amber-50 text-amber-800 border-amber-300 font-medium';
    case 'diproses_ulang':
      return 'bg-blue-50 text-blue-800 border-blue-300 font-medium';
    case 'diabaikan':
      return 'bg-gray-100 text-gray-600 border-gray-300 font-normal';
    default:
      return 'bg-gray-100 text-gray-700 border-gray-200';
  }
}

export function getJobStatusBadgeClass(status: string | null | undefined): string {
  switch (status) {
    case 'selesai':
      return 'bg-emerald-50 text-emerald-700 border-emerald-300';
    case 'gagal':
      return 'bg-rose-50 text-rose-700 border-rose-300';
    case 'berjalan':
      return 'bg-blue-50 text-blue-700 border-blue-300 animate-pulse';
    case 'antrian':
      return 'bg-amber-50 text-amber-700 border-amber-300';
    default:
      return 'bg-gray-100 text-gray-700 border-gray-300';
  }
}

/**
 * Memetakan error API ingest/scraping menjadi pesan bahasa Indonesia yang mudah dipahami
 * (menangani HTTP 400/401/403/404/409/422/5xx serta galat jaringan/timeout tanpa stack trace).
 */
export function formatIngestApiError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.status === 401) {
      const msg = err.message.trim().toLowerCase();
      if (!msg || msg === 'unauthorized' || msg === 'not authenticated' || msg.startsWith('api error')) {
        return 'Sesi autentikasi berakhir atau belum masuk. Silakan login kembali.';
      }
      return err.message;
    }
    if (err.status === 403) {
      return err.message && !err.message.startsWith('API Error')
        ? err.message
        : 'Anda tidak memiliki izin untuk melakukan tindakan ini.';
    }
    if (err.status >= 500) {
      const msg = err.message.trim().toLowerCase();
      if (!msg || msg === 'internal server error' || msg.startsWith('galat http') || msg.startsWith('api error')) {
        return `Terjadi gangguan pada peladen backend (HTTP ${err.status}). Silakan coba kembali beberapa saat lagi.`;
      }
      return err.message;
    }
    if (err.message && err.message.trim() !== '') {
      return err.message;
    }
  }
  if (err instanceof Error && err.message.trim() !== '') {
    return err.message;
  }
  return fallback;
}
