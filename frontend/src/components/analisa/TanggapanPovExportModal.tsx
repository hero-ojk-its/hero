import React, { useState, useEffect, useRef } from 'react';
import type { FormEvent, MouseEvent } from 'react';
import {
  X,
  ScrollText,
  FileText,
  AlertCircle,
  Loader2,
  AlertTriangle,
  History,
} from 'lucide-react';
import {
  exportDraftTanggapan,
  pesanGalatTanggapan,
} from '../../lib/tanggapanApi';
import type {
  TanggapanPovExportPayload,
  TanggapanPovExportResult,
  TanggapanVersiRingkas,
  PesanGalat,
} from '../../lib/tanggapanApi';

export interface TanggapanPovExportModalProps {
  open: boolean;
  onClose: () => void;
  documentId: number;
  profil: string;
  denganHarmonisasi: boolean;
  tanggapanSudah: Record<string, string>;
  /**
   * Jumlah pasal wajib yang masih kosong di editor saat dialog dibuka. Dihitung dari isi editor,
   * bukan dari laporan saat generate, agar sama dengan angka di editor (temuan UAT 4.13).
   */
  jumlahWajibBelum?: number;
  defaultYth?: string | null;
  defaultDari?: string | null;
  defaultHal?: string | null;
  versiDipilih?: number | null;
  riwayatVersi?: TanggapanVersiRingkas[];
  onSuccess?: (result: TanggapanPovExportResult) => void;
}

/**
 * Modal Formulir Ekspor Catatan Dinas Draft Tanggapan PoV (HERO Fase 4).
 *
 * Mengikuti spesifikasi:
 * - Bagian A: Format Dokumen (Word .docx bawaan / PDF .pdf)
 * - Bagian B: Informasi Catatan Dinas (nomor_cd, tanggal, hal)
 * - Bagian C: Pihak Terkait (yth, dari, sifat, lampiran)
 * - Bagian D: Penandatangan (penandatangan_jabatan, penandatangan_nama, penandatangan_nip)
 * - Banner peringatan kelengkapan bila ada pasal wajib yang belum ditanggapi (tanpa memblokir tombol ekspor)
 * - Banner kesalahan bila API ekspor gagal (ditangani dengan pesanGalatTanggapan)
 * - Penanganan unduhan berkas Blob dan notifikasi hak akses bila harmonisasi_disaring aktif.
 */
