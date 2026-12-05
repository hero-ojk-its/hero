import { BIDANG_BAKU } from '../lib/bidang';

interface BidangOptionsProps {
  /** Nilai `bidang` yang sedang terpilih (kode baku, nilai lama, atau kosong) */
  nilai: string;
  /** Teks opsi kosong */
  placeholder: string;
}

/**
 * Opsi `<select>` bidang / sektor: nilai = kode baku, teks = label UI (KONTRAK §12.14).
 * Nilai tersimpan yang bukan kode baku (data lama, mis. `BMKS`) tetap muncul sebagai opsi
 * agar tidak hilang diam-diam saat formulir dibuka.
 */
export function BidangOptions({ nilai, placeholder }: BidangOptionsProps) {
  // Dibandingkan persis: "Perbankan" (label lama) bukan nilai opsi "perbankan", jadi tetap ditampilkan
  const nilaiLain = nilai.trim() !== '' && !BIDANG_BAKU.some((b) => b.kode === nilai) ? nilai : null;

  return (
    <>
      <option value="">{placeholder}</option>
      {BIDANG_BAKU.map((b) => (
        <option key={b.kode} value={b.kode}>
          {b.label}
        </option>
      ))}
      {nilaiLain !== null && <option value={nilaiLain}>{nilaiLain} (nilai lama)</option>}
    </>
  );
}
