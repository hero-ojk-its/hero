import React, { useState, useEffect, useCallback, useMemo } from 'react';
import {
  Building2,
  Sparkles,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  Clock,
  ChevronDown,
  ChevronUp,
  Copy,
  Search,
  AlertTriangle,
  Layers,
  Info,
  Check,
  ScrollText,
  X,
  History,
  Save,
} from 'lucide-react';
import {
  fetchProfilPov,
  generateDraftTanggapan,
  simpanVersiTanggapan,
  pesanGalatTanggapan,
  warnaTingkatDampak,
} from '../../lib/tanggapanApi';
import type {
  ProfilPov,
  DraftTanggapanResponse,
  TanggapanVersiRingkas,
  TanggapanVersiDetail,
  PesanGalat,
} from '../../lib/tanggapanApi';
import { TanggapanPovExportModal } from './TanggapanPovExportModal';
import { TanggapanPovVersionHistory } from './TanggapanPovVersionHistory';

export interface TanggapanPovPanelProps {
  documentId: number;
  documentRole?: string | null;
}

/**
 * Pemetaan label kategori temuan harmonisasi sesuai istilah baku mitra (backend kontrak).
 */
function labelHarmonisasi(jenis?: string | null): string {
  if (!jenis) return 'Temuan Harmonisasi';
  const j = jenis.toLowerCase().trim();
  switch (j) {
    case 'konflik':
      return 'Kontradiktif';
    case 'sama':
    case 'duplikasi':
      return 'Tumpang Tindih';
    case 'menggantikan':
      return 'Menggantikan';
    case 'melengkapi':
    case 'memperjelas':
      return 'Selaras / Melengkapi';
    case 'baru':
    case 'pasal_baru':
      return 'Pasal Baru';
    default:
      return jenis;
  }
}

/**
 * Styling tone warna badge kategori temuan harmonisasi.
 */
function warnaBadgeHarmonisasi(jenis?: string | null): string {
  const j = jenis?.toLowerCase().trim();
  switch (j) {
    case 'konflik':
      return 'bg-rose-50 text-rose-700 border-rose-200';
    case 'sama':
    case 'duplikasi':
      return 'bg-amber-50 text-amber-700 border-amber-200';
    case 'menggantikan':
      return 'bg-orange-50 text-orange-700 border-orange-200';
    case 'melengkapi':
    case 'memperjelas':
      return 'bg-blue-50 text-blue-700 border-blue-200';
    case 'baru':
    case 'pasal_baru':
      return 'bg-emerald-50 text-emerald-700 border-emerald-200';
    default:
      return 'bg-gray-50 text-gray-700 border-gray-200';
  }
}

/**
 * Styling tone warna badge tingkat dampak pasal.
 */
function kelasBadgeTingkatDampak(tingkat?: string | null): string {
  const warna = warnaTingkatDampak(tingkat);
  switch (warna) {
    case 'merah':
      return 'bg-red-50 text-red-700 border-red-200 font-semibold';
    case 'amber':
      return 'bg-amber-50 text-amber-700 border-amber-200 font-semibold';
    case 'biru':
      return 'bg-blue-50 text-blue-700 border-blue-200 font-semibold';
    default:
      return 'bg-gray-50 text-gray-700 border-gray-200 font-medium';
  }
}

/**
 * Panel Draft Tanggapan Berbasis Point of View (PoV) HERO (Fase 4).
 *
 * Mengintegrasikan:
 * 1. Pemuatan Profil PoV dinamis dari backend (`GET /api/v1/ml/tanggapan/profil`).
 * 2. Generator Draft Tanggapan (`POST /api/v1/ml/tanggapan/{document_id}`).
 * 3. Ringkasan statistik pasal berdampak & kelengkapan telaah wajib.
 * 4. Banner peringatan hak akses jika temuan harmonisasi disaring.
 * 5. Kartu telaah pasal berdampak dengan editor tanggapan analis per pasal (maks 4.000 karakter).
 * 6. Tombol 'Gunakan Usulan Sistem' dan status reaktif sudah/belum ditanggapi.
 */
