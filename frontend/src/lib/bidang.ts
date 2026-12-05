/**
 * Kode bidang / sektor baku (KONTRAK-API-FASE1 §12.14, issue #275).
 *
 * Backend menyimpan `bidang` dokumen sebagai salah satu kode di bawah. Nilai yang tidak dikenali
 * (mis. `BMKS` atau label lama yang belum dinormalkan) disimpan apa adanya, jadi tampilan harus
 * tetap menampilkannya tanpa diubah.
 */
export interface BidangBaku {
  kode: string;
  label: string;
}

export const BIDANG_BAKU: readonly BidangBaku[] = [
  { kode: 'perbankan', label: 'Perbankan' },
  { kode: 'pasar-modal', label: 'Pasar Modal, Derivatif & Bursa Karbon' },
  { kode: 'iknb', label: 'Industri Keuangan Non-Bank' },
  { kode: 'perlindungan-konsumen', label: 'Perilaku Usaha & Pelindungan Konsumen' },
  { kode: 'teknologi-informasi', label: 'Teknologi Informasi & Inovasi Keuangan Digital' },
  { kode: 'apu-ppt', label: 'APU-PPT' },
  { kode: 'tata-kelola', label: 'Tata Kelola & Manajemen Risiko' },
  { kode: 'kelembagaan', label: 'Kelembagaan OJK' },
];

const LABEL_PER_KODE = new Map(BIDANG_BAKU.map((b) => [b.kode, b.label]));

/** Kode baku untuk nilai yang sudah berupa kode (tanpa membedakan huruf besar/kecil); selain itu null */
export function kodeBidangBaku(nilai: string | null | undefined): string | null {
  const kunci = (nilai ?? '').trim().toLowerCase();
  return LABEL_PER_KODE.has(kunci) ? kunci : null;
}

/**
 * Label UI untuk nilai `bidang`. Kode baku dipetakan ke labelnya; nilai lain ditampilkan apa adanya
 * (dirapikan spasinya). Kosong → `kosong` (default '-').
 */
export function labelBidang(nilai: string | null | undefined, kosong = '-'): string {
  const teks = (nilai ?? '').trim();
  if (!teks) return kosong;
  const kode = kodeBidangBaku(teks);
  return kode ? (LABEL_PER_KODE.get(kode) as string) : teks;
}

/**
 * Kode baku dari kode atau label UI (mis. parameter `?topik=` dari tautan lama).
 * Mengembalikan null bila nilai tidak dikenali.
 */
export function cariKodeBidang(nilai: string | null | undefined): string | null {
  const kode = kodeBidangBaku(nilai);
  if (kode) return kode;
  const kunci = (nilai ?? '').trim().toLowerCase();
  const cocok = BIDANG_BAKU.find((b) => b.label.toLowerCase() === kunci);
  return cocok ? cocok.kode : null;
}
