import type { components } from '../../lib/openapi';

export type Izin = components['schemas']['Izin'];
export type ItemIzin = components['schemas']['IzinKatalogItem'];

/** null = ikut bawaan peran; daftar (termasuk kosong) = izin khusus akun */
export type IzinKhusus = string[] | null;

export const KODE_KELOLA_PENGGUNA = 'PENGGUNA_KELOLA';

export const daftarSama = (a: readonly string[], b: readonly string[]): boolean => {
  const sa = new Set(a);
  const sb = new Set(b);
  return sa.size === sb.size && [...sa].every((k) => sb.has(k));
};

export const izinKhususSama = (a: IzinKhusus, b: IzinKhusus): boolean =>
  a === null || b === null ? a === b : daftarSama(a, b);

/** Mengelompokkan izin sesuai urutan katalog dari backend. */
export function kelompokkanIzin(katalog: ItemIzin[]): { kelompok: string; izin: ItemIzin[] }[] {
  const hasil = new Map<string, ItemIzin[]>();
  for (const item of katalog) hasil.set(item.kelompok, [...(hasil.get(item.kelompok) ?? []), item]);
  return [...hasil].map(([kelompok, izin]) => ({ kelompok, izin }));
}

/**
 * Mencentang atau melepas satu izin. Izin prasyarat (`butuh`) ikut dicentang,
 * dan izin yang bergantung pada izin yang dilepas ikut dilepas.
 */
export function ubahCentang(katalog: ItemIzin[], terpilih: readonly string[], kode: string): string[] {
  const hasil = new Set(terpilih);
  const antre = [kode];
  const lepas = hasil.has(kode);
  while (antre.length > 0) {
    const k = antre.pop() as string;
    if (lepas) {
      hasil.delete(k);
      antre.push(...katalog.filter((i) => hasil.has(i.kode) && i.butuh.includes(k)).map((i) => i.kode));
    } else {
      hasil.add(k);
      antre.push(...(katalog.find((i) => i.kode === k)?.butuh ?? []).filter((b) => !hasil.has(b)));
    }
  }
  return [...hasil];
}
