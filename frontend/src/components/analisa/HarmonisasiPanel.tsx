import { useMemo, useState, useEffect, useRef } from 'react';
import type { MouseEvent } from 'react';
import {
  ExternalLink,
  FileText,
  Info,
  Loader2,
  RefreshCw,
  Download,
  ChevronDown,
  ChevronRight,
  CheckCircle2,
  XCircle,
  HelpCircle,
  MessageSquare,
  Clock,
  User,
  AlertCircle,
  FileSpreadsheet,
  FileCode2,
  Layers,
  ScrollText,
} from 'lucide-react';
import { apiFetchBlob, ApiError } from '../../lib/api';
import {
  labelTemuan,
  warnaTemuan,
  isJenisTemuan,
  ringkasDisaring,
  upsertTanggapanTemuan,
  deleteTanggapanTemuan,
  exportHarmonisasi,
  listTanggapanTemuan,
} from '../../lib/harmonisasiApi';
import type {
  HarmonisasiPembanding,
  HarmonisasiResponse,
  HarmonisasiTemuan,
  PesanGalat,
  WarnaTemuan,
  PenilaianTemuan,
  HarmonisasiExportFormat,
} from '../../lib/harmonisasiApi';
import CatatanDinasModal from './CatatanDinasModal';
import {
  formatKunciRelasi,
  kelasBadgeStatusKeberlakuan,
  labelRelasiDraf,
  labelStatusKeberlakuan,
} from '../../lib/labelStatus';
import { ErrorState } from '../ErrorState';
import { EmptyState } from '../EmptyState';

/** null = harmonisasi belum dijalankan untuk dokumen ini */
export interface HarmonisasiPanelState {
  status: 'loading' | 'sukses' | 'galat';
  data: HarmonisasiResponse | null;
  galat: PesanGalat | null;
}

export interface HarmonisasiPanelProps {
  state: HarmonisasiPanelState | null;
  /** segar=true memaksa hitung ulang tanpa cache */
  onMuat: (segar: boolean) => void;
  onJumpToPasal: (pasal: string) => void;
  documentId?: number;
  documentRole?: string | null;
  onUpdateHarmonisasiData?: (updatedData: HarmonisasiResponse) => void;
}

const KELAS_WARNA: Record<WarnaTemuan, { badge: string; kartu: string; kartuAktif: string }> = {
  hijau: {
    badge: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    kartu: 'border-emerald-200 bg-emerald-50/50 text-emerald-900',
    kartuAktif: 'ring-2 ring-emerald-400',
  },
  biru: {
    badge: 'bg-blue-50 text-blue-800 border-blue-200',
    kartu: 'border-blue-200 bg-blue-50/50 text-blue-900',
    kartuAktif: 'ring-2 ring-blue-400',
  },
  amber: {
    badge: 'bg-amber-50 text-amber-800 border-amber-200',
    kartu: 'border-amber-200 bg-amber-50/50 text-amber-900',
    kartuAktif: 'ring-2 ring-amber-400',
  },
  merah: {
    badge: 'bg-red-50 text-red-800 border-red-200',
    kartu: 'border-red-200 bg-red-50/50 text-red-900',
    kartuAktif: 'ring-2 ring-red-400',
  },
  netral: {
    badge: 'bg-gray-100 text-gray-700 border-gray-200',
    kartu: 'border-gray-200 bg-gray-50 text-gray-800',
    kartuAktif: 'ring-2 ring-gray-400',
  },
};

interface StatusKartuItem {
  key: string;
  label: string;
  jenisVariants: string[];
}

/** 5 Status temuan utama sesuai kosakata resmi backend MVP 3 */
const KARTU_STATUS: StatusKartuItem[] = [
  { key: 'baru', label: 'Baru', jenisVariants: ['baru', 'pasal_baru'] },
  { key: 'sama', label: 'Sama', jenisVariants: ['sama', 'duplikasi'] },
  { key: 'menggantikan', label: 'Menggantikan', jenisVariants: ['menggantikan'] },
  { key: 'melengkapi', label: 'Melengkapi', jenisVariants: ['melengkapi', 'memperjelas'] },
  { key: 'konflik', label: 'Konflik', jenisVariants: ['konflik'] },
];

interface KategoriFilterItem {
  key: string;
  label: string;
}

/** 6 Kategori untuk filter chips (termasuk "Semua") */
const KATEGORI_ITEMS: KategoriFilterItem[] = [
  { key: 'semua', label: 'Semua' },
  { key: 'baru', label: 'Baru' },
  { key: 'sama', label: 'Sama' },
  { key: 'menggantikan', label: 'Menggantikan' },
  { key: 'melengkapi', label: 'Melengkapi' },
  { key: 'konflik', label: 'Konflik' },
];

interface StatusPenilaianFilterItem {
  key: 'belum_dinilai' | 'valid' | 'tidak_relevan';
  label: string;
  countKey: 'belumDinilai' | 'valid' | 'tidakRelevan';
}

/** 3 Opsi status penilaian untuk filter chips */
const STATUS_ITEMS: StatusPenilaianFilterItem[] = [
  { key: 'belum_dinilai', label: 'Belum Dinilai', countKey: 'belumDinilai' },
  { key: 'valid', label: 'Valid', countKey: 'valid' },
  { key: 'tidak_relevan', label: 'Tidak Relevan', countKey: 'tidakRelevan' },
];

function teksAda(v: unknown): v is string {
  return typeof v === 'string' && v.trim() !== '';
}

/** Path PDF pembanding (relatif, tanpa hash) dan nomor halaman; null bila tidak dapat dibuka */
function targetPdf(p: HarmonisasiPembanding | null | undefined): { path: string; hash: string } | null {
  if (!p || typeof p.document_id !== 'number') return null;
  const path = teksAda(p.pdf) ? p.pdf.split('#')[0] : `/api/v1/documents/${p.document_id}/pdf`;
  const hash = teksAda(p.pdf) && p.pdf.includes('#') ? p.pdf.split('#')[1] : (typeof p.halaman === 'number' && p.halaman > 0 ? `page=${p.halaman}` : '');
  return { path, hash };
}

/** Kunci identifikasi temuan stabil */
function getTemuanKey(t: HarmonisasiTemuan, fallbackIndex?: number): string {
  if (t.kunci_temuan && t.kunci_temuan.trim() !== '') return t.kunci_temuan;
  const pembandingId = t.pembanding?.key || t.pembanding?.document_id || '';
  const pembandingPasal = t.pembanding?.pasal || '';
  return `${t.jenis}|${t.pasal_draft}|${pembandingId}|${pembandingPasal}|${fallbackIndex ?? ''}`;
}

