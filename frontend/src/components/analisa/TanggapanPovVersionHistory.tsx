import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  History,
  RotateCcw,
  Download,
  AlertCircle,
  Loader2,
  Calendar,
  User,
  FileCheck2,
  CheckCircle2,
  RefreshCw,
} from 'lucide-react';
import {
  fetchRiwayatVersiTanggapan,
  fetchDetailVersiTanggapan,
  pesanGalatTanggapan,
} from '../../lib/tanggapanApi';
import type {
  TanggapanVersiRingkas,
  TanggapanVersiDetail,
  PesanGalat,
} from '../../lib/tanggapanApi';

export interface TanggapanPovVersionHistoryProps {
  documentId: number;
  profil: string;
  activeVersi?: number | null;
  refreshTrigger?: number;
  onPilihVersi: (detail: TanggapanVersiDetail) => void;
  onEksporVersi?: (versi: TanggapanVersiRingkas) => void;
  onRiwayatLoaded?: (items: TanggapanVersiRingkas[]) => void;
}

/**
 * Format tanggal dan waktu ke bahasa Indonesia (DD MMM YYYY, HH:MM WIB).
 */
function formatWaktu(isoString: string): string {
  try {
    const d = new Date(isoString);
    if (isNaN(d.getTime())) return isoString;
    return new Intl.DateTimeFormat('id-ID', {
      day: 'numeric',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(d) + ' WIB';
  } catch {
    return isoString;
  }
}

/**
 * Komponen Daftar Riwayat Versi Tanggapan PoV (Issue #80, HERO Fase 4).
 *
 * Menampilkan versi tersimpan per (dokumen, profil) dengan urutan terbaru di atas.
 * Mendukung aksi:
 * 1. Muat ke Editor: memanggil detail versi lalu mengisi kembali dictionary `sudah` ke editor.
 * 2. Ekspor Versi: membuka modal ekspor berkas naskah Catatan Dinas versi historis tertentu.
 */
export const TanggapanPovVersionHistory: React.FC<TanggapanPovVersionHistoryProps> = ({
  documentId,
  profil,
  activeVersi,
  refreshTrigger = 0,
  onPilihVersi,
  onEksporVersi,
  onRiwayatLoaded,
}) => {
  const [riwayat, setRiwayat] = useState<TanggapanVersiRingkas[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadingDetailNomor, setLoadingDetailNomor] = useState<number | null>(null);
  const [error, setError] = useState<PesanGalat | null>(null);

  const onRiwayatLoadedRef = useRef(onRiwayatLoaded);
  useEffect(() => {
    onRiwayatLoadedRef.current = onRiwayatLoaded;
  });

  const muatRiwayat = useCallback(async () => {
    if (!documentId || !profil) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchRiwayatVersiTanggapan(documentId, profil);
      // Pastikan urutan terbaru di atas
      const sorted = [...data].sort((a, b) => b.nomor_versi - a.nomor_versi);
      setRiwayat(sorted);
      onRiwayatLoadedRef.current?.(sorted);
    } catch (err) {
      setError(pesanGalatTanggapan(err));
    } finally {
      setLoading(false);
    }
  }, [documentId, profil]);

  useEffect(() => {
    void muatRiwayat();
  }, [muatRiwayat, refreshTrigger]);

  const handlePilihDetail = async (nomorVersi: number) => {
    if (loadingDetailNomor !== null) return;
    setLoadingDetailNomor(nomorVersi);
    try {
      const detail = await fetchDetailVersiTanggapan(documentId, nomorVersi, profil);
      onPilihVersi(detail);
    } catch (err) {
      const galat = pesanGalatTanggapan(err);
      alert(`${galat.judul}: ${galat.pesan}`);
    } finally {
      setLoadingDetailNomor(null);
    }
  };

  return (
    <div className="space-y-3">
      {/* Header Riwayat */}
      <div className="flex items-center justify-between gap-2 border-b border-gray-100 pb-2.5">
        <div className="flex items-center gap-2">
          <History size={15} className="text-gray-600 shrink-0" />
          <h4 className="text-xs font-semibold text-gray-900 tracking-tight">
            Daftar Riwayat Versi Tersimpan
          </h4>
          {!loading && (
            <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-gray-100 text-gray-700 border border-gray-200">
              {riwayat.length} versi
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => void muatRiwayat()}
          disabled={loading}
          className="inline-flex items-center gap-1 text-[11px] font-medium text-gray-500 hover:text-gray-900 disabled:opacity-50 transition cursor-pointer p-1 rounded hover:bg-gray-100"
          title="Segarkan riwayat versi"
        >
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
          <span>Segarkan</span>
        </button>
      </div>

      {/* State Loading */}
      {loading && (
        <div className="p-6 text-center space-y-2 bg-gray-50/70 rounded-lg border border-gray-200">
          <Loader2 size={16} className="animate-spin text-red-700 mx-auto" />
          <p className="text-xs text-gray-500 font-medium">Memuat riwayat versi tanggapan...</p>
        </div>
      )}

      {/* State Error */}
      {!loading && error && (
        <div className="p-3 bg-red-50 border border-red-200 rounded-lg space-y-2 text-xs">
          <div className="flex items-center gap-2 font-semibold text-red-800">
            <AlertCircle size={15} className="text-red-600 shrink-0" />
            <span>{error.judul}</span>
          </div>
          <p className="text-red-700 leading-normal">{error.pesan}</p>
          <button
            type="button"
            onClick={() => void muatRiwayat()}
            className="inline-flex items-center gap-1 px-2.5 py-1 bg-white border border-red-300 rounded text-red-700 hover:bg-red-50 text-[11px] font-medium transition cursor-pointer shadow-2xs"
          >
            <RotateCcw size={12} />
            <span>Coba Lagi</span>
          </button>
        </div>
      )}

      {/* State Kosong */}
      {!loading && !error && riwayat.length === 0 && (
        <div className="p-6 text-center space-y-1.5 bg-gray-50/40 rounded-lg border border-dashed border-gray-300 text-xs">
          <History size={18} className="text-gray-400 mx-auto" />
          <p className="font-medium text-gray-700">Belum ada versi tersimpan</p>
          <p className="text-gray-500 max-w-sm mx-auto text-[11px] leading-relaxed">
            Tanggapan yang sudah Anda tulis per pasal dapat disimpan sebagai arsip versi melalui tombol <strong>"Simpan Versi"</strong> di atas.
          </p>
        </div>
      )}

      {/* Daftar Item Versi */}
      {!loading && !error && riwayat.length > 0 && (
        <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
          {riwayat.map((v) => {
            const isLoaded = activeVersi === v.nomor_versi;
            const isLoadingThis = loadingDetailNomor === v.nomor_versi;

            return (
              <div
                key={v.nomor_versi}
                className={`p-3 rounded-lg border transition-all ${
                  isLoaded
                    ? 'bg-red-50/30 border-red-200 shadow-2xs'
                    : 'bg-white border-gray-200 hover:border-gray-300 shadow-2xs'
                }`}
              >
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                  {/* Kolom Kiri: Informasi Versi */}
                  <div className="space-y-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-xs text-gray-900 flex items-center gap-1">
                        <span>Versi {v.nomor_versi}</span>
                      </span>
                      {isLoaded && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium bg-red-50 text-red-700 border border-red-200">
                          <CheckCircle2 size={10} />
                          <span>Aktif di Editor</span>
                        </span>
                      )}
                      <span className="inline-flex items-center gap-1 text-[11px] text-gray-500">
                        <FileCheck2 size={12} className="text-gray-400" />
                        <span>{v.jumlah_pasal} pasal ditanggapi</span>
                      </span>
                    </div>

                    {/* Catatan Versi */}
                    {v.catatan_versi ? (
                      <p className="text-xs text-gray-700 bg-gray-50/80 px-2.5 py-1 rounded border border-gray-100">
                        "{v.catatan_versi}"
                      </p>
                    ) : (
                      <p className="text-[11px] text-gray-400">
                        Tanpa catatan versi
                      </p>
                    )}

                    {/* Metadata Pembuat & Tanggal */}
                    <div className="flex items-center gap-3 text-[11px] text-gray-400 pt-0.5 flex-wrap">
                      <span className="inline-flex items-center gap-1">
                        <Calendar size={11} className="text-gray-400" />
                        <span>{formatWaktu(v.created_at)}</span>
                      </span>
                      {v.dibuat_oleh?.nama && (
                        <span className="inline-flex items-center gap-1">
                          <User size={11} className="text-gray-400" />
                          <span>{v.dibuat_oleh.nama}</span>
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Kolom Kanan: Tombol Aksi */}
                  <div className="flex items-center gap-1.5 shrink-0 self-end sm:self-center pt-1 sm:pt-0">
                    <button
                      type="button"
                      onClick={() => void handlePilihDetail(v.nomor_versi)}
                      disabled={isLoadingThis || isLoaded}
                      className={`h-8 inline-flex items-center gap-1 px-2.5 rounded-md text-xs font-medium transition cursor-pointer disabled:opacity-50 ${
                        isLoaded
                          ? 'bg-gray-100 text-gray-400 cursor-default'
                          : 'bg-white border border-gray-300 text-gray-700 hover:bg-gray-50 hover:text-red-700 shadow-2xs'
                      }`}
                      title={isLoaded ? 'Versi ini sedang aktif di editor' : 'Muat tanggapan versi ini ke editor'}
                    >
                      {isLoadingThis ? (
                        <>
                          <Loader2 size={12} className="animate-spin text-red-700" />
                          <span>Memuat...</span>
                        </>
                      ) : (
                        <>
                          <RotateCcw size={12} />
                          <span>{isLoaded ? 'Dimuat' : 'Buka Versi'}</span>
                        </>
                      )}
                    </button>

                    {onEksporVersi && (
                      <button
                        type="button"
                        onClick={() => onEksporVersi(v)}
                        className="h-8 inline-flex items-center gap-1 px-2.5 rounded-md text-xs font-medium bg-white hover:bg-gray-50 border border-gray-300 text-gray-700 shadow-2xs transition cursor-pointer"
                        title="Ekspor naskah Catatan Dinas dari versi historis ini"
                      >
                        <Download size={12} className="text-gray-500" />
                        <span>Ekspor</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};

export default TanggapanPovVersionHistory;
