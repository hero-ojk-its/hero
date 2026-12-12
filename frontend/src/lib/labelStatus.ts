/**
 * Sumber kebenaran tunggal label & warna status keberlakuan di seluruh frontend
 * (Knowledge Base, detail dokumen, modal ubah status, kandidat pindai, Dashboard),
 * serta label jenis & alasan kegagalan ingest.
 * Nilai enum mengikuti backend (components['schemas']['StatusKeberlakuan']).
 * Komponen membandingkan NILAI ENUM, bukan teks label.
 */

import type { components } from './openapi';

export type StatusKeberlakuan = components['schemas']['StatusKeberlakuan'];

/** Urutan tampilan pada filter dan pilihan status */
export const STATUS_KEBERLAKUAN_OPSI: readonly StatusKeberlakuan[] = [
  'berlaku',
  'belum_berlaku',
  'diubah',
  'dicabut',
  'tidak_diketahui',
];

/** Label "Belum berlaku" sesuai backend/docs/reports/step26-report.md §9 */
export const STATUS_KEBERLAKUAN_LABELS: Record<StatusKeberlakuan, string> = {
  berlaku: 'Berlaku',
  belum_berlaku: 'Belum berlaku',
  diubah: 'Diubah',
  dicabut: 'Dicabut',
  tidak_diketahui: 'Tidak diketahui',
};

export interface GayaStatusKeberlakuan {
  /** Badge/pil: latar, teks, garis */
  badge: string;
  /** Titik warna kecil */
  titik: string;
  /** Pilihan radio terpilih pada modal ubah status */
  pilihan: string;
}

const GAYA_NETRAL: GayaStatusKeberlakuan = {
  badge: 'bg-gray-100 text-gray-600 border-gray-200',
  titik: 'bg-gray-400',
  pilihan: 'border-gray-400 bg-gray-50 text-gray-900',
};

const GAYA_STATUS: Record<StatusKeberlakuan, GayaStatusKeberlakuan> = {
  berlaku: {
    badge: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    titik: 'bg-emerald-500',
    pilihan: 'border-emerald-500 bg-emerald-50/40 text-emerald-900',
  },
  // Biru: berbeda dari berlaku (hijau), diubah (amber), dan dicabut (merah)
  belum_berlaku: {
    badge: 'bg-blue-50 text-blue-700 border-blue-200',
    titik: 'bg-blue-500',
    pilihan: 'border-blue-500 bg-blue-50/40 text-blue-900',
  },
  diubah: {
    badge: 'bg-amber-50 text-amber-700 border-amber-200',
    titik: 'bg-amber-500',
    pilihan: 'border-amber-500 bg-amber-50/40 text-amber-900',
  },
  dicabut: {
    badge: 'bg-rose-50 text-rose-700 border-rose-200',
    titik: 'bg-rose-500',
    pilihan: 'border-rose-500 bg-rose-50/40 text-rose-900',
  },
  tidak_diketahui: GAYA_NETRAL,
};

export function isStatusKeberlakuan(nilai: unknown): nilai is StatusKeberlakuan {
  return typeof nilai === 'string' && (STATUS_KEBERLAKUAN_OPSI as readonly string[]).includes(nilai);
}

/**
 * Ubah nilai enum, label tampilan ("Tidak diketahui"), atau label lama ("Aktif" pada data
 * contoh / URL lama) menjadi nilai enum. null bila tidak dikenali.
 */
export function normalisasiStatusKeberlakuan(nilai: unknown): StatusKeberlakuan | null {
  if (typeof nilai !== 'string') return null;
  const kunci = nilai.trim().toLowerCase().replace(/[\s-]+/g, '_');
  if (kunci === 'aktif') return 'berlaku';
  return isStatusKeberlakuan(kunci) ? kunci : null;
}

