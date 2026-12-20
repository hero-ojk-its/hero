/**
 * Hak akses halaman di frontend, mengikuti izin efektif akun dari GET /auth/me.
 * Hanya untuk tampilan (menu, halaman awal, tab): penjaga akses yang sebenarnya tetap backend.
 * Kode izin yang dibutuhkan disamakan dengan dependensi perlu_izin di router backend.
 */
import { createContext, useContext } from 'react';

/** null = tanpa batasan tampilan (login nonaktif di server, atau profil tidak terbaca) */
export type DaftarIzin = readonly string[] | null;

export const IzinContext = createContext<DaftarIzin>(null);

export const useIzin = (): DaftarIzin => useContext(IzinContext);

/** Benar bila akun punya minimal satu izin dari `butuh` (selalu benar bila tanpa batasan). */
export function punyaSalahSatuIzin(izin: DaftarIzin, butuh: readonly string[]): boolean {
  return izin === null || butuh.some((kode) => izin.includes(kode));
}

export type TabIngest = 'scraping' | 'sync' | 'upload' | 'riwayat';

export const IZIN_TAB_INGEST: Record<TabIngest, readonly string[]> = {
  scraping: ['SUMBER_KELOLA'],
  sync: ['SUMBER_KELOLA'],
  upload: ['DOKUMEN_UNGGAH'],
  // Riwayat unggah butuh KB_BACA, daftar kegagalan butuh KEGAGALAN_KELOLA
  riwayat: ['KB_BACA', 'KEGAGALAN_KELOLA'],
};

interface AturanHalaman {
  path: string;
  label: string;
  butuh: readonly string[];
  /** true: hanya path persis (Dashboard di "/") */
  persis?: boolean;
}

/** Urutan = urutan pilihan halaman awal bila Dashboard tidak boleh dibuka. */
export const ATURAN_HALAMAN: readonly AturanHalaman[] = [
  { path: '/', label: 'Dashboard', butuh: ['KB_BACA'], persis: true },
  { path: '/knowledge', label: 'Knowledge Base', butuh: ['KB_BACA'] },
  { path: '/ingest', label: 'Ingest Dokumen', butuh: [...new Set(Object.values(IZIN_TAB_INGEST).flat())] },
  { path: '/analisa', label: 'Analisa Regulasi', butuh: ['ANALISA_JALANKAN'] },
  { path: '/settings', label: 'User Management', butuh: ['PENGGUNA_KELOLA'] },
  { path: '/audit-logs', label: 'Audit Log', butuh: ['AUDIT_BACA'] },
  { path: '/audit-log', label: 'Audit Log', butuh: ['AUDIT_BACA'] },
];

export function aturanUntukPath(pathname: string): AturanHalaman | null {
  return (
    ATURAN_HALAMAN.find((a) =>
      a.persis ? pathname === a.path : pathname === a.path || pathname.startsWith(`${a.path}/`)
    ) ?? null
  );
}

export function bolehBukaPath(izin: DaftarIzin, pathname: string): boolean {
  const aturan = aturanUntukPath(pathname);
  return aturan === null || punyaSalahSatuIzin(izin, aturan.butuh);
}

/** Halaman pertama yang boleh dibuka akun ini; null bila tidak ada sama sekali. */
export function halamanAwal(izin: DaftarIzin): AturanHalaman | null {
  return ATURAN_HALAMAN.find((a) => punyaSalahSatuIzin(izin, a.butuh)) ?? null;
}
