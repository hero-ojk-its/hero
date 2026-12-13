import { useState } from 'react';
import { AlertCircle, ChevronDown, KeyRound, Loader2, RotateCcw } from 'lucide-react';
import type { KatalogIzin } from '../../lib/adminApi';
import {
  KODE_KELOLA_PENGGUNA,
  daftarSama,
  kelompokkanIzin,
  ubahCentang,
  type IzinKhusus,
} from './izinPengguna';
import { labelPeran, type Peran } from './peranPengguna';

interface Props {
  /** null = belum termuat */
  katalog: KatalogIzin | null;
  galatKatalog: string | null;
  onMuatUlang: () => void;
  peran: Peran;
  izinKhusus: IzinKhusus;
  onUbah: (izin: IzinKhusus) => void;
  akunSendiri: boolean;
  nonaktif: boolean;
}

export default function HakAksesPengguna({
  katalog, galatKatalog, onMuatUlang, peran, izinKhusus, onUbah, akunSendiri, nonaktif,
}: Props) {
  const [terbuka, setTerbuka] = useState(false);

  if (galatKatalog) {
    return (
      <div className="flex items-start justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        <span className="flex items-start gap-2">
          <AlertCircle size={15} className="mt-px shrink-0 text-amber-600" aria-hidden="true" />
          <span>Daftar hak akses belum bisa dimuat. Data lain tetap bisa disimpan. {galatKatalog}</span>
        </span>
        <button type="button" onClick={onMuatUlang} className="shrink-0 font-semibold underline cursor-pointer">
          Coba lagi
        </button>
      </div>
    );
  }
  if (!katalog) {
    return (
      <p className="flex items-center gap-2 rounded-lg border border-gray-200 p-3 text-xs text-gray-500">
        <Loader2 size={14} className="animate-spin" aria-hidden="true" />
        Memuat hak akses…
      </p>
    );
  }

  const bawaan = katalog.bawaan_peran[peran] ?? [];
  const terpilih = izinKhusus ?? bawaan;
  const labelIzin = (kode: string) => katalog.izin.find((i) => i.kode === kode)?.label ?? kode;

  const klik = (kode: string) => {
    const hasil = ubahCentang(katalog.izin, terpilih, kode);
    onUbah(daftarSama(hasil, bawaan) ? null : hasil);
  };

  return (
    <div className="rounded-lg border border-gray-200">
      <button
        type="button"
        onClick={() => setTerbuka((v) => !v)}
        aria-expanded={terbuka}
        aria-controls="fp-hak-akses"
        className="flex w-full items-center gap-3 rounded-lg p-3 text-left hover:bg-gray-50 cursor-pointer"
      >
        <KeyRound size={16} className="shrink-0 text-gray-400" aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900">
            Hak akses
            {izinKhusus !== null && (
              <span className="rounded border border-red-200 bg-red-50 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">
                Izin khusus
              </span>
            )}
          </span>
          <span className="block text-xs text-gray-500">
            {terpilih.length} dari {katalog.izin.length} izin ·{' '}
            {izinKhusus === null ? `mengikuti bawaan ${labelPeran(peran)}` : 'diatur khusus untuk akun ini'}
          </span>
        </span>
        <ChevronDown
          size={16}
          className={`shrink-0 text-gray-400 transition-transform ${terbuka ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      {terpilih.length === 0 && (
        <p className="px-3 pb-3 text-xs text-amber-700">
          Tanpa izin, akun ini bisa masuk tetapi tidak bisa memakai fitur apa pun.
        </p>
      )}

      {terbuka && (
        <div id="fp-hak-akses" className="space-y-4 border-t border-gray-100 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-gray-500">
              {nonaktif
                ? 'Akun ini nonaktif. Izin di bawah berlaku setelah akun diaktifkan.'
                : 'Centang izin yang boleh dipakai akun ini.'}
            </p>
            {izinKhusus !== null && (
              <button
                type="button"
                onClick={() => onUbah(null)}
                className="inline-flex items-center gap-1 text-xs font-semibold text-red-700 hover:text-red-800 hover:underline cursor-pointer"
              >
                <RotateCcw size={12} aria-hidden="true" />
                Kembalikan ke bawaan peran
              </button>
            )}
          </div>

          {kelompokkanIzin(katalog.izin).map(({ kelompok, izin }) => (
            <div key={kelompok} role="group" aria-label={kelompok}>
              <p className="mb-1.5 text-xs font-semibold text-gray-700">{kelompok}</p>
              <div className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2">
                {izin.map((i) => {
                  const dicentang = terpilih.includes(i.kode);
                  const dikunci = akunSendiri && dicentang && i.kode === KODE_KELOLA_PENGGUNA;
                  return (
                    <label
                      key={i.kode}
                      className={`flex items-start gap-2.5 rounded-md p-1.5 ${
                        dikunci ? 'cursor-not-allowed' : 'cursor-pointer hover:bg-gray-50'
                      }`}
                    >
                      <input
                        type="checkbox"
                        value={i.kode}
                        checked={dicentang}
                        disabled={dikunci}
                        onChange={() => klik(i.kode)}
                        className="mt-0.5 shrink-0 accent-red-700"
                      />
                      <span>
                        <span className="block text-sm text-gray-900">{i.label}</span>
                        <span className="block text-xs text-gray-500">{i.keterangan}</span>
                        {i.butuh.length > 0 && (
                          <span className="block text-xs text-gray-500">
                            Perlu izin: {i.butuh.map(labelIzin).join(', ')}
                          </span>
                        )}
                        {dikunci && (
                          <span className="block text-xs text-amber-700">
                            Tidak bisa dicabut dari akun Anda sendiri.
                          </span>
                        )}
                      </span>
                    </label>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