/** Kode tak dikenal dibuat terbaca: "status_aneh_baru" -> "Status aneh baru"; kosong -> "Tidak diketahui" */
export function formatKodeTakDikenal(kode: unknown): string {
  if (typeof kode !== 'string' || kode.trim() === '') return 'Tidak diketahui';
  const teks = kode.trim().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ').toLowerCase();
  return teks.charAt(0).toUpperCase() + teks.slice(1);
}

export function labelStatusKeberlakuan(nilai: unknown): string {
  const status = normalisasiStatusKeberlakuan(nilai);
  return status ? STATUS_KEBERLAKUAN_LABELS[status] : formatKodeTakDikenal(nilai);
}

/** Gaya berdasarkan nilai enum; nilai tak dikenal memakai gaya netral */
export function gayaStatusKeberlakuan(nilai: unknown): GayaStatusKeberlakuan {
  const status = normalisasiStatusKeberlakuan(nilai);
  if (status) return GAYA_STATUS[status];
  // Nilai turunan lapisan data, mis. "dicabut_sebagian": diwarnai seperti status terdekat
  if (typeof nilai === 'string' && /cabut/i.test(nilai)) return GAYA_STATUS.dicabut;
  return GAYA_NETRAL;
}

// ============================================================================
// Relasi antarperaturan (Riwayat & Relasi, rujukan draf pada Harmonisasi)
// ============================================================================

/** Hubungan draf terhadap peraturan yang disebutnya (pipeline harmonisasi/refs.py) */
const RELASI_DRAF_LABELS: Record<string, string> = {
  dirujuk: 'Dirujuk draf',
  diubah: 'Diubah oleh draf',
  dicabut: 'Dicabut oleh draf',
  dicabut_sebagian: 'Dicabut sebagian oleh draf',
};

export function labelRelasiDraf(relasi: unknown): string {
  if (typeof relasi !== 'string' || relasi.trim() === '') return '';
  return RELASI_DRAF_LABELS[relasi.trim().toLowerCase()] ?? formatKodeTakDikenal(relasi);
}

/**
 * Kunci relasi mentah "JENIS|NOMOR|TAHUN" (mis. "SEBI|9/31/DPNP|2007") menjadi teks rapi
 * "SEBI 9/31/DPNP Tahun 2007". Teks tanpa "|" dikembalikan apa adanya.
 */
export function formatKunciRelasi(kunci: unknown): string {
  if (typeof kunci !== 'string') return '';
  if (!kunci.includes('|')) return kunci.trim();
  const [jenis = '', nomor = '', tahun = ''] = kunci.split('|').map((b) => b.trim());
  const dasar = [jenis, nomor].filter(Boolean).join(' ');
  const perluTahun = tahun !== '' && !nomor.includes(tahun);
  return perluTahun ? `${dasar} Tahun ${tahun}`.trim() : dasar;
}

/**
 * Buang rincian teknis dari keterangan backend sebelum ditampilkan ke pengguna:
 * kurung berisi endpoint ("(POST /internal/relations)") atau nama field ("(status_source = relasi)").
 */
export function tanpaRincianTeknis(teks: unknown): string {
  if (typeof teks !== 'string') return '';
  return teks
    .replace(/\s*\([^)]*(?:(?:GET|POST|PUT|PATCH|DELETE)\s+\/|\/api\/|\/internal\/|\w+_\w+\s*=)[^)]*\)/g, '')
    .replace(/\s+([.;,])/g, '$1')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export function kelasBadgeStatusKeberlakuan(nilai: unknown): string {
  return gayaStatusKeberlakuan(nilai).badge;
}

// ============================================================================
// Kegagalan ingest: failure_type (enum JenisKegagalan) & reason_code (teks bebas)
// ============================================================================

/** Label failure_type (enum JenisKegagalan di backend) */
export const JENIS_KEGAGALAN_LABELS: Record<string, string> = {
  format_tidak_didukung: 'Format Tidak Didukung',
  duplikat: 'Duplikat',
  ekstraksi_gagal: 'Ekstraksi Gagal',
  ocr_gagal: 'OCR Gagal',
  metadata_tidak_lengkap: 'Metadata Tidak Lengkap',
  sumber_tidak_dapat_diakses: 'Sumber Tidak Dapat Diakses',
  kesalahan_internal: 'Kesalahan Internal',
};