export const TanggapanPovExportModal: React.FC<TanggapanPovExportModalProps> = ({
  open,
  onClose,
  documentId,
  profil,
  denganHarmonisasi,
  tanggapanSudah,
  jumlahWajibBelum = 0,
  defaultYth,
  defaultDari,
  defaultHal,
  versiDipilih,
  riwayatVersi,
  onSuccess,
}) => {
  // --------------------------------------------------------------------------
  // Form State
  // --------------------------------------------------------------------------
  // Sumber Naskah Tanggapan ('editor' atau 'versi')
  const [sumberMode, setSumberMode] = useState<'editor' | 'versi'>('editor');
  const [selectedVersi, setSelectedVersi] = useState<number | null>(null);

  // Bagian A — Format Dokumen
  const [format, setFormat] = useState<'docx' | 'pdf'>('docx');

  // Bagian B — Informasi Catatan Dinas
  const [nomorCd, setNomorCd] = useState<string>('');
  const [tanggal, setTanggal] = useState<string>('');
  const [hal, setHal] = useState<string>('');

  // Bagian C — Pihak Terkait
  const [yth, setYth] = useState<string>('');
  const [dari, setDari] = useState<string>('');
  const [sifat, setSifat] = useState<string>('Biasa');
  const [lampiran, setLampiran] = useState<string>('-');

  // Bagian D — Penandatangan Naskah Dinas
  const [penandatanganJabatan, setPenandatanganJabatan] = useState<string>('');
  const [penandatanganNama, setPenandatanganNama] = useState<string>('');
  const [penandatanganNip, setPenandatanganNip] = useState<string>('');

  // Status proses dan penanganan error
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<PesanGalat | null>(null);

  // Ref untuk mendeteksi transisi pembukaan modal (false -> true)
  const wasOpenRef = useRef<boolean>(false);

  // Reset & inisialisasi pilihan HANYA saat modal dibuka pertama kali (transisi false -> true)
  useEffect(() => {
    if (open && !wasOpenRef.current) {
      setErrorMessage(null);
      if (typeof versiDipilih === 'number') {
        setSumberMode('versi');
        setSelectedVersi(versiDipilih);
      } else {
        setSumberMode('editor');
        if (riwayatVersi && riwayatVersi.length > 0) {
          setSelectedVersi(riwayatVersi[0].nomor_versi);
        } else {
          setSelectedVersi(null);
        }
      }
    }
    wasOpenRef.current = open;
  }, [open, versiDipilih, riwayatVersi]);

  // Keyboard accessibility: Escape untuk menutup modal
  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape' && !isSubmitting) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, isSubmitting, onClose]);

  if (!open) return null;

  // --------------------------------------------------------------------------
  // Submit Handler
  // --------------------------------------------------------------------------
  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (isSubmitting) return;

    setIsSubmitting(true);
    setErrorMessage(null);

    const isExportVersi = sumberMode === 'versi' && selectedVersi !== null;

    // Kumpulkan masukan tanggapan analis yang valid (hanya jika mode editor)
    const cleanedSudah: Record<string, string> = {};
    if (!isExportVersi && tanggapanSudah) {
      for (const [k, v] of Object.entries(tanggapanSudah)) {
        if (typeof v === 'string' && v.trim().length > 0) {
          const cleanKey = k.trim();
          if (cleanKey.length <= 40) {
            cleanedSudah[cleanKey] = v.trim();
          }
        }
      }
    }

    const payload: Partial<TanggapanPovExportPayload> = {
      format,
      nomor_cd: nomorCd.trim() || null,
      tanggal: tanggal.trim() || null,
      yth: yth.trim() || null,
      dari: dari.trim() || null,
      sifat: sifat.trim() || null,
      lampiran: lampiran.trim() || null,
      hal: hal.trim() || null,
      penandatangan_jabatan: penandatanganJabatan.trim() || null,
      penandatangan_nama: penandatanganNama.trim() || null,
      penandatangan_nip: penandatanganNip.trim() || null,
    };

    // PENTING (Issue #80 & Bagian 11.12):
    // Mode 1 (Editor): kirim field `sudah` pada body.
    // Mode 2 (Versi Historis): field `sudah` HARUS BENAR-BENAR TIDAK ADA di body
    // (bukan `sudah: null`), agar serialisasi JSON tidak menyertakan key "sudah"
    // yang akan memicu galat 422 `versi_dan_sudah` di backend.
    if (!isExportVersi) {
      payload.sudah = Object.keys(cleanedSudah).length > 0 ? cleanedSudah : null;
    }

    try {
      const result = await exportDraftTanggapan(documentId, payload, {
        profil: profil || 'unit_bisnis_it',
        dengan_harmonisasi: denganHarmonisasi,
        versi: isExportVersi ? selectedVersi : undefined,
      });

      // Pemicu unduhan berkas Blob di browser
      const objectUrl = URL.createObjectURL(result.blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = result.filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(objectUrl), 10000);

      onSuccess?.(result);
      onClose();
    } catch (err: unknown) {
      const galat = pesanGalatTanggapan(err);
      setErrorMessage(galat);
    } finally {
      setIsSubmitting(false);
    }
  };

  const jumlahBelum = jumlahWajibBelum;
  const isKelengkapanBelumLengkap = jumlahBelum > 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs animate-in fade-in duration-200"
      onClick={(e: MouseEvent<HTMLDivElement>) => {
        if (e.target === e.currentTarget && !isSubmitting) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="modal-tanggapan-export-title"
        className="bg-white rounded-xl shadow-2xl w-full max-w-2xl overflow-hidden flex flex-col max-h-[90vh] border border-gray-200"
      >
        {/* Header Modal */}
        <div className="px-6 py-4 border-b border-gray-200 flex items-start justify-between gap-3 bg-white shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-red-100 flex items-center justify-center text-red-700 shrink-0">
              <ScrollText size={20} />
            </div>
            <div>
              <h2 id="modal-tanggapan-export-title" className="text-base font-bold text-gray-900">
                Ekspor Catatan Dinas Tanggapan PoV
              </h2>
              <p className="text-xs text-gray-500 mt-0.5">
                Susun naskah dinas resmi Catatan Dinas tanggapan regulasi berdasarkan sudut pandang unit kerja.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            className="text-gray-400 hover:text-gray-600 transition-colors p-1 rounded-lg hover:bg-gray-100 disabled:opacity-50 cursor-pointer"
            title="Tutup (Esc)"
            aria-label="Tutup"
          >
            <X size={18} />
          </button>
        </div>

        {/* Scrollable Form Body */}
        <form
          id="tanggapan-export-form"
          onSubmit={handleSubmit}
          className="p-6 overflow-y-auto flex-1 space-y-4 bg-gray-50/50 text-gray-700"
        >
          {/* Banner Peringatan Kelengkapan Tanggapan (Advisory, tidak memblokir ekspor) */}
          {sumberMode === 'editor' && isKelengkapanBelumLengkap && (
            <div className="p-3.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 flex items-start gap-2.5 shadow-2xs">
              <AlertTriangle size={16} className="text-amber-600 shrink-0 mt-0.5" />
              <div className="space-y-0.5 text-xs leading-relaxed">
                <span className="font-semibold block">Perhatian Kelengkapan Tanggapan:</span>
                <span>
                  Masih terdapat <strong>{jumlahBelum} pasal wajib</strong> yang belum ditanggapi di editor. Anda tetap dapat melanjutkan ekspor naskah draft tanggapan ini.
                </span>
              </div>
            </div>
          )}

          {/* Banner Informasi Ekspor dari Versi Historis */}
          {sumberMode === 'versi' && selectedVersi !== null && (
            <div className="p-3.5 rounded-lg bg-blue-50 border border-blue-200 text-blue-800 flex items-start gap-2.5 shadow-2xs">
              <History size={16} className="text-blue-600 shrink-0 mt-0.5" />
              <div className="space-y-0.5 text-xs leading-relaxed">
                <span className="font-semibold block">Mode Ekspor Versi Tersimpan:</span>
                <span>
                  Catatan dinas akan disusun dari arsip <strong>Versi {selectedVersi}</strong>. Perubahan yang belum disimpan di editor aktif tidak akan disertakan.
                </span>
              </div>
            </div>
          )}

          {/* Banner Error Permintaan */}
          {errorMessage && (
            <div className="p-3.5 rounded-lg bg-red-50 border border-red-200 text-red-700 flex items-start gap-2.5 shadow-2xs">
              <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
              <div className="space-y-0.5 text-xs min-w-0">
                <span className="font-semibold block">{errorMessage.judul}</span>
                <span className="break-words">{errorMessage.pesan}</span>
              </div>
            </div>
          )}

          {/* ================================================================ */}
          {/* Pilihan Sumber Tanggapan Catatan Dinas                            */}
          {/* ================================================================ */}
          {riwayatVersi && riwayatVersi.length > 0 && (
            <div className="bg-white border border-gray-200 rounded-xl p-4 sm:p-5 space-y-3.5 shadow-2xs">
              <div className="border-b border-gray-100 pb-2.5">
                <span className="text-sm font-semibold text-gray-900 flex items-center gap-2">
                  <History size={16} className="text-red-700 shrink-0" />
                  <span>Sumber Tanggapan Naskah</span>
                </span>
                <p className="text-xs text-gray-500 mt-0.5">
                  Pilih sumber data tanggapan yang akan dimasukkan ke dalam Catatan Dinas.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label
                  className={`p-3 rounded-lg border flex items-start gap-2.5 cursor-pointer transition ${
                    sumberMode === 'editor'
                      ? 'bg-red-50/40 border-red-300 ring-1 ring-red-300'
                      : 'bg-white border-gray-200 hover:border-gray-300'
                  }`}
                >
                  <input
                    type="radio"
                    name="pov-cd-sumber"
                    value="editor"
                    checked={sumberMode === 'editor'}
                    onChange={() => setSumberMode('editor')}
                    className="mt-0.5 text-red-700 focus:ring-red-600 cursor-pointer"
                  />
                  <div className="space-y-0.5">
                    <span className="text-xs font-semibold text-gray-900 block">
                      Tanggapan Editor Saat Ini
                    </span>
                    <span className="text-[11px] text-gray-500 block leading-relaxed">
                      Menggunakan data tanggapan yang sedang aktif di layar telaah pasal.
                    </span>
                  </div>
                </label>

                <label
                  className={`p-3 rounded-lg border flex items-start gap-2.5 cursor-pointer transition ${
                    sumberMode === 'versi'
                      ? 'bg-red-50/40 border-red-300 ring-1 ring-red-300'
                      : 'bg-white border-gray-200 hover:border-gray-300'
                  }`}
                >
                  <input
                    type="radio"
                    name="pov-cd-sumber"
                    value="versi"
                    checked={sumberMode === 'versi'}
                    onChange={() => {
                      setSumberMode('versi');
                      if (selectedVersi === null && riwayatVersi && riwayatVersi.length > 0) {
                        setSelectedVersi(riwayatVersi[0].nomor_versi);
                      }
                    }}
                    className="mt-0.5 text-red-700 focus:ring-red-600 cursor-pointer"
                  />
                  <div className="space-y-0.5">
                    <span className="text-xs font-semibold text-gray-900 block">
                      Versi Tersimpan Tertentu
                    </span>
                    <span className="text-[11px] text-gray-500 block leading-relaxed">
                      Gunakan kumpulan tanggapan dari riwayat arsip versi resmi.
                    </span>
                  </div>
                </label>
              </div>

              {sumberMode === 'versi' && (
                <div className="pt-2 border-t border-gray-100 flex flex-col sm:flex-row sm:items-center gap-2">
                  <label htmlFor="pilih-versi-ekspor" className="text-xs font-semibold text-gray-700 shrink-0">
                    Pilih Nomor Versi:
                  </label>
                  <select
                    id="pilih-versi-ekspor"
                    value={selectedVersi ?? ''}
                    onChange={(e) => setSelectedVersi(Number(e.target.value))}
                    className="w-full text-xs bg-white border border-gray-300 rounded-lg px-3 py-1.5 text-gray-800 focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none cursor-pointer"
                  >
                    {riwayatVersi.map((v) => (
                      <option key={v.nomor_versi} value={v.nomor_versi}>
                        Versi {v.nomor_versi} ({v.jumlah_pasal} pasal) {v.catatan_versi ? `— "${v.catatan_versi}"` : '— Tanpa catatan'}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          )}

          {/* ================================================================ */}
          {/* Bagian A — Format Dokumen                                        */}
          {/* ================================================================ */}
          <div className="bg-white border border-gray-200 rounded-xl p-4 sm:p-5 space-y-3.5 shadow-2xs">
            <div className="flex items-center justify-between flex-wrap gap-2 border-b border-gray-100 pb-3">
              <div>
                <span className="text-sm font-semibold text-gray-900 block">Bagian A — Format Dokumen</span>
                <p className="text-xs text-gray-500 mt-0.5">Pilih format berkas luaran Catatan Dinas.</p>
              </div>
              <div className="flex items-center gap-4">
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="pov-cd-format"
                    value="docx"
                    checked={format === 'docx'}
                    onChange={() => setFormat('docx')}
                    className="text-red-700 focus:ring-red-600"
                  />
                  <span className="text-sm font-medium text-gray-900">Word (.docx)</span>
                  <span className="text-[10px] text-emerald-700 bg-emerald-50 px-1.5 py-0.5 rounded border border-emerald-200 font-medium">
                    Rekomendasi
                  </span>
                </label>
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="pov-cd-format"
                    value="pdf"
                    checked={format === 'pdf'}
                    onChange={() => setFormat('pdf')}
                    className="text-red-700 focus:ring-red-600"
                  />
                  <span className="text-sm font-medium text-gray-900">PDF (.pdf)</span>
                </label>
              </div>
            </div>
          </div>

          {/* ================================================================ */}
          {/* Bagian B — Informasi Catatan Dinas                               */}
          {/* ================================================================ */}
          <div className="bg-white border border-gray-200 rounded-xl p-4 sm:p-5 space-y-3.5 shadow-2xs">
            <div className="border-b border-gray-100 pb-2.5">
              <h3 className="text-sm font-semibold text-gray-900">Bagian B — Informasi Catatan Dinas</h3>
              <p className="text-xs text-gray-500 mt-0.5">Penomoran, tanggal, dan perihal naskah dinas.</p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Nomor Catatan Dinas</label>
                <input
                  type="text"
                  value={nomorCd}
                  onChange={(e) => setNomorCd(e.target.value)}
                  placeholder="Bawaan: CD-xx/…/xxxx"
                  maxLength={60}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
                <span className="text-[11px] text-gray-400 block mt-1">
                  Kosongkan bila ingin menggunakan tanda titik-titik (…).
                </span>
              </div>

              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Tanggal Catatan Dinas</label>
                <input
                  type="date"
                  value={tanggal}
                  onChange={(e) => setTanggal(e.target.value)}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
                <span className="text-[11px] text-gray-400 block mt-1">
                  Kosongkan bila ingin menggunakan tanggal bawaan sistem atau titik-titik (…).
                </span>
              </div>

              <div className="sm:col-span-2">
                <label className="block text-xs font-medium text-gray-700 mb-1">Hal (Perihal)</label>
                <input
                  type="text"
                  value={hal}
                  onChange={(e) => setHal(e.target.value)}
                  placeholder={defaultHal || 'Bawaan: Tanggapan atas draf regulasi'}
                  maxLength={300}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
                <span className="text-[11px] text-gray-400 block mt-1">
                  Kosongkan bila ingin menggunakan perihal otomatis dari layanan analisa tanggapan.
                </span>
              </div>
            </div>
          </div>

          {/* ================================================================ */}
          {/* Bagian C — Pihak Terkait                                         */}
          {/* ================================================================ */}
          <div className="bg-white border border-gray-200 rounded-xl p-4 sm:p-5 space-y-3.5 shadow-2xs">
            <div className="border-b border-gray-100 pb-2.5">
              <h3 className="text-sm font-semibold text-gray-900">Bagian C — Pihak Terkait</h3>
              <p className="text-xs text-gray-500 mt-0.5">Tujuan, pengirim, sifat naskah, dan lampiran.</p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Yth. (Tujuan)</label>
                <input
                  type="text"
                  value={yth}
                  onChange={(e) => setYth(e.target.value)}
                  placeholder={defaultYth || 'Bawaan: Kepala Departemen'}
                  maxLength={200}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
                <span className="text-[11px] text-gray-400 block mt-1">
                  Kosongkan bila ingin menggunakan tujuan bawaan layanan analisa.
                </span>
              </div>

              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Dari (Pengirim)</label>
                <input
                  type="text"
                  value={dari}
                  onChange={(e) => setDari(e.target.value)}
                  placeholder={defaultDari || 'Bawaan: Kepala Tim / Unit Kerja'}
                  maxLength={200}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
                <span className="text-[11px] text-gray-400 block mt-1">
                  Kosongkan bila ingin menggunakan pengirim bawaan layanan analisa.
                </span>
              </div>

              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Sifat Naskah Dinas</label>
                <select
                  value={sifat}
                  onChange={(e) => setSifat(e.target.value)}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                >
                  <option value="Biasa">Biasa (Bawaan)</option>
                  <option value="Segera">Segera</option>
                  <option value="Sangat Segera">Sangat Segera</option>
                  <option value="Rahasia">Rahasia</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Lampiran</label>
                <input
                  type="text"
                  value={lampiran}
                  onChange={(e) => setLampiran(e.target.value)}
                  placeholder="Bawaan: -"
                  maxLength={120}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
              </div>
            </div>
          </div>

          {/* ================================================================ */}
          {/* Bagian D — Penandatangan                                         */}
          {/* ================================================================ */}
          <div className="bg-white border border-gray-200 rounded-xl p-4 sm:p-5 space-y-3.5 shadow-2xs">
            <div className="border-b border-gray-100 pb-2.5">
              <h3 className="text-sm font-semibold text-gray-900">Bagian D — Penandatangan Naskah Dinas</h3>
              <p className="text-xs text-gray-500 mt-0.5">Informasi pejabat yang menandatangani naskah dinas.</p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Jabatan</label>
                <input
                  type="text"
                  value={penandatanganJabatan}
                  onChange={(e) => setPenandatanganJabatan(e.target.value)}
                  placeholder="Misal: Direktur Pengaturan"
                  maxLength={200}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">Nama Lengkap</label>
                <input
                  type="text"
                  value={penandatanganNama}
                  onChange={(e) => setPenandatanganNama(e.target.value)}
                  placeholder="Misal: Budi Santoso, S.H."
                  maxLength={200}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-gray-700 mb-1">NIP / NRP</label>
                <input
                  type="text"
                  value={penandatanganNip}
                  onChange={(e) => setPenandatanganNip(e.target.value)}
                  placeholder="Misal: 19780512..."
                  maxLength={30}
                  className="w-full h-9 px-3 py-1.5 border border-gray-300 rounded-lg text-sm text-gray-900 placeholder:text-gray-400 bg-white focus:ring-1 focus:ring-red-600 focus:border-red-600 outline-none transition-colors"
                />
              </div>
            </div>
          </div>
        </form>

        {/* Modal Footer */}
        <div className="px-6 py-3.5 border-t border-gray-200 bg-gray-50/80 flex items-center justify-between gap-3 shrink-0">
          <span className="text-[11px] text-gray-500">
            Naskah dapat disunting lebih lanjut menggunakan Microsoft Word.
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-3.5 py-1.5 rounded-lg border border-gray-300 bg-white text-xs font-semibold text-gray-700 hover:bg-gray-50 transition cursor-pointer disabled:opacity-50"
            >
              Batal
            </button>
            <button
              type="submit"
              form="tanggapan-export-form"
              disabled={isSubmitting}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-[#990000] hover:bg-[#7a0000] transition cursor-pointer disabled:opacity-60 shadow-xs"
            >
              {isSubmitting ? (
                <>
                  <Loader2 size={13} className="animate-spin" />
                  <span>Menyiapkan Berkas…</span>
                </>
              ) : (
                <>
                  {format === 'pdf' ? <FileText size={14} /> : <ScrollText size={14} />}
                  <span>Unduh Catatan Dinas ({format.toUpperCase()})</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
