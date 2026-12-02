import { AlertTriangle } from 'lucide-react';
import { labelPeringatanIsi } from '../lib/labelStatus';

/**
 * Peringatan kuning untuk hasil validasi isi berkas unggahan (KONTRAK-API-FASE1 §6.1).
 *
 * - `konteks="pratinjau"`: dari `peringatan_isi` pada `/extract-metadata`, ditampilkan sebelum unggah.
 * - `konteks="hasil"`: dari `peringatan` pada hasil unggah berkas yang tetap sukses.
 */
export interface PeringatanIsiAlertProps {
  kode: string;
  /** Pesan dari backend (hasil unggah); bila kosong dipakai pesan bawaan per kode */
  pesan?: string | null;
  konteks: 'pratinjau' | 'hasil';
  /** Tampilan ringkas untuk sel tabel */
  ringkas?: boolean;
  className?: string;
  testId?: string;
}

const PESAN_PRATINJAU: Record<string, string> = {
  bukan_dokumen_regulasi:
    'Berkas ini tidak terlihat seperti dokumen peraturan atau Catatan/Nota Dinas (tidak ditemukan penanda seperti jenis dan nomor peraturan, Pasal, atau BAB). Jika tetap diunggah, sistem akan menolaknya. Periksa kembali berkas yang dipilih.',
  teks_tidak_terbaca:
    'Teks berkas tidak terbaca (kemungkinan hasil pindaian). Berkas tetap dapat diunggah, tetapi metadata dan analisa mungkin tidak lengkap.',
};

const PESAN_HASIL: Record<string, string> = {
  teks_tidak_terbaca:
    'Teks berkas tidak terbaca (kemungkinan hasil pindaian). Metadata dan analisa mungkin tidak lengkap.',
};

export function PeringatanIsiAlert({
  kode,
  pesan,
  konteks,
  ringkas = false,
  className = '',
  testId,
}: PeringatanIsiAlertProps) {
  const teks =
    pesan?.trim() ||
    (konteks === 'pratinjau' ? PESAN_PRATINJAU[kode] : PESAN_HASIL[kode]) ||
    'Periksa kembali isi berkas yang dipilih.';

  if (ringkas) {
    return (
      <div
        role="status"
        data-testid={testId}
        data-kode={kode}
        className={`flex items-start gap-1.5 text-amber-800 ${className}`}
      >
        <AlertTriangle size={13} className="text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
        <span className="leading-relaxed">
          <span className="font-semibold">{labelPeringatanIsi(kode)}:</span> {teks}
        </span>
      </div>
    );
  }

  return (
    <div
      role="status"
      data-testid={testId}
      data-kode={kode}
      className={`p-3 rounded-lg border bg-amber-50 border-amber-200 text-amber-900 text-xs flex items-start gap-2 ${className}`}
    >
      <AlertTriangle size={15} className="text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
      <div className="space-y-0.5 min-w-0">
        <span className="font-semibold block">{labelPeringatanIsi(kode)}</span>
        <span className="leading-relaxed block">{teks}</span>
      </div>
    </div>
  );
}