/**
 * Label reason_code yang tidak bernama sama dengan failure_type. Sumber: file_validation.py
 * (FileRejectCode), failure_service.py (REASON_CODE_MAP), routers/internal.py (ekstraksi),
 * step26-report.md §9. reason_code lain yang sama dengan failure_type memakai label di atas.
 */
const ALASAN_GAGAL_LABELS: Record<string, string> = {
  pdf_rusak: 'PDF rusak / tidak bisa dibuka',
  pdf_terenkripsi: 'PDF terkunci kata sandi',
  pdf_tidak_aman: 'PDF tidak aman',
  bukan_dokumen_regulasi: 'Bukan dokumen peraturan',
  teks_kosong: 'Teks tidak terbaca',
  teks_kosong_ocr: 'OCR tidak menghasilkan teks',
  berkas_kosong: 'Berkas kosong',
  ukuran_melebihi_batas: 'Ukuran melebihi batas',
  kategori_tidak_ditemukan: 'Kategori tidak ditemukan',
  simpan_ekstraksi_gagal: 'Gagal menyimpan hasil ekstraksi',
  penempatan_gagal: 'Gagal menempatkan berkas',
};

export function labelJenisKegagalan(jenis: unknown): string {
  if (typeof jenis !== 'string' || jenis.trim() === '') return '-';
  return JENIS_KEGAGALAN_LABELS[jenis.trim()] ?? formatKodeTakDikenal(jenis);
}

/**
 * Kode peringatan isi berkas dari validasi isi unggahan manual (KONTRAK-API-FASE1 §6.1):
 * - `peringatan.kode` pada hasil unggah berkas yang tetap sukses (mis. `teks_tidak_terbaca`)
 * - `peringatan_isi` pada pratinjau `/extract-metadata`
 */
export type KodePeringatanIsi = 'bukan_dokumen_regulasi' | 'teks_tidak_terbaca';

const PERINGATAN_ISI_LABELS: Record<KodePeringatanIsi, string> = {
  bukan_dokumen_regulasi: 'Bukan dokumen peraturan',
  teks_tidak_terbaca: 'Teks tidak terbaca',
};

export function isKodePeringatanIsi(kode: unknown): kode is KodePeringatanIsi {
  return typeof kode === 'string' && Object.prototype.hasOwnProperty.call(PERINGATAN_ISI_LABELS, kode);
}

/** Label peringatan isi; kode baru yang belum dikenal tetap dibuat terbaca */
export function labelPeringatanIsi(kode: unknown): string {
  if (typeof kode !== 'string' || kode.trim() === '') return 'Peringatan';
  const k = kode.trim();
  return isKodePeringatanIsi(k) ? PERINGATAN_ISI_LABELS[k] : formatKodeTakDikenal(k);
}

/** Label reason_code; kode tak dikenal (mis. kode baru dari worker) dibuat terbaca, tidak tampil mentah */
export function labelAlasanGagal(kode: unknown): string {
  if (typeof kode !== 'string' || kode.trim() === '') return 'Tidak diketahui';
  const k = kode.trim();
  return ALASAN_GAGAL_LABELS[k] ?? JENIS_KEGAGALAN_LABELS[k] ?? formatKodeTakDikenal(k);
}

/**
 * Teks untuk baris "Alasan: …" di samping badge failure_type, atau null bila reason_code kosong
 * atau labelnya sama dengan label failure_type (agar tidak tampil ganda).
 */
export function alasanTambahanGagal(failureType: unknown, reasonCode: unknown): string | null {
  if (typeof reasonCode !== 'string' || reasonCode.trim() === '') return null;
  const alasan = labelAlasanGagal(reasonCode);
  return alasan.toLowerCase() === labelJenisKegagalan(failureType).toLowerCase() ? null : alasan;
}