export const TanggapanPovPanel: React.FC<TanggapanPovPanelProps> = ({
  documentId,
  documentRole,
}) => {
  // --------------------------------------------------------------------------
  // State Profil PoV
  // --------------------------------------------------------------------------
  const [profilList, setProfilList] = useState<ProfilPov[]>([]);
  const [selectedProfilId, setSelectedProfilId] = useState<string>('unit_bisnis_it');
  const [loadingProfil, setLoadingProfil] = useState<boolean>(true);
  const [errorProfil, setErrorProfil] = useState<PesanGalat | null>(null);
  const [isProfilExpanded, setIsProfilExpanded] = useState<boolean>(false);

  // --------------------------------------------------------------------------
  // State Konfigurasi Generate
  // --------------------------------------------------------------------------
  const [denganHarmonisasi, setDenganHarmonisasi] = useState<boolean>(true);
  const [generating, setGenerating] = useState<boolean>(false);
  const [errorGenerate, setErrorGenerate] = useState<PesanGalat | null>(null);

  // --------------------------------------------------------------------------
  // State Hasil Analisis & Editor Tanggapan Analis
  // --------------------------------------------------------------------------
  const [laporan, setLaporan] = useState<DraftTanggapanResponse | null>(null);
  // Tanggapan analis disimpan sementara di memori komponen per nama pasal {"Pasal 5": "..."}
  const [analystResponses, setAnalystResponses] = useState<Record<string, string>>({});
  const [copiedPasalKey, setCopiedPasalKey] = useState<string | null>(null);
  const [pasalHilang, setPasalHilang] = useState<string[]>([]);

  // --------------------------------------------------------------------------
  // State Modal & Notifikasi Ekspor Catatan Dinas
  // --------------------------------------------------------------------------
  const [isExportModalOpen, setIsExportModalOpen] = useState<boolean>(false);
  const [exportNotice, setExportNotice] = useState<{
    filename: string;
    harmonisasiDisaring: boolean;
  } | null>(null);

  // --------------------------------------------------------------------------
  // State Filter & Accordion Tampilan Kartu
  // --------------------------------------------------------------------------
  const [filterKategori, setFilterKategori] = useState<'semua' | 'wajib' | 'belum' | 'tinggi'>('semua');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [expandedCards, setExpandedCards] = useState<Record<string, boolean>>({});

  // --------------------------------------------------------------------------
  // State Versioning Tanggapan Analis (Issue #80, HERO Fase 4)
  // --------------------------------------------------------------------------
  const [isSaveModalOpen, setIsSaveModalOpen] = useState<boolean>(false);
  const [catatanVersiInput, setCatatanVersiInput] = useState<string>('');
  const [isSavingVersion, setIsSavingVersion] = useState<boolean>(false);
  const [saveVersionError, setSaveVersionError] = useState<PesanGalat | null>(null);
  const [saveVersionFeedback, setSaveVersionFeedback] = useState<{
    type: 'success' | 'info';
    message: string;
    nomorVersi: number;
    baru: boolean;
  } | null>(null);

  const [isHistoryExpanded, setIsHistoryExpanded] = useState<boolean>(false);
  const [activeLoadedVersion, setActiveLoadedVersion] = useState<TanggapanVersiDetail | null>(null);
  const [refreshVersionTrigger, setRefreshVersionTrigger] = useState<number>(0);
  const [riwayatVersiList, setRiwayatVersiList] = useState<TanggapanVersiRingkas[]>([]);
  const [exportVersiTarget, setExportVersiTarget] = useState<number | null>(null);
  const [pendingVersionDetail, setPendingVersionDetail] = useState<TanggapanVersiDetail | null>(null);
  const [isConfirmLoadModalOpen, setIsConfirmLoadModalOpen] = useState<boolean>(false);

  // --------------------------------------------------------------------------
  // 1. Pemuatan Profil PoV saat mount / coba lagi
  // --------------------------------------------------------------------------
  const muatProfil = useCallback(async () => {
    setLoadingProfil(true);
    setErrorProfil(null);
    try {
      const res = await fetchProfilPov();
      const list = res.profil || [];
      setProfilList(list);

      // Pilih unit_bisnis_it sebagai default jika ada, atau elemen pertama
      if (list.length > 0) {
        const hasIt = list.some((p) => p.id === 'unit_bisnis_it');
        setSelectedProfilId(hasIt ? 'unit_bisnis_it' : list[0].id);
      }
    } catch (err) {
      setErrorProfil(pesanGalatTanggapan(err));
    } finally {
      setLoadingProfil(false);
    }
  }, []);

  useEffect(() => {
    void muatProfil();
  }, [muatProfil]);

  // Sinkronisasi pembersihan state saat documentId berubah
  useEffect(() => {
    setLaporan(null);
    setAnalystResponses({});
    setErrorGenerate(null);
    setPasalHilang([]);
    setExportNotice(null);
    setActiveLoadedVersion(null);
    setSaveVersionFeedback(null);
    setExportVersiTarget(null);
    setRiwayatVersiList([]);
    setPendingVersionDetail(null);
    setIsConfirmLoadModalOpen(false);
    setRefreshVersionTrigger((c) => c + 1);
  }, [documentId]);

  // Sinkronisasi pembersihan state saat selectedProfilId berubah
  useEffect(() => {
    setActiveLoadedVersion(null);
    setSaveVersionFeedback(null);
    setExportVersiTarget(null);
    setRiwayatVersiList([]);
    setPendingVersionDetail(null);
    setIsConfirmLoadModalOpen(false);
    setRefreshVersionTrigger((c) => c + 1);
  }, [selectedProfilId]);

  // Profil yang sedang dipilih
  const activeProfil = useMemo(() => {
    return profilList.find((p) => p.id === selectedProfilId) || null;
  }, [profilList, selectedProfilId]);

  // Tanggapan analis yang valid (kunci <= 40 karakter, teks tidak kosong)
  const activeSudah = useMemo(() => {
    const res: Record<string, string> = {};
    for (const [k, v] of Object.entries(analystResponses)) {
      if (typeof v === 'string' && v.trim().length > 0) {
        const cleanKey = k.trim();
        if (cleanKey.length <= 40) {
          res[cleanKey] = v.trim();
        }
      }
    }
    return res;
  }, [analystResponses]);

  const jumlahTanggapanTerisi = Object.keys(activeSudah).length;

  // Memeriksa apakah terdapat tanggapan analis di editor yang berbeda / belum disimpan ke versi
  const adaPerubahanBelumTersimpan = useMemo(() => {
    const currentSudah = activeSudah;
    const baseSudah = activeLoadedVersion?.sudah || null;

    if (!baseSudah) {
      // Belum pernah memuat versi arsip: ada perubahan bila editor sudah memiliki isian tanggapan
      return Object.keys(currentSudah).length > 0;
    }

    // Versi historis sedang aktif: periksa apakah ada perbedaan data dengan versi aktif
    const currentKeys = Object.keys(currentSudah);
    const baseCleaned: Record<string, string> = {};
    for (const [k, v] of Object.entries(baseSudah)) {
      if (typeof v === 'string' && v.trim().length > 0) {
        const cleanK = k.trim();
        if (cleanK.length <= 40) {
          baseCleaned[cleanK] = v.trim();
        }
      }
    }
    const baseKeys = Object.keys(baseCleaned);

    if (currentKeys.length !== baseKeys.length) return true;

    for (const k of currentKeys) {
      if (currentSudah[k] !== baseCleaned[k]) {
        return true;
      }
    }

    return false;
  }, [activeSudah, activeLoadedVersion]);

  // --------------------------------------------------------------------------
  // Handler Versioning Tanggapan Analis
  // --------------------------------------------------------------------------
  const handleOpenSaveModal = () => {
    setCatatanVersiInput('');
    setSaveVersionError(null);
    setIsSaveModalOpen(true);
  };

  const handleSimpanVersi = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (isSavingVersion || !selectedProfilId) return;

    if (catatanVersiInput.length > 500) {
      setSaveVersionError({
        judul: 'Catatan Versi Terlalu Panjang',
        pesan: 'Catatan versi maksimal 500 karakter.',
      });
      return;
    }

    setIsSavingVersion(true);
    setSaveVersionError(null);

    try {
      const res = await simpanVersiTanggapan(documentId, {
        profil: selectedProfilId,
        sudah: activeSudah,
        catatan_versi: catatanVersiInput.trim() || undefined,
      });

      if (res.baru) {
        setSaveVersionFeedback({
          type: 'success',
          message: `Versi ${res.nomor_versi} berhasil disimpan (${res.jumlah_pasal} pasal).`,
          nomorVersi: res.nomor_versi,
          baru: true,
        });
      } else {
        setSaveVersionFeedback({
          type: 'info',
          message: `Tidak ada perubahan tanggapan sejak Versi ${res.nomor_versi}. Versi baru tidak dibuat.`,
          nomorVersi: res.nomor_versi,
          baru: false,
        });
      }

      setRefreshVersionTrigger((c) => c + 1);
      setIsSaveModalOpen(false);
    } catch (err) {
      setSaveVersionError(pesanGalatTanggapan(err));
    } finally {
      setIsSavingVersion(false);
    }
  };

  const applyLoadedVersion = (detail: TanggapanVersiDetail) => {
    setAnalystResponses(detail.sudah || {});
    setActiveLoadedVersion(detail);
    const newlyExpanded: Record<string, boolean> = { ...expandedCards };
    Object.keys(detail.sudah || {}).forEach((pasal) => {
      newlyExpanded[pasal] = true;
    });
    setExpandedCards(newlyExpanded);
  };

  const handlePilihVersi = (detail: TanggapanVersiDetail) => {
    // Jika tidak ada perubahan yang belum disimpan di editor, langsung buka versi
    if (!adaPerubahanBelumTersimpan) {
      applyLoadedVersion(detail);
      return;
    }

    // Jika ada perubahan belum tersimpan, minta konfirmasi analis
    setPendingVersionDetail(detail);
    setIsConfirmLoadModalOpen(true);
  };

  const handleKonfirmasiBukaVersi = () => {
    if (pendingVersionDetail) {
      applyLoadedVersion(pendingVersionDetail);
    }
    setPendingVersionDetail(null);
    setIsConfirmLoadModalOpen(false);
  };

  const handleBatalBukaVersi = () => {
    setPendingVersionDetail(null);
    setIsConfirmLoadModalOpen(false);
  };

  const handleEksporVersiFromHistory = (versi: TanggapanVersiRingkas) => {
    setExportVersiTarget(versi.nomor_versi);
    setIsExportModalOpen(true);
  };

  // --------------------------------------------------------------------------
  // 2. Eksekusi Generate Draft Tanggapan PoV
  // --------------------------------------------------------------------------
  const handleGenerate = async () => {
    if (generating || !selectedProfilId) return;

    setGenerating(true);
    setErrorGenerate(null);

    // Ambil tanggapan analis yang tidak kosong untuk dikirimkan kembali ke engine
    // Pastikan panjang kunci sesuai batas kontrak backend (maks 40 karakter)
    const activeSudah: Record<string, string> = {};
    for (const [k, v] of Object.entries(analystResponses)) {
      if (typeof v === 'string' && v.trim().length > 0) {
        const cleanKey = k.trim();
        if (cleanKey.length <= 40) {
          activeSudah[cleanKey] = v.trim();
        }
      }
    }

    try {
      const hasil = await generateDraftTanggapan(documentId, {
        profil: selectedProfilId,
        dengan_harmonisasi: denganHarmonisasi,
        sudah: Object.keys(activeSudah).length > 0 ? activeSudah : undefined,
      });

      setLaporan(hasil);

      // Sinkronisasi tanggapan analis: pertahankan input yang sudah diketik
      const pasalHasilBaru = new Set((hasil.pasal_berdampak || []).map((p) => p.pasal));
      const hilang: string[] = [];
      for (const k of Object.keys(activeSudah)) {
        if (!pasalHasilBaru.has(k)) {
          hilang.push(k);
        }
      }
      setPasalHilang(hilang);

      // Buka accordion secara otomatis untuk pasal berdampak tingkat tinggi atau wajib
      const initialExpanded: Record<string, boolean> = {};
      (hasil.pasal_berdampak || []).forEach((p) => {
        if (p.wajib || p.tingkat === 'tinggi') {
          initialExpanded[p.pasal] = true;
        }
      });
      setExpandedCards(initialExpanded);
    } catch (err) {
      setErrorGenerate(pesanGalatTanggapan(err));
    } finally {
      setGenerating(false);
    }
  };

  // --------------------------------------------------------------------------
  // 3. Handler Perubahan Editor Tanggapan Analis Per-Pasal
  // --------------------------------------------------------------------------
  const handleTextChange = (pasalKey: string, text: string) => {
    if (text.length > 4000) return; // Batas validasi backend maks 4.000 karakter
    setAnalystResponses((prev) => ({
      ...prev,
      [pasalKey]: text,
    }));
  };

  const handleGunakanUsulan = (pasalKey: string, usulanText: string) => {
    setAnalystResponses((prev) => ({
      ...prev,
      [pasalKey]: usulanText,
    }));
    setCopiedPasalKey(pasalKey);
    setTimeout(() => {
      setCopiedPasalKey((cur) => (cur === pasalKey ? null : cur));
    }, 2000);
  };

  const toggleCardExpand = (pasalKey: string) => {
    setExpandedCards((prev) => ({
      ...prev,
      [pasalKey]: !prev[pasalKey],
    }));
  };

  // --------------------------------------------------------------------------
  // 4. Kalkulasi Statistik & Kelengkapan Reaktif
  // --------------------------------------------------------------------------
  const daftarPasal = useMemo(() => {
    return laporan?.pasal_berdampak || [];
  }, [laporan]);

  const wajibCount = useMemo(() => {
    return daftarPasal.filter((p) => p.wajib).length;
  }, [daftarPasal]);

  const sudahCount = useMemo(() => {
    return daftarPasal.filter((p) => {
      if (!p.wajib) return false;
      const text = analystResponses[p.pasal];
      return typeof text === 'string' && text.trim().length > 0;
    }).length;
  }, [daftarPasal, analystResponses]);

  const belumCount = Math.max(0, wajibCount - sudahCount);

  // --------------------------------------------------------------------------
  // 5. Filter & Pencarian Pasal
  // --------------------------------------------------------------------------
  const filteredPasal = useMemo(() => {
    return daftarPasal.filter((p) => {
      // Filter Kategori
      if (filterKategori === 'wajib' && !p.wajib) return false;
      if (filterKategori === 'tinggi' && p.tingkat !== 'tinggi') return false;
      if (filterKategori === 'belum') {
        const text = analystResponses[p.pasal];
        const isSudah = typeof text === 'string' && text.trim().length > 0;
        if (isSudah) return false;
      }

      // Filter Pencarian
      if (searchQuery.trim() !== '') {
        const q = searchQuery.toLowerCase();
        const cocokPasal = p.pasal.toLowerCase().includes(q);
        const cocokKutipan = p.kutipan.toLowerCase().includes(q);
        const cocokAlasan = (p.alasan || '').toLowerCase().includes(q);
        const cocokUsulan = (p.usulan || '').toLowerCase().includes(q);
        return cocokPasal || cocokKutipan || cocokAlasan || cocokUsulan;
      }

      return true;
    });
  }, [daftarPasal, filterKategori, searchQuery, analystResponses]);

  return (
    <div className="space-y-6 max-w-5xl mx-auto py-2">
      {/* ==================================================================== */}
      {/* 1. HEADER & KONFIGURASI PROFIL POV                                   */}
      {/* ==================================================================== */}
      <div className="bg-white border border-gray-200 rounded-xl p-4 sm:p-5 shadow-2xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-gray-100">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base sm:text-lg font-bold text-gray-900 tracking-tight flex items-center gap-2">
                <Building2 size={20} className="text-red-700 shrink-0" />
                <span>Draft Tanggapan Berbasis Point of View (PoV)</span>
              </h2>
            </div>
            <p className="text-xs text-gray-500 mt-0.5">
              Penyusunan naskah dinas telaah atas draft regulasi berdasarkan sudut pandang tugas & fungsi unit operasional.
            </p>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto">
            <span className="text-xs text-gray-500 font-mono bg-gray-50 px-2.5 py-1 rounded border border-gray-200">
              Dokumen #{documentId}
              {documentRole ? ` (${documentRole})` : ''}
            </span>
          </div>
        </div>

        {/* Pemilihan Profil & Toggle Generate */}
        {loadingProfil ? (
          <div className="p-6 text-center text-xs text-gray-500 flex items-center justify-center gap-2">
            <RefreshCw size={15} className="animate-spin text-red-700" />
            <span>Memuat daftar profil sudut pandang dari backend...</span>
          </div>
        ) : errorProfil ? (
          <div className="p-4 bg-red-50 border border-red-200 rounded-xl space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-red-800">
              <AlertCircle size={15} className="text-red-600 shrink-0" />
              <span>{errorProfil.judul}</span>
            </div>
            <p className="text-xs text-red-700 leading-normal">{errorProfil.pesan}</p>
            <button
              type="button"
              onClick={() => void muatProfil()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-red-700 hover:bg-red-800 text-white rounded-lg text-xs font-semibold transition cursor-pointer"
            >
              <RefreshCw size={12} />
              <span>Coba Lagi</span>
            </button>
          </div>
        ) : (
          <div className="space-y-3.5">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5 items-end">
              {/* Dropdown Profil */}
              <div className="space-y-1 sm:col-span-1">
                <label htmlFor="select-profil-pov" className="text-xs font-semibold text-gray-700">
                  Sudut Pandang (PoV) Unit:
                </label>
                <select
                  id="select-profil-pov"
                  value={selectedProfilId}
                  onChange={(e) => setSelectedProfilId(e.target.value)}
                  disabled={generating}
                  className="w-full text-xs bg-white border border-gray-300 rounded-lg px-3 py-2 text-gray-800 focus:outline-hidden focus:ring-2 focus:ring-red-600 focus:border-red-600 disabled:opacity-60 cursor-pointer"
                >
                  {profilList.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.nama} {p.id === 'unit_bisnis_it' ? '(Pilot)' : ''}
                    </option>
                  ))}
                </select>
              </div>

              {/* Toggle Sertakan Harmonisasi */}
              <div className="flex items-center gap-2.5 pb-1 sm:col-span-1">
                <label className="flex items-center gap-2 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={denganHarmonisasi}
                    onChange={(e) => setDenganHarmonisasi(e.target.checked)}
                    disabled={generating}
                    className="w-4 h-4 text-red-700 rounded border-gray-300 focus:ring-red-600 cursor-pointer"
                  />
                  <span className="text-xs font-medium text-gray-700">
                    Sertakan Temuan Harmonisasi
                  </span>
                </label>
              </div>

              {/* Tombol Aksi: Riwayat Versi, Simpan Versi, Ekspor Catatan Dinas & Generate */}
              <div className="sm:col-span-2 lg:col-span-1 flex flex-wrap items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setIsHistoryExpanded((prev) => !prev)}
                  className={`w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold border transition cursor-pointer ${
                    isHistoryExpanded
                      ? 'bg-red-50 border-red-300 text-red-800'
                      : 'bg-white hover:bg-gray-50 border-gray-300 text-gray-700 shadow-2xs'
                  }`}
                  title={isHistoryExpanded ? 'Tutup riwayat versi' : 'Lihat riwayat versi tersimpan'}
                >
                  <History size={14} className="text-red-700 shrink-0" />
                  <span>Riwayat Versi</span>
                  {riwayatVersiList.length > 0 && (
                    <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-red-100 text-red-800 font-bold border border-red-200">
                      {riwayatVersiList.length}
                    </span>
                  )}
                </button>

                {laporan && (
                  <button
                    type="button"
                    onClick={handleOpenSaveModal}
                    disabled={generating || isSavingVersion}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 bg-white hover:bg-gray-50 border border-gray-300 text-gray-700 rounded-lg text-xs font-semibold shadow-2xs transition cursor-pointer disabled:opacity-50"
                    title="Simpan kumpulan tanggapan saat ini sebagai versi baru"
                  >
                    <Save size={14} className="text-red-700 shrink-0" />
                    <span>Simpan Versi</span>
                  </button>
                )}

                {laporan && (
                  <button
                    type="button"
                    onClick={() => {
                      setExportVersiTarget(null);
                      setIsExportModalOpen(true);
                    }}
                    disabled={generating}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3.5 py-2 bg-white hover:bg-gray-50 border border-gray-300 text-gray-700 rounded-lg text-xs font-semibold shadow-2xs transition cursor-pointer disabled:opacity-50"
                    title="Ekspor draft tanggapan ke naskah Catatan Dinas (DOCX/PDF)"
                  >
                    <ScrollText size={14} className="text-red-700 shrink-0" />
                    <span>Ekspor Catatan Dinas</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void handleGenerate()}
                  disabled={generating || !selectedProfilId}
                  className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-4 py-2 bg-red-700 hover:bg-red-800 active:bg-red-900 disabled:opacity-50 text-white rounded-lg text-xs font-semibold shadow-xs transition cursor-pointer"
                >
                  {generating ? (
                    <>
                      <RefreshCw size={14} className="animate-spin shrink-0" />
                      <span>Menganalisis PoV...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles size={14} className="shrink-0" />
                      <span>{laporan ? 'Generate Ulang Telaah' : 'Generate Draft Tanggapan'}</span>
                    </>
                  )}
                </button>
              </div>
            </div>

            {/* Expandable Profil Metadata Info */}
            {activeProfil && (
              <div className="pt-2 border-t border-gray-100">
                <div className="flex items-center justify-between">
                  <div className="text-xs text-gray-600">
                    <span className="font-semibold text-gray-800">{activeProfil.unit || activeProfil.nama}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setIsProfilExpanded((prev) => !prev)}
                    className="text-[11px] text-gray-500 hover:text-red-700 font-medium inline-flex items-center gap-1 cursor-pointer"
                  >
                    <span>{isProfilExpanded ? 'Tutup Rincian Tugas' : 'Lihat Rincian Tugas & Topik'}</span>
                    {isProfilExpanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                </div>

                {isProfilExpanded && (
                  <div className="mt-2.5 p-3 bg-gray-50/70 border border-gray-200 rounded-lg text-xs space-y-2">
                    {activeProfil.tugas && (
                      <div>
                        <span className="font-semibold text-gray-700">Tugas Pokok: </span>
                        <span className="text-gray-600">{activeProfil.tugas}</span>
                      </div>
                    )}
                    {Array.isArray(activeProfil.fungsi) && activeProfil.fungsi.length > 0 && (
                      <div>
                        <span className="font-semibold text-gray-700">Fungsi: </span>
                        <span className="text-gray-600">{activeProfil.fungsi.join('; ')}</span>
                      </div>
                    )}
                    {Array.isArray(activeProfil.topik) && activeProfil.topik.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-1">
                        <span className="font-semibold text-gray-700 text-[11px]">Topik Relevan:</span>
                        {activeProfil.topik.map((t, idx) => (
                          <span
                            key={idx}
                            className="px-2 py-0.5 rounded text-[10px] bg-white border border-gray-200 text-gray-700"
                          >
                            {t}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Riwayat Versi Tanggapan PoV (Issue #80, HERO Fase 4) */}
            {isHistoryExpanded && (
              <div className="pt-3.5 border-t border-gray-200">
                <TanggapanPovVersionHistory
                  documentId={documentId}
                  profil={selectedProfilId}
                  activeVersi={activeLoadedVersion?.nomor_versi ?? null}
                  refreshTrigger={refreshVersionTrigger}
                  onPilihVersi={handlePilihVersi}
                  onEksporVersi={handleEksporVersiFromHistory}
                  onRiwayatLoaded={setRiwayatVersiList}
                />
              </div>
            )}
          </div>
        )}
      </div>

      {/* ==================================================================== */}
      {/* 2. ERROR & STATUS GENERATE / VERSIONING                              */}
      {/* ==================================================================== */}
      {errorGenerate && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl space-y-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-red-800">
            <AlertCircle size={16} className="text-red-600 shrink-0" />
            <span>{errorGenerate.judul}</span>
          </div>
          <p className="text-xs text-red-700 leading-normal">{errorGenerate.pesan}</p>
        </div>
      )}

      {/* Banner Feedback Simpan Versi Tanggapan */}
      {saveVersionFeedback && (
        <div
          className={`p-3.5 rounded-xl border flex items-start justify-between gap-3 shadow-2xs ${
            saveVersionFeedback.baru
              ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
              : 'bg-blue-50 border-blue-300 text-blue-900'
          }`}
        >
          <div className="flex items-center gap-2.5 text-xs">
            {saveVersionFeedback.baru ? (
              <CheckCircle2 size={16} className="text-emerald-600 shrink-0" />
            ) : (
              <Info size={16} className="text-blue-600 shrink-0" />
            )}
            <span className="font-medium">{saveVersionFeedback.message}</span>
          </div>
          <button
            type="button"
            onClick={() => setSaveVersionFeedback(null)}
            className="text-gray-400 hover:text-gray-600 p-0.5 rounded cursor-pointer"
            aria-label="Tutup pesan"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* Banner Versi Historis Aktif di Editor */}
      {activeLoadedVersion && (
        <div className="p-3.5 rounded-xl border bg-amber-50 border-amber-300 text-amber-900 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 shadow-2xs">
          <div className="flex items-center gap-2.5 text-xs">
            <History size={16} className="text-amber-700 shrink-0" />
            <div>
              <span className="font-bold">
                Versi {activeLoadedVersion.nomor_versi} sedang aktif di editor
              </span>
              <span className="text-amber-800 ml-1.5 text-[11px]">
                ({activeLoadedVersion.jumlah_pasal} pasal ditanggapi
                {activeLoadedVersion.catatan_versi ? ` — "${activeLoadedVersion.catatan_versi}"` : ''})
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0 self-end sm:self-auto">
            <button
              type="button"
              onClick={() => {
                setExportVersiTarget(activeLoadedVersion.nomor_versi);
                setIsExportModalOpen(true);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white border border-amber-300 text-amber-900 hover:bg-amber-100 text-xs font-semibold cursor-pointer shadow-2xs"
            >
              <ScrollText size={12} />
              <span>Ekspor Versi {activeLoadedVersion.nomor_versi}</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveLoadedVersion(null)}
              className="text-amber-700 hover:text-amber-900 p-1 rounded hover:bg-amber-100 cursor-pointer"
              title="Tutup banner versi aktif (tanggapan tetap di editor)"
              aria-label="Tutup banner versi"
            >
              <X size={15} />
            </button>
          </div>
        </div>
      )}

      {/* Notifikasi Hasil Ekspor Catatan Dinas */}
      {exportNotice && (
        <div
          className={`p-4 rounded-xl flex items-start justify-between gap-3 shadow-2xs ${
            exportNotice.harmonisasiDisaring
              ? 'bg-amber-50 border border-amber-300 text-amber-900'
              : 'bg-emerald-50 border border-emerald-300 text-emerald-900'
          }`}
        >
          <div className="flex items-start gap-3">
            {exportNotice.harmonisasiDisaring ? (
              <AlertTriangle size={18} className="text-amber-600 shrink-0 mt-0.5" />
            ) : (
              <CheckCircle2 size={18} className="text-emerald-600 shrink-0 mt-0.5" />
            )}
            <div className="space-y-1 text-xs">
              <h4 className="font-semibold">
                {exportNotice.harmonisasiDisaring
                  ? 'Naskah Catatan Dinas Berhasil Diunduh (Akses Dokumen Disaring)'
                  : 'Naskah Catatan Dinas Berhasil Diunduh'}
              </h4>
              <p className="leading-relaxed">
                {exportNotice.harmonisasiDisaring ? (
                  <>
                    Berkas <strong>{exportNotice.filename}</strong> telah berhasil dibuat dan diunduh. Namun, beberapa temuan harmonisasi regulasi tidak disertakan karena memuat dokumen pembanding di luar hak akses Anda.
                  </>
                ) : (
                  <>
                    Berkas <strong>{exportNotice.filename}</strong> telah berhasil diekspor dan diunduh ke perangkat Anda.
                  </>
                )}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setExportNotice(null)}
            className={`p-1 rounded-lg transition cursor-pointer ${
              exportNotice.harmonisasiDisaring
                ? 'text-amber-600 hover:text-amber-800 hover:bg-amber-100/60'
                : 'text-emerald-600 hover:text-emerald-800 hover:bg-emerald-100/60'
            }`}
            title="Tutup pemberitahuan"
            aria-label="Tutup pemberitahuan"
          >
            <X size={15} />
          </button>
        </div>
      )}

      {/* Warning jika ada pasal tanggapan sebelumnya yang tidak ada di hasil baru */}
      {pasalHilang.length > 0 && (
        <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800 flex items-start gap-2.5">
          <Info size={16} className="text-amber-600 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Perhatian Pembaruan Analisis: </span>
            <span>
              Tanggapan analis untuk pasal <strong>{pasalHilang.join(', ')}</strong> tetap tersimpan di sesi Anda, namun pasal tersebut tidak terdaftar dalam telaah dampak hasil generate terbaru.
            </span>
          </div>
        </div>
      )}

      {/* ==================================================================== */}
      {/* 3. HASIL ANALISIS (KARTU STATISTIK & RINGKASAN)                      */}
      {/* ==================================================================== */}
      {laporan && (
        <div className="space-y-5">
          {/* Warning Banner: Hak Akses Pembanding Harmonisasi Disaring */}
          {laporan.harmonisasi_disaring === true && (
            <div className="p-4 bg-amber-50 border border-amber-300 rounded-xl flex items-start gap-3">
              <AlertTriangle size={18} className="text-amber-600 shrink-0 mt-0.5" />
              <div className="space-y-1 text-xs text-amber-900">
                <h4 className="font-semibold">Pemberitahuan Pembatasan Akses Dokumen Pembanding</h4>
                <p className="leading-relaxed">
                  {laporan.catatan_akses ||
                    'Temuan harmonisasi tidak disertakan dalam draft tanggapan ini karena memuat dokumen pembanding di luar hak akses Anda.'}
                </p>
              </div>
            </div>
          )}

          {/* Kartu Statistik Ringkasan */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="bg-white border border-gray-200 rounded-xl p-3.5 shadow-2xs">
              <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                Total Pasal Draf
              </span>
              <span className="text-xl font-bold text-gray-900 mt-1 block">
                {laporan.ringkasan?.pasal_draft ?? laporan.draft?.pasal ?? 0}
              </span>
            </div>

            <div className="bg-white border border-gray-200 rounded-xl p-3.5 shadow-2xs">
              <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                Pasal Berdampak
              </span>
              <span className="text-xl font-bold text-gray-900 mt-1 block">
                {laporan.ringkasan?.pasal_berdampak ?? daftarPasal.length}
              </span>
            </div>

            <div className="bg-white border border-gray-200 rounded-xl p-3.5 shadow-2xs">
              <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                Wajib Ditanggapi
              </span>
              <span className="text-xl font-bold text-amber-700 mt-1 block">
                {wajibCount}
              </span>
            </div>

            <div className="bg-white border border-gray-200 rounded-xl p-3.5 shadow-2xs">
              <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                Sudah Ditanggapi
              </span>
              <span className="text-xl font-bold text-emerald-700 mt-1 block">
                {sudahCount}
              </span>
            </div>

            <div className="bg-white border border-gray-200 rounded-xl p-3.5 shadow-2xs col-span-2 sm:col-span-1">
              <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                Belum Ditanggapi
              </span>
              <span className="text-xl font-bold text-red-700 mt-1 block">
                {belumCount}
              </span>
            </div>
          </div>

          {/* Indikator Kelengkapan Telaah Wajib */}
          <div className="bg-white border border-gray-200 rounded-xl p-4 shadow-2xs space-y-2">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 text-xs">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-gray-800">Status Kelengkapan Pasal Wajib:</span>
                {belumCount === 0 ? (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-semibold text-emerald-700 bg-emerald-50 border border-emerald-200">
                    <CheckCircle2 size={13} />
                    <span>Lengkap ({wajibCount} pasal)</span>
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full font-semibold text-amber-700 bg-amber-50 border border-amber-200">
                    <Clock size={13} />
                    <span>{belumCount} pasal wajib belum ditanggapi</span>
                  </span>
                )}
              </div>
              <div className="flex items-center gap-3">
                <span className="text-gray-500 font-mono text-[11px]">
                  {wajibCount > 0 ? `${Math.round((sudahCount / wajibCount) * 100)}% selesai` : '100% selesai'}
                </span>
                <button
                  type="button"
                  onClick={() => setIsExportModalOpen(true)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 bg-red-700 hover:bg-red-800 text-white rounded-lg text-xs font-semibold shadow-2xs transition cursor-pointer"
                  title="Ekspor Catatan Dinas"
                >
                  <ScrollText size={12} />
                  <span>Ekspor Naskah</span>
                </button>
              </div>
            </div>

            {/* Progress bar */}
            <div className="w-full bg-gray-100 rounded-full h-2 overflow-hidden">
              <div
                className={`h-2 transition-all duration-300 ${belumCount === 0 ? 'bg-emerald-600' : 'bg-red-700'}`}
                style={{
                  width: `${wajibCount > 0 ? Math.min(100, Math.round((sudahCount / wajibCount) * 100)) : 100}%`,
                }}
              />
            </div>

            {/* Disclaimer penyimpanan sementara */}
            <p className="text-[11px] text-gray-500 italic pt-1">
              * Tanggapan analis disimpan sementara di memori browser selama sesi halaman ini. Data tidak disimpan permanen ke server sampai proses ekspor atau versioning resmi backend tersedia.
            </p>
          </div>

          {/* ================================================================ */}
          {/* 4. FILTER & DAFTAR PASAL BERDAMPAK                               */}
          {/* ================================================================ */}
          <div className="space-y-4">
            {/* Toolbar Filter & Pencarian */}
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 bg-white border border-gray-200 rounded-xl p-3 shadow-2xs">
              {/* Filter Chips */}
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setFilterKategori('semua')}
                  className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                    filterKategori === 'semua'
                      ? 'bg-red-700 text-white font-semibold'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                  }`}
                >
                  Semua ({daftarPasal.length})
                </button>
                <button
                  type="button"
                  onClick={() => setFilterKategori('wajib')}
                  className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                    filterKategori === 'wajib'
                      ? 'bg-red-700 text-white font-semibold'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                  }`}
                >
                  Wajib Ditanggapi ({wajibCount})
                </button>
                <button
                  type="button"
                  onClick={() => setFilterKategori('belum')}
                  className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                    filterKategori === 'belum'
                      ? 'bg-red-700 text-white font-semibold'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                  }`}
                >
                  Belum Ditanggapi ({belumCount})
                </button>
                <button
                  type="button"
                  onClick={() => setFilterKategori('tinggi')}
                  className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                    filterKategori === 'tinggi'
                      ? 'bg-red-700 text-white font-semibold'
                      : 'bg-gray-100 text-gray-600 hover:bg-gray-200'
                  }`}
                >
                  Dampak Tinggi ({daftarPasal.filter((p) => p.tingkat === 'tinggi').length})
                </button>
              </div>

              {/* Input Pencarian */}
              <div className="relative w-full sm:w-64">
                <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-gray-400" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Cari pasal / isi..."
                  className="w-full text-xs pl-8 pr-3 py-1.5 bg-gray-50 border border-gray-200 rounded-lg text-gray-800 focus:outline-hidden focus:ring-1 focus:ring-red-600 focus:border-red-600"
                />
              </div>
            </div>

            {/* List Kartu Pasal */}
            {filteredPasal.length === 0 ? (
              <div className="p-8 text-center bg-white border border-gray-200 rounded-xl space-y-2">
                <p className="text-xs text-gray-500">Tidak ada pasal yang cocok dengan kriteria filter atau pencarian.</p>
              </div>
            ) : (
              <div className="space-y-4">
                {filteredPasal.map((p) => {
                  const isExpanded = expandedCards[p.pasal] !== false; // Default buka
                  const tanggapanTeks = analystResponses[p.pasal] || '';
                  const sudahDitanggapi = tanggapanTeks.trim().length > 0;
                  const charCount = tanggapanTeks.length;

                  return (
                    <div
                      key={p.pasal}
                      className="bg-white border border-gray-200 rounded-xl shadow-2xs overflow-hidden transition"
                    >
                      {/* Header Kartu Pasal */}
                      <div
                        onClick={() => toggleCardExpand(p.pasal)}
                        className="p-4 bg-gray-50/50 hover:bg-gray-50 flex items-center justify-between gap-3 cursor-pointer select-none transition border-b border-gray-100"
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-bold text-gray-900 tracking-tight">
                            {p.pasal}
                          </span>

                          {p.halaman && (
                            <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-gray-200/80 text-gray-600">
                              Hal. {p.halaman}
                            </span>
                          )}

                          <span className={`text-[10px] px-2 py-0.5 rounded border uppercase ${kelasBadgeTingkatDampak(p.tingkat)}`}>
                            Dampak {p.tingkat}
                          </span>

                          {p.wajib && (
                            <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-red-100 text-red-800 border border-red-200">
                              Wajib Ditanggapi
                            </span>
                          )}

                          {p.harmonisasi && (
                            <span className={`text-[10px] font-semibold px-2 py-0.5 rounded border ${warnaBadgeHarmonisasi(p.harmonisasi.jenis)}`}>
                              {labelHarmonisasi(p.harmonisasi.jenis)}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-3 shrink-0">
                          {sudahDitanggapi ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-full border border-emerald-200">
                              <CheckCircle2 size={12} />
                              <span>Sudah Ditanggapi</span>
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-700 bg-amber-50 px-2 py-0.5 rounded-full border border-amber-200">
                              <Clock size={12} />
                              <span>Belum Ditanggapi</span>
                            </span>
                          )}

                          <button
                            type="button"
                            className="text-gray-400 hover:text-gray-600"
                            aria-label={isExpanded ? 'Tutup rincian' : 'Buka rincian'}
                          >
                            {isExpanded ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                          </button>
                        </div>
                      </div>

                      {/* Body Kartu Pasal */}
                      {isExpanded && (
                        <div className="p-4 sm:p-5 space-y-4">
                          {/* 1. Kutipan Draft */}
                          <div className="space-y-1">
                            <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                              Kutipan Draft Regulasi:
                            </span>
                            <div className="p-3 bg-gray-50/70 border border-gray-200 rounded-lg text-xs font-serif text-gray-800 leading-relaxed italic">
                              "{p.kutipan}"
                            </div>
                          </div>

                          {/* 2. Alasan Dampak, Norma, & Dasar */}
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                            <div className="p-3 bg-gray-50/50 border border-gray-200 rounded-lg space-y-1.5">
                              <span className="font-semibold text-gray-800 block">Alasan Dampak bagi Unit:</span>
                              <p className="text-gray-600 leading-normal">{p.alasan || '-'}</p>
                              {Array.isArray(p.norma) && p.norma.length > 0 && (
                                <div className="flex flex-wrap items-center gap-1 pt-1">
                                  <span className="font-semibold text-gray-700 text-[11px]">Norma:</span>
                                  {p.norma.map((n, idx) => (
                                    <span key={idx} className="px-1.5 py-0.5 rounded text-[10px] bg-white border border-gray-200 text-gray-700">
                                      {n}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>

                            <div className="p-3 bg-gray-50/50 border border-gray-200 rounded-lg space-y-1.5">
                              <span className="font-semibold text-gray-800 block">Dasar Penetapan Wajib / Fakta:</span>
                              {Array.isArray(p.dasar_wajib) && p.dasar_wajib.length > 0 ? (
                                <ul className="list-disc list-inside text-gray-600 space-y-0.5">
                                  {p.dasar_wajib.map((dw, idx) => (
                                    <li key={idx}>{dw}</li>
                                  ))}
                                </ul>
                              ) : (
                                <p className="text-gray-500 italic">Tidak ada dasar kewajiban khusus.</p>
                              )}
                              {Array.isArray(p.batas_waktu) && p.batas_waktu.length > 0 && (
                                <p className="text-gray-700 text-[11px] pt-1">
                                  <span className="font-semibold">Batas Waktu: </span>
                                  {p.batas_waktu.join(', ')}
                                </p>
                              )}
                            </div>
                          </div>

                          {/* 3. Informasi Harmonisasi Regulasi (jika ada) */}
                          {p.harmonisasi && (
                            <div className="p-3 bg-slate-50/80 border border-slate-200 rounded-lg text-xs space-y-1.5">
                              <div className="flex items-center gap-2">
                                <span className="font-semibold text-slate-900">Temuan Harmonisasi:</span>
                                <span className={`text-[10px] font-semibold px-2 py-0.5 rounded border ${warnaBadgeHarmonisasi(p.harmonisasi.jenis)}`}>
                                  {labelHarmonisasi(p.harmonisasi.jenis)}
                                </span>
                              </div>
                              <p className="text-slate-700 leading-normal">{p.harmonisasi.alasan || '-'}</p>
                              {p.harmonisasi.pembanding && (
                                <p className="text-slate-600 text-[11px]">
                                  <span className="font-semibold">Regulasi Pembanding: </span>
                                  {p.harmonisasi.pembanding.judul || p.harmonisasi.pembanding.nomor || p.harmonisasi.pembanding.key || '-'}
                                  {p.harmonisasi.pembanding.pasal ? ` (${p.harmonisasi.pembanding.pasal})` : ''}
                                </p>
                              )}
                            </div>
                          )}

                          {/* 4. Rekomendasi Narasi & Usulan Sistem */}
                          <div className="p-3.5 bg-blue-50/60 border border-blue-200 rounded-xl text-xs space-y-2">
                            <div className="flex items-center gap-1.5 text-blue-900 font-semibold">
                              <Sparkles size={14} className="text-blue-700" />
                              <span>Usulan Telaah Sistem (Rekomendasi Awal)</span>
                            </div>
                            {p.narasi && (
                              <div>
                                <span className="font-semibold text-blue-900">Narasi Telaah: </span>
                                <span className="text-blue-800 leading-relaxed">{p.narasi}</span>
                              </div>
                            )}
                            {p.usulan && (
                              <div className="pt-1">
                                <span className="font-semibold text-blue-900">Usulan Tanggapan: </span>
                                <span className="text-blue-800 leading-relaxed">{p.usulan}</span>
                              </div>
                            )}
                          </div>

                          {/* 5. Editor Tanggapan Analis Per-Pasal */}
                          <div className="space-y-2 pt-2 border-t border-gray-100">
                            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1.5">
                              <label className="text-xs font-semibold text-gray-900 flex items-center gap-1.5">
                                <span>Teks Tanggapan Analis ({activeProfil?.nama || 'Unit Bisnis IT'}):</span>
                                {p.wajib && <span className="text-red-700">*</span>}
                              </label>

                              {p.usulan && (
                                <button
                                  type="button"
                                  onClick={() => handleGunakanUsulan(p.pasal, p.usulan)}
                                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-red-700 hover:text-red-800 bg-red-50 hover:bg-red-100 px-2.5 py-1 rounded border border-red-200 transition cursor-pointer self-start sm:self-auto"
                                >
                                  {copiedPasalKey === p.pasal ? (
                                    <>
                                      <Check size={12} className="text-emerald-600" />
                                      <span className="text-emerald-700">Usulan Diterapkan</span>
                                    </>
                                  ) : (
                                    <>
                                      <Copy size={12} />
                                      <span>Gunakan Usulan Sistem</span>
                                    </>
                                  )}
                                </button>
                              )}
                            </div>

                            <textarea
                              rows={4}
                              value={tanggapanTeks}
                              onChange={(e) => handleTextChange(p.pasal, e.target.value)}
                              placeholder={`Tuliskan tanggapan atau justifikasi teknis ${activeProfil?.nama || 'Unit Bisnis IT'} untuk ${p.pasal}...`}
                              className="w-full text-xs p-3 bg-white border border-gray-300 rounded-lg text-gray-900 focus:outline-hidden focus:ring-2 focus:ring-red-600 focus:border-red-600 leading-relaxed placeholder:text-gray-400"
                            />

                            <div className="flex items-center justify-between text-[11px] text-gray-500 pt-0.5">
                              <span className="italic">
                                {charCount > 0
                                  ? 'Tersimpan sementara di sesi halaman ini.'
                                  : 'Belum diisi tanggapan.'}
                              </span>
                              <span
                                className={`font-mono ${
                                  charCount >= 3900
                                    ? 'text-red-600 font-bold'
                                    : charCount >= 3000
                                    ? 'text-amber-600'
                                    : 'text-gray-400'
                                }`}
                              >
                                {charCount} / 4.000 karakter
                              </span>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Catatan Legal / Disclaimer Backend */}
          {laporan.catatan && (
            <div className="p-3.5 bg-gray-50 border border-gray-200 rounded-xl text-xs text-gray-500 leading-relaxed flex items-start gap-2">
              <Info size={15} className="text-gray-400 shrink-0 mt-0.5" />
              <span>{laporan.catatan}</span>
            </div>
          )}
        </div>
      )}

      {/* State Awal: Belum Melakukan Generate */}
      {!laporan && !loadingProfil && !errorProfil && (
        <div className="border border-dashed border-gray-300 bg-gray-50/50 rounded-xl p-8 sm:p-12 text-center space-y-4">
          <div className="w-12 h-12 rounded-xl bg-red-50 text-red-700 mx-auto flex items-center justify-center">
            <Layers size={24} />
          </div>
          <div className="space-y-1 max-w-md mx-auto">
            <h3 className="text-sm font-semibold text-gray-900">
              Mulai Penyusunan Draft Tanggapan PoV
            </h3>
            <p className="text-xs text-gray-500 leading-relaxed">
              Pilih profil sudut pandang unit operasional di atas, lalu klik tombol <strong>"Generate Draft Tanggapan"</strong> untuk memproses telaah pasal berdampak dan menyusun draft naskah dinas resmi.
            </p>
          </div>
        </div>
      )}
      {/* Modal Simpan Versi Tanggapan */}
      {isSaveModalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs animate-in fade-in duration-200"
          onClick={(e) => {
            if (e.target === e.currentTarget && !isSavingVersion) setIsSaveModalOpen(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="modal-simpan-versi-title"
            className="bg-white rounded-xl shadow-2xl w-full max-w-lg overflow-hidden flex flex-col border border-gray-200"
          >
            {/* Modal Header */}
            <div className="px-5 py-4 border-b border-gray-200 flex items-center justify-between gap-3 bg-white">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-red-100 flex items-center justify-center text-red-700 shrink-0">
                  <Save size={18} />
                </div>
                <div>
                  <h3 id="modal-simpan-versi-title" className="text-sm font-bold text-gray-900">
                    Simpan Versi Tanggapan PoV
                  </h3>
                  <p className="text-[11px] text-gray-500">
                    Arsipkan kumpulan tanggapan analis per pasal ke dalam basis data versi.
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsSaveModalOpen(false)}
                disabled={isSavingVersion}
                className="text-gray-400 hover:text-gray-600 p-1 rounded-lg hover:bg-gray-100 disabled:opacity-50 cursor-pointer"
                aria-label="Tutup"
              >
                <X size={16} />
              </button>
            </div>

            {/* Modal Body */}
            <form onSubmit={handleSimpanVersi} className="p-5 space-y-4 bg-gray-50/50">
              {saveVersionError && (
                <div className="p-3 bg-red-50 border border-red-200 rounded-lg text-xs space-y-1">
                  <div className="font-semibold text-red-800 flex items-center gap-1.5">
                    <AlertCircle size={14} className="text-red-600 shrink-0" />
                    <span>{saveVersionError.judul}</span>
                  </div>
                  <p className="text-red-700">{saveVersionError.pesan}</p>
                </div>
              )}

              {/* Status Ringkasan Tanggapan */}
              <div className="p-3 bg-white border border-gray-200 rounded-lg space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">Profil Sudut Pandang (PoV):</span>
                  <span className="font-semibold text-gray-800">
                    {activeProfil?.nama || selectedProfilId}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-gray-500">Pasal Ditanggapi:</span>
                  <span className="font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                    {jumlahTanggapanTerisi} pasal
                  </span>
                </div>
                {activeLoadedVersion && (
                  <div className="flex items-center justify-between pt-1 border-t border-gray-100 text-[11px] text-amber-800">
                    <span>Basis Versi Sebelumnya:</span>
                    <span className="font-semibold">Versi {activeLoadedVersion.nomor_versi}</span>
                  </div>
                )}
              </div>

              {/* Input Catatan Versi (Maks 500 karakter) */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <label htmlFor="catatan-versi-input" className="text-xs font-semibold text-gray-700">
                    Catatan Versi (Opsional):
                  </label>
                  <span
                    className={`text-[11px] font-mono ${
                      catatanVersiInput.length > 500
                        ? 'text-red-600 font-bold'
                        : catatanVersiInput.length > 450
                        ? 'text-amber-600'
                        : 'text-gray-400'
                    }`}
                  >
                    {catatanVersiInput.length} / 500
                  </span>
                </div>
                <textarea
                  id="catatan-versi-input"
                  rows={3}
                  value={catatanVersiInput}
                  onChange={(e) => setCatatanVersiInput(e.target.value)}
                  placeholder="Misal: Penyesuaian tanggapan Pasal 7 terkait SLA integrasi API Core Banking..."
                  maxLength={500}
                  disabled={isSavingVersion}
                  className="w-full text-xs p-2.5 bg-white border border-gray-300 rounded-lg text-gray-900 focus:outline-hidden focus:ring-2 focus:ring-red-600 focus:border-red-600 leading-relaxed placeholder:text-gray-400"
                />
                <p className="text-[11px] text-gray-400 leading-relaxed">
                  Catatan ini akan tampil di daftar riwayat untuk memudahkan identifikasi versi.
                </p>
              </div>

              {/* Modal Actions */}
              <div className="pt-2 flex items-center justify-end gap-2 border-t border-gray-200">
                <button
                  type="button"
                  onClick={() => setIsSaveModalOpen(false)}
                  disabled={isSavingVersion}
                  className="px-3.5 py-1.5 rounded-lg border border-gray-300 bg-white text-xs font-semibold text-gray-700 hover:bg-gray-50 transition cursor-pointer disabled:opacity-50"
                >
                  Batal
                </button>
                <button
                  type="submit"
                  disabled={isSavingVersion}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-xs font-semibold text-white bg-red-700 hover:bg-red-800 transition cursor-pointer disabled:opacity-60 shadow-xs"
                >
                  {isSavingVersion ? (
                    <>
                      <RefreshCw size={13} className="animate-spin" />
                      <span>Menyimpan Versi...</span>
                    </>
                  ) : (
                    <>
                      <Save size={14} />
                      <span>Simpan Versi</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Modal Konfirmasi Buka Versi Historis */}
      {isConfirmLoadModalOpen && pendingVersionDetail && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs animate-in fade-in duration-200"
          onClick={(e) => {
            if (e.target === e.currentTarget) handleBatalBukaVersi();
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="modal-confirm-buka-versi-title"
            className="bg-white rounded-xl shadow-2xl w-full max-w-md overflow-hidden flex flex-col border border-gray-200"
          >
            <div className="p-5 space-y-4">
              <div className="flex items-start gap-3.5">
                <div className="w-10 h-10 rounded-full bg-amber-100 text-amber-700 flex items-center justify-center shrink-0">
                  <AlertTriangle size={20} />
                </div>
                <div className="space-y-1">
                  <h3 id="modal-confirm-buka-versi-title" className="text-sm font-bold text-gray-900">
                    Konfirmasi Buka Versi {pendingVersionDetail.nomor_versi}
                  </h3>
                  <p className="text-xs text-gray-600 leading-relaxed">
                    Terdapat perubahan tanggapan analis di editor yang belum disimpan sebagai versi baru ke server.
                  </p>
                  <p className="text-xs text-amber-800 bg-amber-50 p-2.5 rounded-lg border border-amber-200 leading-relaxed">
                    Membuka versi ini akan <strong>menggantikan seluruh teks tanggapan di editor</strong> dengan arsip tanggapan dari <strong>Versi {pendingVersionDetail.nomor_versi}</strong> ({pendingVersionDetail.jumlah_pasal} pasal).
                  </p>
                </div>
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-gray-100">
                <button
                  type="button"
                  onClick={handleBatalBukaVersi}
                  className="px-3.5 py-1.5 rounded-lg border border-gray-300 bg-white text-xs font-semibold text-gray-700 hover:bg-gray-50 transition cursor-pointer"
                >
                  Batal
                </button>
                <button
                  type="button"
                  onClick={handleKonfirmasiBukaVersi}
                  className="px-3.5 py-1.5 rounded-lg text-xs font-semibold text-white bg-amber-700 hover:bg-amber-800 transition cursor-pointer shadow-2xs"
                >
                  Lanjut & Ganti Tanggapan
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal Ekspor Catatan Dinas Tanggapan PoV */}
      <TanggapanPovExportModal
        open={isExportModalOpen}
        onClose={() => {
          setIsExportModalOpen(false);
          setExportVersiTarget(null);
        }}
        documentId={documentId}
        profil={selectedProfilId}
        denganHarmonisasi={denganHarmonisasi}
        tanggapanSudah={analystResponses}
        kelengkapan={laporan?.kelengkapan}
        defaultYth={laporan?.surat?.kepada}
        defaultDari={laporan?.surat?.dari}
        defaultHal={laporan?.surat?.hal}
        versiDipilih={exportVersiTarget}
        riwayatVersi={riwayatVersiList}
        onSuccess={(result) => {
          setExportNotice({
            filename: result.filename,
            harmonisasiDisaring: result.harmonisasiDisaring,
          });
        }}
      />
    </div>
  );
};

export default TanggapanPovPanel;
