import type { components } from '../../lib/openapi';

export type Peran = components['schemas']['PeranPengguna'];

export const OPSI_PERAN: { value: Peran; label: string; keterangan: string }[] = [
  { value: 'analis', label: 'Analis Regulasi', keterangan: 'Menganalisa rancangan dan menyusun tanggapan.' },
  { value: 'admin_kb', label: 'Admin Knowledge Base', keterangan: 'Mengelola dokumen dan status regulasi di KB.' },
  { value: 'admin_sistem', label: 'Admin Sistem', keterangan: 'Mengelola pengguna, peran, dan audit log.' },
  { value: 'pilot_user', label: 'Pilot User', keterangan: 'Meninjau draft tanggapan.' },
];

export const labelPeran = (role: string): string =>
  OPSI_PERAN.find((o) => o.value === role)?.label ?? role;