// ============================================================================
// Penempatan dokumen setelah koreksi metadata (PATCH /documents/{id}/metadata.placement)
// ============================================================================

/** Field yang memicu penempatan ulang di backend (placement_fields di routers/documents.py) */
export const FIELD_PENEMPATAN_DOKUMEN: readonly string[] = [
  'title', 'regulation_number', 'regulation_type', 'release_date', 'regulation_year', 'category_id', 'document_role', 'bidang',
];

const PENEMPATAN_DOKUMEN_LABELS: Record<string, string> = {
  ditempatkan: 'Ditempatkan di',
  relokasi: 'Dipindah ke',
};

/** placement null + field penempatan berubah + dokumen tetap tanpa kategori */
export const KETERANGAN_BELUM_BERKATEGORI = 'Dokumen belum berkategori sampai metadata dilengkapi.';

/** placement.placed false (metadata_belum_cukup) tetapi dokumen tetap berkategori dan berkas belum di folder KB */
export const KETERANGAN_BERKAS_BELUM_DITEMPATKAN = 'Berkas belum ditempatkan di folder KB karena metadata belum lengkap.';

/** "Ditempatkan di POJK / 2023"; kode tak dikenal dibuat terbaca, tidak tampil mentah */
export function labelPenempatanDokumen(reason: unknown, jalur: string | null): string {
  const kode = typeof reason === 'string' ? reason.trim() : '';
  const awalan = PENEMPATAN_DOKUMEN_LABELS[kode];
  if (awalan) return jalur ? `${awalan} ${jalur}` : `${awalan} folder KB`;
  // Dipanggil hanya bila dokumen tetap berkategori; kasus tanpa kategori memakai KETERANGAN_BELUM_BERKATEGORI
  if (kode === 'metadata_belum_cukup') return KETERANGAN_BERKAS_BELUM_DITEMPATKAN;
  const label = formatKodeTakDikenal(kode);
  return jalur ? `${label} · ${jalur}` : label;
}

// ============================================================================
// Penempatan dokumen saat kategori diubah nama / dipindah (PATCH /categories/{id}.dokumen_gagal[].alasan)
// ============================================================================

/**
 * Sumber: placement_service.PlacementResult.reason & category_service.update. "metadata_belum_cukup"
 * bukan galat: dokumen tetap di kategorinya, hanya berkasnya belum dipindah ke folder KB.
 */
export interface AlasanPenempatan {
  /** Kunci pengelompokan */
  kode: 'metadata_belum_cukup' | 'gagal';
  jenis: 'info' | 'gagal';
  label: string;
  keterangan: string;
  /** Pesan dari backend tanpa awalan "gagal:"; null bila tidak ada */
  pesan: string | null;
}

const PESAN_PENEMPATAN_MAKS = 200;

export function alasanPenempatan(alasan: unknown): AlasanPenempatan {
  const teks = typeof alasan === 'string' ? alasan.trim() : '';
  if (teks === 'metadata_belum_cukup') {
    return {
      kode: 'metadata_belum_cukup',
      jenis: 'info',
      label: 'Metadata belum lengkap',
      keterangan: 'Tetap di kategori ini; berkas belum ditempatkan di folder KB karena metadata belum lengkap.',
      pesan: null,
    };
  }
  // "gagal: <exception>", "gagal_penempatan", atau teks exception mentah
  const bersih = teks.replace(/^gagal(_penempatan)?\s*:?\s*/i, '').trim();
  return {
    kode: 'gagal',
    jenis: 'gagal',
    label: 'Gagal memindahkan berkas',
    keterangan: 'Kategori sudah diperbarui, tetapi berkas dokumen ini belum berhasil dipindahkan ke folder baru.',
    pesan: bersih === '' ? null : bersih.length > PESAN_PENEMPATAN_MAKS ? `${bersih.slice(0, PESAN_PENEMPATAN_MAKS)}…` : bersih,
  };
}