export default function HarmonisasiPanel({
  state,
  onMuat,
  onJumpToPasal: _onJumpToPasal,
  documentId,
  documentRole,
  onUpdateHarmonisasiData,
}: HarmonisasiPanelProps) {
  const [filterJenis, setFilterJenis] = useState<string | null>(null);
  const [filterPenilaian, setFilterPenilaian] = useState<'semua' | 'valid' | 'tidak_relevan' | 'belum_dinilai'>('semua');
  const [pdfGalat, setPdfGalat] = useState<string | null>(null);

  // State Ekspor Laporan (#73)
  const [exportOpen, setExportOpen] = useState<boolean>(false);
  const [exportingFormat, setExportingFormat] = useState<HarmonisasiExportFormat | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const exportDropdownRef = useRef<HTMLDivElement | null>(null);

  // State Modal & Notifikasi Ekspor Catatan Dinas
  const [isCdModalOpen, setIsCdModalOpen] = useState<boolean>(false);
  const [cdToast, setCdToast] = useState<{ tipe: 'sukses' | 'info'; pesan: string } | null>(null);

  // State Penandaan Temuan (#71)
  const [savingKunci, setSavingKunci] = useState<Record<string, boolean>>({});
  const [aksiError, setAksiError] = useState<Record<string, string | null>>({});
  const [bukaCatatan, setBukaCatatan] = useState<Record<string, boolean>>({});
  const [catatanDraft, setCatatanDraft] = useState<Record<string, string>>({});

  const isDraft = documentRole === 'draft_kajian';
  const data = state?.data ?? null;
  const loading = state?.status === 'loading';
  const isHarmonisasiReady = Boolean(isDraft && data && (state?.status === 'sukses' || Array.isArray(data?.temuan)));

  const temuan = useMemo<HarmonisasiTemuan[]>(
    () => (Array.isArray(data?.temuan) ? data.temuan.filter((t) => t && typeof t === 'object' && teksAda(t.pasal_draft)) : []),
    [data]
  );

  // Angka kartu dihitung dari temuan yang tampil mendukung kedua varian (baru/pasal_baru, sama/duplikasi, melengkapi/memperjelas)
  const jumlahPerJenis = useMemo(() => {
    const hitung: Record<string, number> = {
      baru: 0,
      sama: 0,
      menggantikan: 0,
      melengkapi: 0,
      konflik: 0,
    };
    for (const t of temuan) {
      const j = String(t.jenis || '').toLowerCase();
      if (j === 'baru' || j === 'pasal_baru') hitung.baru++;
      else if (j === 'sama' || j === 'duplikasi') hitung.sama++;
      else if (j === 'menggantikan') hitung.menggantikan++;
      else if (j === 'melengkapi' || j === 'memperjelas') hitung.melengkapi++;
      else if (j === 'konflik') hitung.konflik++;
      else hitung[j] = (hitung[j] ?? 0) + 1;
    }
    return hitung;
  }, [temuan]);

  // Rekapitulasi penilaian analis (#71)
  const tanggapanRingkasan = data?.ringkasan?.tanggapan;
  const rekapTanggapan = useMemo(() => {
    if (tanggapanRingkasan && typeof tanggapanRingkasan.valid === 'number') {
      return {
        valid: tanggapanRingkasan.valid ?? 0,
        tidakRelevan: tanggapanRingkasan.tidak_relevan ?? 0,
        belumDinilai: tanggapanRingkasan.belum_dinilai ?? 0,
      };
    }
    let valid = 0;
    let tidakRelevan = 0;
    let belumDinilai = 0;
    for (const t of temuan) {
      const p = t.tanggapan?.penilaian;
      if (p === 'valid') valid++;
      else if (p === 'tidak_relevan') tidakRelevan++;
      else belumDinilai++;
    }
    return { valid, tidakRelevan, belumDinilai };
  }, [tanggapanRingkasan, temuan]);

  // Filter temuan berdasarkan jenis dan penilaian analis
  const temuanTampil = useMemo(() => {
    return temuan.filter((t) => {
      if (filterJenis && filterJenis !== 'semua') {
        const itemStatus = KARTU_STATUS.find((s) => s.key === filterJenis);
        if (itemStatus) {
          const j = String(t.jenis || '').toLowerCase();
          if (!itemStatus.jenisVariants.includes(j)) return false;
        } else if (t.jenis !== filterJenis) {
          return false;
        }
      }
      if (filterPenilaian === 'valid') return t.tanggapan?.penilaian === 'valid';
      if (filterPenilaian === 'tidak_relevan') return t.tanggapan?.penilaian === 'tidak_relevan';
      if (filterPenilaian === 'belum_dinilai') return !t.tanggapan || !t.tanggapan.penilaian;
      return true;
    });
  }, [temuan, filterJenis, filterPenilaian]);

  // US-49 (#71, Weekly #3): telaah berurutan — lompat ke temuan berikutnya yang belum dinilai.
  const [posisiTelaah, setPosisiTelaah] = useState<number>(-1);
  const [sorotIdx, setSorotIdx] = useState<number | null>(null);
  const sorotTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const indeksBelumDinilai = useMemo(
    () => temuanTampil.map((t, i) => (t.tanggapan?.penilaian ? -1 : i)).filter((i) => i >= 0),
    [temuanTampil],
  );
  const keTemuanBerikutnya = () => {
    if (indeksBelumDinilai.length === 0) return;
    const tujuan = indeksBelumDinilai.find((i) => i > posisiTelaah) ?? indeksBelumDinilai[0];
    setPosisiTelaah(tujuan);
    setSorotIdx(tujuan);
    if (sorotTimerRef.current) clearTimeout(sorotTimerRef.current);
    sorotTimerRef.current = setTimeout(() => setSorotIdx(null), 2500);
    document
      .querySelector(`[data-temuan-idx="${tujuan}"]`)
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  };
  useEffect(() => () => {
    if (sorotTimerRef.current) clearTimeout(sorotTimerRef.current);
  }, []);

  const catatanDisaring = ringkasDisaring(data);
  const ringkasan = data?.ringkasan ?? null;

  // Kandidat regulasi pembanding dari response backend atau diturunkan dari temuan pembanding
  const kandidatPembanding = useMemo(() => {
    if (Array.isArray(data?.kandidat) && data.kandidat.length > 0) {
      return data.kandidat;
    }
    if (Array.isArray(data?.temuan)) {
      const map = new Map<string, { document_id?: number; nomor?: string; judul?: string; skor?: number; relasi?: string; pasal_mirip?: string[] }>();
      for (const t of data.temuan) {
        const nom = t.pembanding?.nomor || (typeof t.pembanding?.document_id === 'number' ? `Dokumen #${t.pembanding.document_id}` : null);
        if (nom && !map.has(nom)) {
          const docId = typeof t.pembanding?.document_id === 'number' ? t.pembanding.document_id : undefined;
          const pasalPembanding = t.pembanding?.pasal ? `Pasal ${t.pembanding.pasal}` : undefined;
          map.set(nom, {
            document_id: docId,
            nomor: nom,
            judul: t.pembanding?.nomor ? `Regulasi ${t.pembanding.nomor}` : 'Dokumen Korpus Terkait',
            skor: typeof t.keyakinan === 'number' ? t.keyakinan : 0.88,
            relasi: t.alasan || `Terdapat keterkaitan materi pengaturan dengan ${t.pasal_draft}`,
            pasal_mirip: pasalPembanding ? [pasalPembanding] : undefined,
          });
        }
      }
      return Array.from(map.values());
    }
    return [];
  }, [data]);

  // Tutup dropdown ekspor saat klik di luar
  useEffect(() => {
    function handleClickOutside(event: MouseEvent | globalThis.MouseEvent) {
      if (exportDropdownRef.current && !exportDropdownRef.current.contains(event.target as Node)) {
        setExportOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Auto-dismiss notifikasi toast Catatan Dinas
  useEffect(() => {
    if (!cdToast) return;
    const timer = setTimeout(() => {
      setCdToast(null);
    }, 6000);
    return () => clearTimeout(timer);
  }, [cdToast]);

  // Sinkronisasi tanggapan dari database saat dokumen dimuat tanpa memicu ML
  useEffect(() => {
    if (!documentId || !isDraft || !data?.temuan || data.temuan.length === 0) return;
    let active = true;
    listTanggapanTemuan(documentId)
      .then((records) => {
        if (!active || !records || records.length === 0) return;
        const map = new Map(records.map((r) => [r.kunci_temuan, r]));
        let hasChange = false;
        const updatedTemuan = data.temuan!.map((t) => {
          if (!t.kunci_temuan) return t;
          const rec = map.get(t.kunci_temuan);
          if (rec) {
            if (!t.tanggapan || t.tanggapan.penilaian !== rec.penilaian || t.tanggapan.catatan !== rec.catatan) {
              hasChange = true;
              return {
                ...t,
                tanggapan: {
                  penilaian: rec.penilaian as PenilaianTemuan,
                  catatan: rec.catatan,
                  dinilai_oleh_nama: rec.dinilai_oleh_nama,
                  diperbarui: rec.diperbarui,
                },
              };
            }
          }
          return t;
        });
        if (hasChange) {
          let v = 0;
          let tr = 0;
          let bd = 0;
          for (const item of updatedTemuan) {
            if (item.tanggapan?.penilaian === 'valid') v++;
            else if (item.tanggapan?.penilaian === 'tidak_relevan') tr++;
            else bd++;
          }
          const updatedData: HarmonisasiResponse = {
            ...data,
            temuan: updatedTemuan,
            ringkasan: {
              ...data.ringkasan,
              tanggapan: { valid: v, tidak_relevan: tr, belum_dinilai: bd },
            },
          };
          onUpdateHarmonisasiData?.(updatedData);
        }
      })
      .catch(() => {
        // Abaikan kegagalan jaringan latar belakang
      });
    return () => {
      active = false;
    };
  }, [documentId, isDraft, data, onUpdateHarmonisasiData]);

  const bukaPdf = (e: MouseEvent | KeyboardEvent, p: HarmonisasiPembanding | null | undefined) => {
    e.stopPropagation();
    const target = targetPdf(p);
    if (!target) return;
    setPdfGalat(null);
    const tab = window.open('', '_blank');
    if (tab) tab.document.title = 'Memuat PDF…';
    apiFetchBlob(target.path)
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        const tujuan = target.hash ? `${url}#${target.hash}` : url;
        if (tab && !tab.closed) tab.location.href = tujuan;
        else window.open(tujuan, '_blank');
        setTimeout(() => URL.revokeObjectURL(url), 60000);
      })
      .catch((err: unknown) => {
        if (tab && !tab.closed) tab.close();
        setPdfGalat(err instanceof Error && err.message ? `Gagal membuka PDF pembanding: ${err.message}` : 'Gagal membuka PDF pembanding.');
      });
  };

  // Handler Beri / Perbarui Penilaian Temuan (#71)
  const handleNilai = async (e: MouseEvent, t: HarmonisasiTemuan, penilaian: PenilaianTemuan, fallbackKey?: string) => {
    e.stopPropagation();
    if (!documentId || !isDraft) return;
    const key = fallbackKey || getTemuanKey(t);
    setSavingKunci((prev) => ({ ...prev, [key]: true }));
    setAksiError((prev) => ({ ...prev, [key]: null }));
    try {
      const catatanInput = catatanDraft[key] !== undefined ? catatanDraft[key] : (t.tanggapan?.catatan ?? null);
      const res = await upsertTanggapanTemuan(documentId, {
        temuan: t as unknown as Record<string, unknown>,
        penilaian,
        catatan: catatanInput && catatanInput.trim() !== '' ? catatanInput.trim() : null,
      });

      // Update temuan pada state memori
      t.kunci_temuan = res.kunci_temuan;
      t.tanggapan = {
        penilaian: res.penilaian as PenilaianTemuan,
        catatan: res.catatan,
        dinilai_oleh_nama: res.dinilai_oleh_nama,
        diperbarui: res.diperbarui,
      };

      // Hitung ulang rekap penilaian
      let v = 0;
      let tr = 0;
      let bd = 0;
      for (const item of temuan) {
        if (item.tanggapan?.penilaian === 'valid') v++;
        else if (item.tanggapan?.penilaian === 'tidak_relevan') tr++;
        else bd++;
      }

      const updated: HarmonisasiResponse = {
        ...data!,
        temuan: [...(data!.temuan || [])],
        ringkasan: {
          ...(data!.ringkasan || {}),
          tanggapan: { valid: v, tidak_relevan: tr, belum_dinilai: bd },
        },
      };
      onUpdateHarmonisasiData?.(updated);
      setBukaCatatan((prev) => ({ ...prev, [key]: false }));
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 422 && typeof err.detail === 'object' && (err.detail as Record<string, unknown>)?.code === 'bukan_draft') {
          setAksiError((prev) => ({ ...prev, [key]: 'Hanya dokumen draft kajian yang dapat diberi tanggapan.' }));
        } else {
          setAksiError((prev) => ({ ...prev, [key]: err.message || 'Gagal menyimpan penilaian.' }));
        }
      } else if (err instanceof Error) {
        setAksiError((prev) => ({ ...prev, [key]: err.message }));
      } else {
        setAksiError((prev) => ({ ...prev, [key]: 'Gagal menyimpan penilaian temuan.' }));
      }
    } finally {
      setSavingKunci((prev) => ({ ...prev, [key]: false }));
    }
  };

  // Handler Batalkan Penilaian Temuan (#71)
  const handleBatal = async (e: MouseEvent, t: HarmonisasiTemuan) => {
    e.stopPropagation();
    if (!documentId || !isDraft) return;
    const key = getTemuanKey(t);
    if (!t.kunci_temuan) {
      t.tanggapan = null;
      return;
    }

    setSavingKunci((prev) => ({ ...prev, [key]: true }));
    setAksiError((prev) => ({ ...prev, [key]: null }));
    try {
      await deleteTanggapanTemuan(documentId, t.kunci_temuan);
      t.tanggapan = null;

      // Hitung ulang rekap penilaian
      let v = 0;
      let tr = 0;
      let bd = 0;
      for (const item of temuan) {
        if (item.tanggapan?.penilaian === 'valid') v++;
        else if (item.tanggapan?.penilaian === 'tidak_relevan') tr++;
        else bd++;
      }

      const updated: HarmonisasiResponse = {
        ...data!,
        temuan: [...(data!.temuan || [])],
        ringkasan: {
          ...(data!.ringkasan || {}),
          tanggapan: { valid: v, tidak_relevan: tr, belum_dinilai: bd },
        },
      };
      onUpdateHarmonisasiData?.(updated);
      setCatatanDraft((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setBukaCatatan((prev) => ({ ...prev, [key]: false }));
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setAksiError((prev) => ({ ...prev, [key]: err.message || 'Gagal membatalkan penilaian.' }));
      } else if (err instanceof Error) {
        setAksiError((prev) => ({ ...prev, [key]: err.message }));
      } else {
        setAksiError((prev) => ({ ...prev, [key]: 'Gagal membatalkan penilaian.' }));
      }
    } finally {
      setSavingKunci((prev) => ({ ...prev, [key]: false }));
    }
  };

  // Handler Ekspor Laporan Harmonisasi (#73)
  const handleExport = async (format: HarmonisasiExportFormat) => {
    if (!documentId || exportingFormat !== null) return;
    if (!isDraft) {
      setExportError('Ekspor laporan harmonisasi hanya tersedia untuk dokumen draft kajian.');
      return;
    }
    setExportingFormat(format);
    setExportError(null);
    try {
      const { blob, filename } = await exportHarmonisasi(documentId, format);
      const objectUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objectUrl;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(objectUrl), 10000);
      setExportOpen(false);
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        if (err.status === 404) {
          setExportError('Dokumen ini belum pernah diharmonisasi. Silakan jalankan harmonisasi terlebih dahulu.');
        } else if (err.status === 422) {
          setExportError('Hanya dokumen draft kajian yang dapat diekspor laporan harmonisasinya.');
        } else if (err.status === 403) {
          setExportError('Akses ditolak: Dokumen non-publik memerlukan sesi login aktif.');
        } else {
          setExportError(err.message || 'Gagal mengunduh berkas laporan harmonisasi.');
        }
      } else if (err instanceof Error) {
        setExportError(err.message);
      } else {
        setExportError('Terjadi kendala saat mengekspor laporan harmonisasi.');
      }
    } finally {
      setExportingFormat(null);
    }
  };

  return (
    <div className="space-y-3 font-sans">
      {/* Header & Toolbar */}
      <div className="flex items-center justify-between gap-2 flex-wrap pb-1">
        <div className="min-w-0">
          <h4 className="text-lg font-semibold text-gray-900 tracking-tight">
            Analisa Pembandingan Pasal
          </h4>
          {ringkasan && (
            <p className="text-xs text-gray-500 mt-0.5">
              <span className="font-semibold text-gray-800">{ringkasan.pasal_draft ?? '-'} pasal dalam draf</span> dibandingkan dengan Knowledge Base untuk menemukan kesamaan, perubahan, pelengkapan, dan potensi konflik regulasi.
            </p>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {/* Menu Dropdown Ekspor Laporan (#73) */}
          <div className="relative" ref={exportDropdownRef}>
            <button
              type="button"
              onClick={() => setExportOpen(!exportOpen)}
              disabled={loading || exportingFormat !== null || !isHarmonisasiReady}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-semibold transition cursor-pointer ${!isHarmonisasiReady
                ? 'border-gray-200 bg-gray-50 text-gray-400 cursor-not-allowed opacity-60'
                : exportOpen
                  ? 'border-red-300 bg-red-50 text-red-700'
                  : 'border-gray-200 bg-white text-gray-700 hover:bg-gray-50'
                }`}
              title={
                !isDraft
                  ? 'Ekspor laporan hanya tersedia untuk dokumen draft kajian'
                  : !data
                    ? 'Jalankan harmonisasi terlebih dahulu untuk mengekspor'
                    : 'Ekspor laporan hasil analisa pembandingan (Catatan Dinas, DOCX, XLSX, CSV, JSON)'
              }
            >
              {exportingFormat !== null ? (
                <Loader2 size={11} className="animate-spin text-red-700" />
              ) : (
                <Download size={11} className="text-gray-600" />
              )}
              <span>Ekspor</span>
              <ChevronDown size={11} className={`transition-transform duration-200 ${exportOpen ? 'rotate-180' : ''}`} />
            </button>

            {exportOpen && isDraft && (
              <div className="absolute right-0 mt-1 w-72 sm:w-80 max-w-[calc(100vw-2rem)] bg-white border border-gray-200 rounded-lg shadow-xl z-30 py-1 text-xs animate-in fade-in zoom-in-95 duration-150">
                <div className="px-3 py-1.5 border-b border-gray-100 text-[10px] font-bold text-gray-400 uppercase tracking-wider">
                  Pilih Format Laporan
                </div>

                {/* Opsi 1: Catatan Dinas Resmi OJK */}
                <button
                  type="button"
                  onClick={() => {
                    setExportOpen(false);
                    setIsCdModalOpen(true);
                  }}
                  className="w-full text-left px-3 py-2 hover:bg-red-50/60 flex items-center gap-2.5 text-gray-800 transition cursor-pointer group"
                >
                  <div className="p-1 rounded bg-red-100 text-red-700 group-hover:bg-red-200 shrink-0">
                    <ScrollText size={15} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold block text-xs text-gray-900 group-hover:text-red-900">
                        Catatan Dinas (.docx / .pdf)
                      </span>
                      <span className="px-1.5 py-0.2 rounded text-[9px] font-bold bg-red-100 text-red-700 border border-red-200">
                        Resmi
                      </span>
                    </div>
                    <span className="text-[10px] text-gray-500 block">
                      Dokumen tanggapan berdasarkan hasil harmonisasi.
                    </span>
                  </div>
                </button>

                <div className="border-t border-gray-100 my-1" />

                <button
                  type="button"
                  onClick={() => void handleExport('docx')}
                  disabled={exportingFormat !== null}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 flex items-center gap-2 text-gray-700 transition cursor-pointer disabled:opacity-50"
                >
                  <FileText size={14} className="text-blue-600 shrink-0" />
                  <div className="min-w-0">
                    <span className="font-semibold block text-xs">Dokumen Word (.docx)</span>
                    <span className="text-[10px] text-gray-500">Tabel resmi &amp; penilaian analis</span>
                  </div>
                  {exportingFormat === 'docx' && <Loader2 size={12} className="animate-spin ml-auto text-blue-600" />}
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport('xlsx')}
                  disabled={exportingFormat !== null}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 flex items-center gap-2 text-gray-700 transition cursor-pointer disabled:opacity-50"
                >
                  <FileSpreadsheet size={14} className="text-emerald-600 shrink-0" />
                  <div className="min-w-0">
                    <span className="font-semibold block text-xs">Spreadsheet Excel (.xlsx)</span>
                    <span className="text-[10px] text-gray-500">Tabel analisis &amp; matriks evaluasi</span>
                  </div>
                  {exportingFormat === 'xlsx' && <Loader2 size={12} className="animate-spin ml-auto text-emerald-600" />}
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport('csv')}
                  disabled={exportingFormat !== null}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 flex items-center gap-2 text-gray-700 transition cursor-pointer disabled:opacity-50"
                >
                  <FileSpreadsheet size={14} className="text-emerald-600 shrink-0" />
                  <div className="min-w-0">
                    <span className="font-semibold block text-xs">Tabel Analisis (.csv)</span>
                    <span className="text-[10px] text-gray-500">Berkas spreadsheet UTF-8</span>
                  </div>
                  {exportingFormat === 'csv' && <Loader2 size={12} className="animate-spin ml-auto text-emerald-600" />}
                </button>
                <button
                  type="button"
                  onClick={() => void handleExport('json')}
                  disabled={exportingFormat !== null}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 flex items-center gap-2 text-gray-700 transition cursor-pointer disabled:opacity-50"
                >
                  <FileCode2 size={14} className="text-purple-600 shrink-0" />
                  <div className="min-w-0">
                    <span className="font-semibold block text-xs">Data Terstruktur (.json)</span>
                    <span className="text-[10px] text-gray-500">Metadata &amp; temuan terpadu</span>
                  </div>
                  {exportingFormat === 'json' && <Loader2 size={12} className="animate-spin ml-auto text-purple-600" />}
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => onMuat(true)}
            disabled={loading}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-gray-200 bg-white text-[11px] font-semibold text-gray-700 hover:bg-gray-50 transition cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed shrink-0"
            title="Hitung ulang harmonisasi tanpa cache (segar=true)"
          >
            <RefreshCw size={11} className={loading ? 'animate-spin' : ''} />
            <span>Hitung ulang</span>
          </button>
        </div>
      </div>

      {/* Informasi Dokumen Non-Draft (Read-Only) */}
      {!isDraft && (
        <div className="p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-800 flex items-center gap-2 shadow-2xs">
          <Info size={14} className="text-amber-600 shrink-0" />
          <span>
            Dokumen ini berstatus korpus regulasi eksisting (non-draft). Penandaan temuan dan ekspor laporan harmonisasi hanya tersedia untuk dokumen berstatus draft kajian.
          </span>
        </div>
      )}

      {/* Banner Error Ekspor */}
      {exportError && (
        <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs text-red-800 flex items-start justify-between gap-2 shadow-2xs">
          <div className="flex items-center gap-2">
            <AlertCircle size={14} className="text-red-600 shrink-0 mt-0.5" />
            <span>{exportError}</span>
          </div>
          <button
            type="button"
            onClick={() => setExportError(null)}
            className="text-red-500 hover:text-red-800 text-xs font-bold p-0.5 cursor-pointer"
            title="Tutup pesan"
          >
            ✕
          </button>
        </div>
      )}

      {/* Feedback Toast Catatan Dinas */}
      {cdToast && (
        <div
          role="status"
          className={`p-3 rounded-lg border text-xs flex items-center justify-between gap-2 shadow-2xs transition-all duration-200 ${cdToast.tipe === 'sukses'
            ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
            : 'bg-blue-50 border-blue-200 text-blue-900'
            }`}
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 size={15} className={cdToast.tipe === 'sukses' ? 'text-emerald-600 shrink-0' : 'text-blue-600 shrink-0'} />
            <span className="font-medium">{cdToast.pesan}</span>
          </div>
          <button
            type="button"
            onClick={() => setCdToast(null)}
            className="text-gray-400 hover:text-gray-600 p-0.5 rounded cursor-pointer"
            title="Tutup pemberitahuan"
          >
            ✕
          </button>
        </div>
      )}

      {/* Belum dijalankan */}
      {!state && (
        <EmptyState
          title="Harmonisasi belum dijalankan"
          message="Bandingkan draf ini dengan peraturan di Knowledge Base, per pasal."
          actionLabel="Jalankan harmonisasi"
          onAction={() => onMuat(false)}
        />
      )}

      {/* Loading pertama */}
      {loading && !data && (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-gray-500">
          <Loader2 size={22} className="animate-spin text-red-700" />
          <span className="text-xs font-medium">Membandingkan pasal draf dengan korpus…</span>
          <span className="text-[10px] text-gray-400">Proses ini bisa memakan waktu hingga dua menit.</span>
        </div>
      )}

      {/* Galat tanpa data */}
      {state?.status === 'galat' && !data && state.galat && (
        <ErrorState
          title={state.galat.judul}
          message={state.galat.pesan}
          retryText="Coba lagi"
          onRetry={() => onMuat(false)}
        />
      )}

      {data && (
        <>
          {loading && (
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-gray-50 border border-gray-200 text-[11px] text-gray-600">
              <Loader2 size={12} className="animate-spin text-red-700" />
              <span>Menghitung ulang harmonisasi…</span>
            </div>
          )}
          {state?.status === 'galat' && state.galat && (
            <div className="px-3 py-2 rounded-lg bg-red-50 border border-red-200 text-[11px] text-red-800">
              <strong>{state.galat.judul}.</strong> {state.galat.pesan} Hasil di bawah adalah hasil sebelumnya.
            </div>
          )}

          {/* ========================================================= */}
          {/* COMPACT FILTER BAR (SEMUA FILTER CHIPS DI SEBELAH KIRI)  */}
          {/* ========================================================= */}
          <div className="flex items-center pb-2 border-b border-gray-100">
            <div className="inline-flex items-center p-0.5 bg-gray-100/90 rounded-lg gap-0.5 overflow-x-auto max-w-full">
              {/* Filter Kategori Pembandingan */}
              {KATEGORI_ITEMS.map((item) => {
                const isSemua = item.key === 'semua';
                const count = isSemua ? temuan.length : (jumlahPerJenis[item.key] ?? 0);
                const isAktif = isSemua
                  ? (!filterJenis || filterJenis === 'semua') && filterPenilaian === 'semua'
                  : filterJenis === item.key;

                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => {
                      if (isSemua) {
                        setFilterJenis(null);
                        setFilterPenilaian('semua');
                      } else {
                        setFilterJenis(filterJenis === item.key ? null : item.key);
                      }
                    }}
                    className={`h-8 px-2.5 rounded-md text-xs font-medium transition cursor-pointer flex items-center gap-1.5 whitespace-nowrap ${isAktif
                      ? 'bg-white text-gray-900 font-semibold border border-gray-200/90'
                      : 'text-gray-600 hover:text-gray-900 hover:bg-gray-200/50'
                      }`}
                    title={`Filter kategori ${item.label}`}
                  >
                    <span>{item.label}</span>
                    <span className={`text-[11px] ${isAktif ? 'font-bold text-gray-700' : 'text-gray-400 font-normal'}`}>
                      ({count})
                    </span>
                  </button>
                );
              })}

              {/* Pembatas halus antara Kategori dan Status */}
              <div className="h-4 w-px bg-gray-300 mx-1 shrink-0" aria-hidden="true" />

              {/* Filter Status Penilaian */}
              {STATUS_ITEMS.map((item) => {
                const count = rekapTanggapan[item.countKey];
                const isAktif = filterPenilaian === item.key;

                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => {
                      setFilterPenilaian(isAktif ? 'semua' : item.key);
                    }}
                    className={`h-8 px-2.5 rounded-md text-xs font-medium transition cursor-pointer flex items-center gap-1.5 whitespace-nowrap ${isAktif
                      ? 'bg-white text-gray-900 font-semibold border border-gray-200/90'
                      : 'text-gray-600 hover:text-gray-900 hover:bg-gray-200/50'
                      }`}
                    title={`Filter status ${item.label}`}
                  >
                    <span>{item.label}</span>
                    <span className={`text-[11px] ${isAktif ? 'font-bold text-gray-700' : 'text-gray-400 font-normal'}`}>
                      ({count})
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Rencana Perubahan dan Peringatan Rujukan Dicabut (Section E.1) */}
          {(ringkasan?.rencana_perubahan || (typeof ringkasan?.rujukan_dicabut === 'number' && ringkasan.rujukan_dicabut > 0)) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {ringkasan?.rencana_perubahan && (
                <div className="p-2.5 rounded-lg bg-blue-50/60 border border-blue-200 text-xs text-blue-950 space-y-1">
                  <span className="font-bold text-[10px] uppercase tracking-wider block text-blue-800">
                    Rencana Perubahan Terdeteksi
                  </span>
                  {Array.isArray(ringkasan.rencana_perubahan.diubah) && ringkasan.rencana_perubahan.diubah.length > 0 && (
                    <p className="text-[11px] text-blue-900">Diubah: {ringkasan.rencana_perubahan.diubah.join(', ')}</p>
                  )}
                  {Array.isArray(ringkasan.rencana_perubahan.disisipkan) && ringkasan.rencana_perubahan.disisipkan.length > 0 && (
                    <p className="text-[11px] text-blue-900">Disisipkan: {ringkasan.rencana_perubahan.disisipkan.join(', ')}</p>
                  )}
                  {Array.isArray(ringkasan.rencana_perubahan.dihapus) && ringkasan.rencana_perubahan.dihapus.length > 0 && (
                    <p className="text-[11px] text-blue-900">Dihapus: {ringkasan.rencana_perubahan.dihapus.join(', ')}</p>
                  )}
                </div>
              )}
              {typeof ringkasan?.rujukan_dicabut === 'number' && ringkasan.rujukan_dicabut > 0 && (
                <div className="p-2.5 rounded-lg bg-amber-50/70 border border-amber-200 text-xs text-amber-950 space-y-1">
                  <span className="font-bold text-[10px] uppercase tracking-wider block text-amber-800">
                    Peringatan Rujukan Dicabut
                  </span>
                  <p className="text-[11px] text-amber-900 leading-relaxed">
                    Draf menyebutkan {ringkasan.rujukan_dicabut} peraturan yang berstatus telah dicabut dalam Knowledge Base.
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Baris Status Filter Ringkas */}
          {(Boolean(filterJenis && filterJenis !== 'semua') || filterPenilaian !== 'semua') && (
            <div className="flex items-center justify-between text-xs text-gray-500 py-0.5">
              <span className="text-[11px]">
                Menampilkan <strong className="text-gray-800">{temuanTampil.length}</strong> dari {temuan.length} temuan
                {filterJenis && filterJenis !== 'semua' && (
                  <span> • Kategori: <strong className="text-gray-800 capitalize">{filterJenis}</strong></span>
                )}
                {filterPenilaian !== 'semua' && (
                  <span> • Status: <strong className="text-gray-800">{filterPenilaian.replace('_', ' ')}</strong></span>
                )}
              </span>
              <button
                type="button"
                onClick={() => {
                  setFilterJenis(null);
                  setFilterPenilaian('semua');
                }}
                className="text-[11px] font-semibold text-red-700 hover:underline cursor-pointer"
              >
                Reset filter
              </button>
            </div>
          )}

          {catatanDisaring && (
            <p className="flex items-center gap-1.5 text-[10px] text-gray-500 italic" data-catatan-disaring>
              <Info size={11} className="shrink-0" />
              {catatanDisaring}
            </p>
          )}

          {pdfGalat && (
            <div className="px-3 py-2 rounded-lg bg-red-50 border border-red-200 text-[11px] text-red-800 flex justify-between gap-2">
              <span>{pdfGalat}</span>
              <button type="button" onClick={() => setPdfGalat(null)} className="font-bold cursor-pointer" title="Tutup">✕</button>
            </div>
          )}

          {/* Regulasi Terkait dalam Knowledge Base (Dipindahkan dari kartu temuan individual) */}
          {kandidatPembanding.length > 0 && (
            <details className="group rounded-xl border border-gray-200 bg-gray-50/70 p-3 text-xs space-y-2">
              <summary className="flex items-center justify-between cursor-pointer select-none font-semibold text-gray-800 hover:text-gray-900">
                <span className="flex items-center gap-2">
                  <Layers size={14} className="text-gray-500 shrink-0" />
                  <span>Regulasi Terkait dalam Knowledge Base ({kandidatPembanding.length})</span>
                </span>
                <ChevronDown size={14} className="text-gray-400 group-open:rotate-180 transition-transform shrink-0" />
              </summary>
              <p className="text-[11px] text-gray-500">
                Dokumen regulasi dalam korpus yang terdeteksi memiliki relevansi topik dengan materi draf ini.
              </p>
              <div className="divide-y divide-gray-200 rounded-lg border border-gray-200 bg-white overflow-hidden">
                {kandidatPembanding.slice(0, 5).map((k, kIdx) => {
                  // Skor relevansi dari layanan analisa bisa melebihi 1 (skor gabungan internal);
                  // tampilan dibatasi 0-100% agar tidak membingungkan (temuan UAT Fase 3-4 No 2)
                  const skorPersen =
                    typeof k.skor === 'number' && Number.isFinite(k.skor)
                      ? Math.min(100, Math.max(0, Math.round(k.skor * 100)))
                      : null;
                  const judulTeks = k.judul || ('nomor' in k ? String((k as { nomor?: string }).nomor || '') : '') || 'Dokumen Korpus';
                  const docId = k.document_id || (k as { doc_id?: number }).doc_id;
                  return (
                    <div key={docId || kIdx} className="p-2.5 flex items-start justify-between gap-3 text-xs">
                      <div className="min-w-0 flex-1 space-y-1">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-semibold text-gray-900">{judulTeks}</span>
                          {skorPersen !== null && (
                            <span
                              className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200"
                              title="Perkiraan kemiripan topik dokumen ini dengan draf, dibatasi maksimal 100%"
                            >
                              Relevansi Dokumen: {skorPersen}%
                            </span>
                          )}
                          {docId && (
                            <a
                              href={`#/knowledge/detail/${docId}`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-xs text-red-700 hover:underline inline-flex items-center gap-0.5 font-medium ml-1"
                              title="Buka dokumen di Knowledge Base"
                            >
                              <span>Lihat di KB</span>
                              <ExternalLink size={11} />
                            </a>
                          )}
                        </div>
                        {k.relasi && <p className="text-xs text-gray-600 line-clamp-2 leading-relaxed">{k.relasi}</p>}
                      </div>
                      {Array.isArray(k.pasal_mirip) && k.pasal_mirip.length > 0 && (
                        <div className="shrink-0 text-right">
                          <span className="text-[11px] text-gray-500 block mb-0.5">Pasal terkait</span>
                          <span className="text-xs text-gray-700 bg-gray-100 px-1.5 py-0.5 rounded">
                            {k.pasal_mirip.join(', ')}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </details>
          )}

          {/* Daftar temuan */}
          {temuan.length === 0 ? (
            <EmptyState
              title="Tidak ada temuan"
              message="Layanan analisa tidak menemukan pasal draf yang perlu dibandingkan dengan korpus yang dapat Anda akses."
            />
          ) : temuanTampil.length === 0 ? (
            <EmptyState
              title="Tidak ada temuan yang cocok"
              message="Tidak ada temuan dengan kombinasi filter jenis dan penilaian yang dipilih."
              actionLabel="Tampilkan semua"
              onAction={() => {
                setFilterJenis(null);
                setFilterPenilaian('semua');
              }}
            />
          ) : (
            <>
            {isDraft && (
              <div className="flex items-center justify-between gap-2 text-[11px] text-gray-600 py-0.5">
                <span>
                  {indeksBelumDinilai.length > 0 ? (
                    <><strong className="text-gray-800">{indeksBelumDinilai.length}</strong> temuan belum dinilai</>
                  ) : (
                    'Semua temuan yang tampil sudah dinilai'
                  )}
                </span>
                <button
                  type="button"
                  data-testid="temuan-berikutnya"
                  onClick={keTemuanBerikutnya}
                  disabled={indeksBelumDinilai.length === 0}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-gray-300 bg-white font-semibold text-gray-700 hover:bg-gray-50 disabled:opacity-50 disabled:cursor-not-allowed transition"
                  title="Gulir ke temuan berikutnya yang belum dinilai"
                >
                  Temuan berikutnya
                  <ChevronRight size={13} />
                </button>
              </div>
            )}
            <ul data-testid="daftar-temuan-list" className="space-y-3">
              {temuanTampil.map((t, idx) => {
                const warna = KELAS_WARNA[warnaTemuan(t)];
                const pdf = targetPdf(t.pembanding);
                const perbedaan = Array.isArray(t.perbedaan) ? t.perbedaan.filter(teksAda) : [];
                const keyakinan = typeof t.keyakinan === 'number' && !isNaN(t.keyakinan) ? Math.round(t.keyakinan * 100) : null;
                const baku = t.klausul_baku === true;
                const cardKey = getTemuanKey(t, idx);
                const isSaving = Boolean(savingKunci[cardKey]);
                const errorPesan = aksiError[cardKey];
                const editorCatatanTerbuka = Boolean(bukaCatatan[cardKey]);
                const catatanTeks = catatanDraft[cardKey] !== undefined ? catatanDraft[cardKey] : (t.tanggapan?.catatan ?? '');
                const penilaianAktif = t.tanggapan?.penilaian;

                return (
                  <li key={cardKey} data-temuan-idx={idx}>
                    <div
                      className={`p-4 rounded-xl border border-gray-200 bg-white hover:border-gray-300 transition space-y-3.5 text-xs shadow-xs min-w-0 overflow-hidden ${baku ? 'opacity-75' : ''} ${sorotIdx === idx ? 'ring-2 ring-red-300' : ''}`}
                    >
                      {/* ========================================================= */}
                      {/* ZONA A: INFORMASI UTAMA (Always visible) */}
                      {/* ========================================================= */}
                      <div className="space-y-3 min-w-0">
                        {/* Header: Nomor Pasal, Badge Kategori, Confidence */}
                        <div className="flex items-center justify-between gap-2 min-w-0">
                          <div className="flex items-center gap-2.5 min-w-0 flex-1">
                            <span className="text-base font-semibold text-gray-900 truncate">
                              {t.pasal_draft}
                            </span>
                            <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border shrink-0 ${warna.badge}`}>
                              {labelTemuan(t)}
                            </span>
                          </div>
                          {(keyakinan !== null || teksAda(t.tingkat)) && (
                            <span className="text-xs font-medium text-gray-500 shrink-0">
                              {keyakinan !== null ? `Keyakinan: ${keyakinan}%` : ''}
                              {keyakinan !== null && teksAda(t.tingkat) ? ' · ' : ''}
                              {teksAda(t.tingkat) ? t.tingkat : ''}
                            </span>
                          )}
                        </div>

                        {/* Alasan Temuan */}
                        <div className="space-y-1">
                          <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider block">
                            Alasan Temuan
                          </span>
                          {teksAda(t.alasan) && (
                            <p className="text-sm font-normal text-gray-800 leading-relaxed break-words">
                              {t.alasan}
                            </p>
                          )}
                          {baku && (
                            <p className="text-xs italic text-gray-500">
                              Klausul baku: redaksi serupa umum di banyak peraturan, keyakinan diturunkan.
                            </p>
                          )}
                        </div>

                        {/* Regulasi Pembanding Utama (Compact - Quotes dipindahkan ke Zona B) */}
                        {t.pembanding && (teksAda(t.pembanding.nomor) || teksAda(t.pembanding.judul) || teksAda(t.pembanding.pasal) || typeof t.pembanding.document_id === 'number') && (
                          <div className="p-3 rounded-lg bg-gray-50/80 border border-gray-200/90 space-y-1.5 min-w-0">
                            <div className="flex items-start justify-between gap-2 min-w-0">
                              <div className="min-w-0 flex-1 space-y-1">
                                <div className="flex items-center gap-2 flex-wrap">
                                  <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider block">
                                    Pembanding
                                  </span>
                                  {teksAda(t.pembanding.nomor) && (
                                    <span className="text-xs font-semibold text-gray-700 bg-gray-200/80 px-2 py-0.5 rounded truncate max-w-full">
                                      {t.pembanding.nomor}
                                    </span>
                                  )}
                                  {teksAda(t.pembanding.status) && (
                                    <span className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border shrink-0 ${kelasBadgeStatusKeberlakuan(t.pembanding.status)}`}>
                                      {labelStatusKeberlakuan(t.pembanding.status)}
                                    </span>
                                  )}
                                </div>
                                <span className="font-semibold text-gray-900 block text-sm break-words" title={teksAda(t.pembanding.judul) ? t.pembanding.judul : undefined}>
                                  {teksAda(t.pembanding.judul) ? t.pembanding.judul : 'Dokumen Korpus Terkait'}
                                </span>
                                {(teksAda(t.pembanding.pasal) || typeof t.pembanding.halaman === 'number') && (
                                  <span className="text-xs font-medium text-gray-600 block">
                                    {teksAda(t.pembanding.pasal) ? `Pasal ${t.pembanding.pasal}` : ''}
                                    {typeof t.pembanding.halaman === 'number' ? ` · Hal. ${t.pembanding.halaman}` : ''}
                                  </span>
                                )}
                              </div>
                              {pdf && (
                                <button
                                  type="button"
                                  onClick={(e) => bukaPdf(e, t.pembanding)}
                                  onKeyDown={(e) => e.stopPropagation()}
                                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-red-700 hover:text-red-800 hover:underline shrink-0 cursor-pointer pt-0.5"
                                  title="Buka PDF pembanding pada halaman terkait"
                                >
                                  <ExternalLink size={13} />
                                  <span>Buka PDF</span>
                                </button>
                              )}
                            </div>
                          </div>
                        )}

                        {/* Perbedaan Pengaturan */}
                        {perbedaan.length > 0 && (
                          <div className="space-y-1">
                            <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider block">
                              Perbedaan Pengaturan
                            </span>
                            <ul className="list-disc pl-4 text-xs text-gray-700 space-y-0.5 break-words">
                              {perbedaan.map((p, pIdx) => (
                                <li key={pIdx}>{p}</li>
                              ))}
                            </ul>
                          </div>
                        )}
                      </div>

                      {/* ========================================================= */}
                      {/* ZONA B: DETAIL PENDUKUNG (Expandable Accordions) */}
                      {/* ========================================================= */}
                      {((teksAda(t.kutipan_draft) || teksAda(t.pembanding?.kutipan)) || (Array.isArray(t.alternatif) && t.alternatif.length > 0)) && (
                        <div className="space-y-2 pt-1">
                          {/* Accordion 1: Bandingkan Teks Pasal */}
                          {(teksAda(t.kutipan_draft) || teksAda(t.pembanding?.kutipan)) && (
                            <details className="group border border-gray-200 rounded-lg overflow-hidden bg-white text-xs">
                              <summary className="flex items-center justify-between px-3 py-2 cursor-pointer bg-gray-50/80 hover:bg-gray-100/80 text-xs font-medium text-gray-700 select-none transition">
                                <span className="flex items-center gap-2">
                                  <FileText size={13} className="text-gray-500 shrink-0" />
                                  <span className="font-semibold text-gray-800">Bandingkan Teks Pasal</span>
                                </span>
                                <ChevronDown size={14} className="text-gray-400 group-open:rotate-180 transition-transform shrink-0" />
                              </summary>
                              <div className="p-3 space-y-3 bg-white border-t border-gray-100 divide-y divide-gray-100">
                                {teksAda(t.kutipan_draft) && (
                                  <div className="space-y-1">
                                    <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                                      Teks Draf ({t.pasal_draft})
                                    </span>
                                    <blockquote className="text-[13px] text-gray-700 font-sans leading-relaxed border-l-2 border-gray-300 pl-3 py-1 whitespace-pre-wrap break-words bg-gray-50/50 rounded-r">
                                      {t.kutipan_draft}
                                    </blockquote>
                                  </div>
                                )}
                                {teksAda(t.pembanding?.kutipan) && (
                                  <div className={`${teksAda(t.kutipan_draft) ? 'pt-3 ' : ''}space-y-1`}>
                                    <span className="text-[11px] font-semibold text-gray-500 uppercase tracking-wider block">
                                      Teks Pembanding ({teksAda(t.pembanding?.pasal) ? `Pasal ${t.pembanding.pasal}` : (teksAda(t.pembanding?.nomor) ? t.pembanding.nomor : 'Pembanding')})
                                    </span>
                                    <blockquote className="text-[13px] text-gray-700 font-sans leading-relaxed border-l-2 border-gray-300 pl-3 py-1 whitespace-pre-wrap break-words bg-gray-50/50 rounded-r">
                                      {t.pembanding.kutipan}
                                    </blockquote>
                                  </div>
                                )}
                              </div>
                            </details>
                          )}

                          {/* Accordion 2: Alternatif Pasal Serupa */}
                          {Array.isArray(t.alternatif) && t.alternatif.length > 0 && (
                            <details className="group border border-gray-200 rounded-lg overflow-hidden bg-white text-xs">
                              <summary className="flex items-center justify-between px-3 py-2 cursor-pointer bg-gray-50/80 hover:bg-gray-100/80 text-xs font-medium text-gray-700 select-none transition">
                                <span className="flex items-center gap-2">
                                  <Layers size={13} className="text-gray-500 shrink-0" />
                                  <span className="font-semibold text-gray-800">
                                    Alternatif Pasal Serupa ({t.alternatif.length})
                                  </span>
                                </span>
                                <ChevronDown size={14} className="text-gray-400 group-open:rotate-180 transition-transform shrink-0" />
                              </summary>
                              <div className="p-2.5 space-y-1.5 bg-gray-50/50 border-t border-gray-100">
                                {t.alternatif.map((alt, aIdx) => (
                                  <div
                                    key={aIdx}
                                    className="flex items-center justify-between p-2 rounded-md bg-white border border-gray-200 text-xs gap-2"
                                  >
                                    <div className="min-w-0 flex-1">
                                      <span className="font-medium text-gray-800 block truncate">
                                        {alt.judul ? `${alt.judul} — ` : ''}{alt.pasal || 'Pasal'}
                                      </span>
                                    </div>
                                    {typeof alt.kemiripan === 'number' && (
                                      <span className="text-xs font-medium text-gray-600 bg-gray-100 px-2 py-0.5 rounded shrink-0">
                                        Kemiripan Teks: {Math.round(alt.kemiripan * 100)}%
                                      </span>
                                    )}
                                  </div>
                                ))}
                              </div>
                            </details>
                          )}
                        </div>
                      )}

                      {/* ========================================================= */}
                      {/* ZONA C: AKSI PENILAIAN ANALIS (Always visible at bottom) */}
                      {/* ========================================================= */}
                      <div
                        className="pt-3 mt-1 border-t border-gray-100 flex flex-col gap-2.5 min-w-0"
                        onClick={(e) => e.stopPropagation()}
                        onKeyDown={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center justify-between gap-2 flex-wrap min-w-0">
                          {/* Indikator Status Penilaian */}
                          <div className="flex items-center gap-1.5 min-w-0 shrink-0">
                            {penilaianAktif === 'valid' ? (
                              <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-300">
                                <CheckCircle2 size={13} />
                                <span>Valid</span>
                              </span>
                            ) : penilaianAktif === 'tidak_relevan' ? (
                              <span className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-100 text-slate-700 border border-slate-300">
                                <XCircle size={13} />
                                <span>Tidak Relevan</span>
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full bg-amber-50 text-amber-700 border border-amber-200">
                                <HelpCircle size={13} />
                                <span>Belum Dinilai</span>
                              </span>
                            )}

                            {isSaving && <Loader2 size={13} className="animate-spin text-red-700 ml-1" />}
                          </div>

                          {/* Tombol Aksi Penilaian */}
                          <div className="flex items-center gap-2 flex-wrap shrink-0">
                            {!isDraft ? (
                              <span className="text-xs text-gray-400 italic">Non-draft (read-only)</span>
                            ) : (
                              <>
                                {/* Tombol Valid */}
                                <button
                                  type="button"
                                  onClick={(e) => void handleNilai(e, t, 'valid', cardKey)}
                                  disabled={isSaving}
                                  className={`h-8 px-3 rounded-md text-xs font-semibold transition cursor-pointer disabled:opacity-50 shrink-0 inline-flex items-center gap-1.5 ${penilaianAktif === 'valid'
                                    ? 'bg-emerald-600 text-white shadow-2xs font-bold'
                                    : 'bg-white border border-emerald-300 text-emerald-700 hover:bg-emerald-50'
                                    }`}
                                  title="Tandai temuan ini sebagai Valid"
                                >
                                  <CheckCircle2 size={13} />
                                  <span>Valid</span>
                                </button>

                                {/* Tombol Tidak Relevan */}
                                <button
                                  type="button"
                                  onClick={(e) => void handleNilai(e, t, 'tidak_relevan', cardKey)}
                                  disabled={isSaving}
                                  className={`h-8 px-3 rounded-md text-xs font-semibold transition cursor-pointer disabled:opacity-50 shrink-0 inline-flex items-center gap-1.5 ${penilaianAktif === 'tidak_relevan'
                                    ? 'bg-slate-700 text-white shadow-2xs font-bold'
                                    : 'bg-white border border-slate-300 text-slate-700 hover:bg-slate-50'
                                    }`}
                                  title="Tandai temuan ini sebagai Tidak Relevan"
                                >
                                  <XCircle size={13} />
                                  <span>Tidak Relevan</span>
                                </button>

                                {/* Tombol Toggle Catatan */}
                                <button
                                  type="button"
                                  onClick={() =>
                                    setBukaCatatan((prev) => ({
                                      ...prev,
                                      [cardKey]: !prev[cardKey],
                                    }))
                                  }
                                  className={`h-8 px-2.5 rounded-md text-xs border transition cursor-pointer shrink-0 inline-flex items-center gap-1.5 ${t.tanggapan?.catatan || editorCatatanTerbuka
                                    ? 'border-gray-300 bg-gray-100 text-gray-800'
                                    : 'border-gray-200 bg-white text-gray-500 hover:bg-gray-50'
                                    }`}
                                  title={t.tanggapan?.catatan ? 'Edit catatan analis' : 'Tambah catatan analis'}
                                >
                                  <MessageSquare size={13} />
                                  <span className="hidden sm:inline">Catatan</span>
                                </button>

                                {/* Tombol Batalkan Penilaian */}
                                {penilaianAktif && (
                                  <button
                                    type="button"
                                    onClick={(e) => void handleBatal(e, t)}
                                    disabled={isSaving}
                                    className="h-8 px-2 text-xs font-medium text-gray-500 hover:text-red-700 hover:underline transition cursor-pointer disabled:opacity-50 shrink-0 inline-flex items-center"
                                    title="Batalkan penandaan temuan ini"
                                  >
                                    Batalkan
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                        </div>

                        {/* Catatan Tersimpan (Saat editor tertutup) */}
                        {!editorCatatanTerbuka && t.tanggapan?.catatan && (
                          <div className="bg-gray-50 rounded-lg p-2.5 text-xs text-gray-700 border border-gray-200 space-y-1">
                            <span className="font-semibold text-gray-700 block text-xs">Catatan Analis:</span>
                            <p className="whitespace-pre-wrap leading-relaxed">{t.tanggapan.catatan}</p>
                          </div>
                        )}

                        {/* Editor Input Catatan Opsional */}
                        {editorCatatanTerbuka && isDraft && (
                          <div className="bg-gray-50 p-3 rounded-lg border border-gray-200 space-y-2 animate-in fade-in duration-150">
                            <div className="flex items-center justify-between text-xs text-gray-500">
                              <span className="font-semibold text-gray-700">Catatan Analis (Opsional)</span>
                              <span className={catatanTeks.length > 1900 ? 'text-amber-600 font-bold' : ''}>
                                {catatanTeks.length}/2000
                              </span>
                            </div>
                            <textarea
                              rows={3}
                              maxLength={2000}
                              value={catatanTeks}
                              onChange={(e) =>
                                setCatatanDraft((prev) => ({
                                  ...prev,
                                  [cardKey]: e.target.value,
                                }))
                              }
                              placeholder="Tuliskan catatan atau justifikasi analis..."
                              className="w-full text-xs p-2.5 bg-white border border-gray-200 rounded-md focus:outline-none focus:ring-1 focus:ring-red-700 focus:border-red-700 resize-y"
                            />
                            {!penilaianAktif && (
                              <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-md px-2.5 py-1.5">
                                Nilai temuan dulu (Valid / Tidak Relevan) untuk menyimpan catatan.
                              </p>
                            )}
                            <div className="flex items-center justify-end gap-2">
                              <button
                                type="button"
                                onClick={() =>
                                  setBukaCatatan((prev) => ({
                                    ...prev,
                                    [cardKey]: false,
                                  }))
                                }
                                className="h-8 px-3 text-xs text-gray-600 hover:bg-gray-200 rounded-md transition cursor-pointer"
                              >
                                Batal
                              </button>
                              <button
                                type="button"
                                disabled={isSaving || !penilaianAktif}
                                onClick={(e) => void handleNilai(e, t, (penilaianAktif as PenilaianTemuan) || 'valid', cardKey)}
                                className="h-8 px-3 text-xs bg-red-700 hover:bg-red-800 text-white font-semibold rounded-md shadow-2xs transition cursor-pointer disabled:opacity-50"
                                title={!penilaianAktif ? 'Pilih Valid atau Tidak Relevan terlebih dahulu' : 'Simpan catatan'}
                              >
                                {isSaving ? 'Menyimpan...' : 'Simpan Catatan'}
                              </button>
                            </div>
                          </div>
                        )}

                        {/* Metadata Penilai & Waktu Pembaruan */}
                        {t.tanggapan && (t.tanggapan.dinilai_oleh_nama || t.tanggapan.diperbarui) && (
                          <div className="flex items-center gap-3 text-[11px] text-gray-500">
                            {t.tanggapan.dinilai_oleh_nama && (
                              <span className="flex items-center gap-1.5">
                                <User size={11} />
                                <span>{t.tanggapan.dinilai_oleh_nama}</span>
                              </span>
                            )}
                            {t.tanggapan.diperbarui && (
                              <span className="flex items-center gap-1.5">
                                <Clock size={11} />
                                <span>{new Date(t.tanggapan.diperbarui).toLocaleString('id-ID')}</span>
                              </span>
                            )}
                          </div>
                        )}

                        {/* Error Aksi Temuan */}
                        {errorPesan && (
                          <div className="p-2 rounded-md bg-red-50 border border-red-200 text-xs text-red-700 flex items-center justify-between">
                            <span>{errorPesan}</span>
                            <button
                              type="button"
                              onClick={() => setAksiError((prev) => ({ ...prev, [cardKey]: null }))}
                              className="font-bold text-red-700 ml-1 cursor-pointer"
                            >
                              ✕
                            </button>
                          </div>
                        )}
                      </div>

                      {!isJenisTemuan(t.jenis) && (
                        <p className="text-[10px] text-gray-400 flex items-center gap-1">
                          <FileText size={10} /> Jenis temuan tidak dikenal: {String(t.jenis)}
                        </p>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
            </>
          )}

          {/* Peraturan Rujukan Eksplisit & Status Keberlakuan (Section E.7) */}
          {Array.isArray(data.rujukan) && data.rujukan.length > 0 && (
            <div className="p-3.5 bg-white rounded-xl border border-gray-200 shadow-2xs space-y-2 mt-3">
              <span className="text-[11px] font-bold text-gray-800 uppercase tracking-wider block">
                Peraturan yang Disebut dalam Draf &amp; Status Keberlakuan
              </span>
              <div className="divide-y divide-gray-100">
                {data.rujukan.map((r, rIdx) => {
                  // relasi = perlakuan draf terhadap peraturan itu; status = keberlakuannya saat ini di KB
                  const relasi = labelRelasiDraf(r.relasi);
                  return (
                    <div key={rIdx} className="py-2 flex items-center justify-between text-xs gap-2">
                      <div className="min-w-0">
                        <span className="font-semibold text-gray-900">{r.teks || formatKunciRelasi(r.key)}</span>
                        {relasi && <span className="text-[10px] text-gray-500 ml-2 italic">({relasi})</span>}
                      </div>
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold border shrink-0 ${kelasBadgeStatusKeberlakuan(r.status)}`}
                        title="Status keberlakuan peraturan ini saat ini di Knowledge Base"
                      >
                        {r.status ? `Saat ini: ${labelStatusKeberlakuan(r.status)}` : 'Status belum diketahui'}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Rekomendasi Sistem (Section E.8) + rekap penilaian analis, sama dengan isi ekspor (temuan UAT 3.16) */}
          {((Array.isArray(data.rekomendasi) && data.rekomendasi.length > 0) || temuan.length > 0) && (
            <div className="p-3.5 bg-blue-50/40 rounded-xl border border-blue-200 text-xs text-blue-900 space-y-1.5 mt-3">
              <span className="text-[10px] font-bold text-blue-800 uppercase tracking-wider block">
                Rekomendasi Hasil Analisa
              </span>
              {Array.isArray(data.rekomendasi) && data.rekomendasi.length > 0 && (
                <ul className="list-disc pl-4 space-y-1 text-gray-700">
                  {data.rekomendasi.map((rek, rekIdx) => (
                    <li key={rekIdx} className="leading-relaxed">{rek}</li>
                  ))}
                </ul>
              )}
              {temuan.length > 0 && (
                <div className="pt-2 mt-1 border-t border-blue-200/70 space-y-0.5 text-gray-700">
                  <p>
                    <span className="font-semibold text-blue-900">Rekap penilaian analis:</span> Valid{' '}
                    {rekapTanggapan.valid}, Tidak Relevan {rekapTanggapan.tidakRelevan}, Belum Dinilai{' '}
                    {rekapTanggapan.belumDinilai}
                  </p>
                  <p>
                    <span className="font-semibold text-blue-900">{jumlahPerJenis.melengkapi}</span> temuan Melengkapi
                  </p>
                </div>
              )}
            </div>
          )}

          {teksAda(data.catatan) && (
            <div className="pt-2.5 mt-3 border-t border-gray-100 flex items-center gap-2 text-amber-800 text-[10px] font-medium">
              <span className="px-1.5 py-0.5 rounded bg-amber-100 font-bold uppercase tracking-wider border border-amber-200 shrink-0">
                Draft / Rekomendasi
              </span>
              <p className="leading-snug">{data.catatan}</p>
            </div>
          )}
        </>
      )}

      {/* Modal Form Ekspor Catatan Dinas */}
      {documentId && (
        <CatatanDinasModal
          isOpen={isCdModalOpen}
          onClose={() => setIsCdModalOpen(false)}
          documentId={documentId}
          documentTitle={data?.draft?.judul ?? null}
          belumDinilaiCount={rekapTanggapan.belumDinilai}
          onSuccess={(result, format, pakaiAi) => {
            let pesan = `Catatan Dinas (${format.toUpperCase()}) berhasil diunduh.`;
            if (result.aiStatus === 'dipakai') {
              pesan = `Catatan Dinas (${format.toUpperCase()}) berhasil diunduh dengan narasi AI.`;
            } else if (result.aiStatus === 'tidak_tersedia' && pakaiAi) {
              pesan = `Catatan Dinas (${format.toUpperCase()}) berhasil diunduh. Narasi AI belum tersedia di sistem.`;
            }
            setCdToast({
              tipe: 'sukses',
              pesan,
            });
          }}
        />
      )}
    </div>
  );
}
