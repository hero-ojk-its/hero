import { useState, useEffect, useMemo, useRef, useId, useLayoutEffect } from 'react';
import {
  Search,
  FileText,
  Globe,
  Cloud,
  ChevronDown,
  CheckCircle,
  UploadCloud,
  FolderOpen,
  Folder,
  FolderTree,
  ChevronLeft,
  ChevronRight,
  Info,
  ArrowUpDown,
  Paperclip,
} from 'lucide-react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import AppBreadcrumb from '../components/common/AppBreadcrumb';

import { regulasiData } from '../data/regulasiData';
import type { RegulasiItem } from '../data/regulasiData';
import {
  isApiConfigured,
  apiFetch,
  buildQueryString,
  adaptDocumentToDetail,
  labelLampiran,
} from '../lib/api';
import { useFetch } from '../lib/useFetch';
import {
  STATUS_KEBERLAKUAN_OPSI,
  gayaStatusKeberlakuan,
  labelStatusKeberlakuan,
  normalisasiStatusKeberlakuan,
} from '../lib/labelStatus';
import type {
  DocumentItem,
  DocumentsResponse,
  CategoryNode,
  DashboardSummaryResponse,
} from '../lib/api';
import { LoadingState } from '../components/LoadingState';
import { ErrorState } from '../components/ErrorState';
import { EmptyState } from '../components/EmptyState';
import { BIDANG_BAKU, cariKodeBidang, labelBidang } from '../lib/bidang';

// Opsi statis untuk mode contoh (fallback regulasiData)
const fallbackFilterOptions: Record<string, string[]> = {
  Kategori: ['Semua Kategori', 'Perbankan', 'Pasar Modal', 'Fintech', 'Asuransi', 'Tata Kelola IT & AI', 'Lainnya'],
  Jenis: ['Semua Jenis', 'POJK', 'PDK', 'SEDK', 'SEOJK'],
  Tahun: ['Semua Tahun', '2026', '2025', '2024', '2023', '2022'],
  Bidang: ['Semua Bidang', 'Perbankan', 'Pasar Modal', 'Fintech', 'Asuransi', 'Tata Kelola IT & AI', 'Lainnya'],
  Sumber: ['Semua Sumber', 'Scraping', 'Folder Lokal', 'OneDrive', 'Upload Manual'],
};

/** Penanda "semua status"; nilai lain pada filter status selalu nilai enum backend */
const SEMUA_STATUS = 'Semua Status';

/**
 * Pengurutan daftar KB (param `sort` GET /api/v1/documents/, lihat SearchSort backend).
 * `null` = otomatis: Relevansi saat ada kata kunci, selain itu Terakhir ditambahkan.
 */
type UrutanKB =
  | 'created_desc'
  | 'created_asc'
  | 'release_date_desc'
  | 'release_date_asc'
  | 'title_asc'
  | 'relevance';

const LABEL_URUTAN: Record<UrutanKB, string> = {
  relevance: 'Relevansi',
  created_desc: 'Terakhir ditambahkan',
  created_asc: 'Pertama ditambahkan',
  release_date_desc: 'Tanggal terbit (terbaru)',
  release_date_asc: 'Tanggal terbit (terlama)',
  title_asc: 'Judul A–Z',
};

const URUTAN_TANPA_KATA_KUNCI: UrutanKB[] = [
  'created_desc',
  'created_asc',
  'release_date_desc',
  'release_date_asc',
  'title_asc',
];

function urutanDariParam(nilai: string | null): UrutanKB | null {
  return nilai && Object.prototype.hasOwnProperty.call(LABEL_URUTAN, nilai) ? (nilai as UrutanKB) : null;
}

/** Relevansi hanya berarti bila ada kata kunci; tanpa kata kunci kembali ke Terakhir ditambahkan */
function urutanEfektif(pilihan: UrutanKB | null, adaKataKunci: boolean): UrutanKB {
  if (pilihan === null) return adaKataKunci ? 'relevance' : 'created_desc';
  if (pilihan === 'relevance' && !adaKataKunci) return 'created_desc';
  return pilihan;
}
/**
 * Opsi khusus "Perlu koreksi" (temuan UAT #19, skenario 1.16): bukan status keberlakuan,
 * melainkan status pemrosesan — dikirim sebagai `processing_status=perlu_koreksi`.
 */
const PERLU_KOREKSI = 'perlu_koreksi';
const statusOptions: readonly string[] = [SEMUA_STATUS, ...STATUS_KEBERLAKUAN_OPSI, PERLU_KOREKSI];
const labelOpsiStatus = (nilai: string) =>
  nilai === SEMUA_STATUS ? SEMUA_STATUS : nilai === PERLU_KOREKSI ? 'Perlu koreksi metadata' : labelStatusKeberlakuan(nilai);
/** Param URL (?status_keberlakuan= dari Dashboard, termasuk label lama "aktif") -> nilai enum */
const statusDariParam = (param: string | null) => (param ? normalisasiStatusKeberlakuan(param) ?? SEMUA_STATUS : SEMUA_STATUS);

interface FlatCategory {
  id: number;
  name: string;
  path: string;
  depth: number;
  count: number;
}

function flattenCategories(nodes: CategoryNode[], depth = 0, parentPath = ''): FlatCategory[] {
  const result: FlatCategory[] = [];
  for (const node of nodes) {
    const currentPath = parentPath ? `${parentPath} / ${node.name}` : node.name;
    result.push({
      id: node.id,
      name: node.name,
      path: currentPath,
      depth,
      count: node.total_document_count,
    });
    if (node.children && node.children.length > 0) {
      result.push(...flattenCategories(node.children, depth + 1, currentPath));
    }
  }
  return result;
}

export default function KnowledgeBase() {
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  // Lampiran (Abstrak/FAQ/Lampiran) disembunyikan secara bawaan agar jumlah daftar sama dengan jumlah
  // regulasi di Dashboard dan judul halaman (backend #292). Pilihan disimpan di URL (?lampiran=tampil).
  const tampilkanLampiran = searchParams.get('lampiran') === 'tampil';
  const setTampilkanLampiran = (tampil: boolean) => {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (tampil) next.set('lampiran', 'tampil');
        else next.delete('lampiran');
        return next;
      },
      { replace: true }
    );
    setCurrentPage(1);
  };

  const initialQ = searchParams.get('q') || '';
  const initialJenis = searchParams.get('regulation_type') || searchParams.get('jenis') || 'Semua Jenis';
  const initialTahun = searchParams.get('year') || searchParams.get('tahun') || 'Semua Tahun';
  const initialCategoryIdParam = searchParams.get('category_id') || searchParams.get('kategori');
  const initialStatusParam = searchParams.get('status_keberlakuan') || searchParams.get('status');

  const initialStatus = statusDariParam(initialStatusParam);

  const initialCategoryIdNum =
    initialCategoryIdParam && !isNaN(Number(initialCategoryIdParam)) ? Number(initialCategoryIdParam) : null;
  const initialCategoryName =
    initialCategoryIdParam && isNaN(Number(initialCategoryIdParam))
      ? initialCategoryIdParam
      : initialCategoryIdNum
      ? `Kategori #${initialCategoryIdNum}`
      : 'Semua Kategori';

  // Search input state (immediate and debounced 400ms)
  const [searchInput, setSearchInput] = useState(initialQ);
  const [debouncedQuery, setDebouncedQuery] = useState(initialQ);

  // Dropdown open state
  const [openFilter, setOpenFilter] = useState<string | null>(null);

  // Filter states
  const [selectedKategori, setSelectedKategori] = useState<{ id: number | null; name: string }>({
    id: initialCategoryIdNum,
    name: initialCategoryName,
  });
  const [selectedJenis, setSelectedJenis] = useState<string>(initialJenis);
  const [selectedTahun, setSelectedTahun] = useState<string>(initialTahun);
  const [selectedBidang, setSelectedBidang] = useState<string>('Semua Bidang');
  const [selectedStatus, setSelectedStatus] = useState<string>(initialStatus);
  const [selectedSumber, setSelectedSumber] = useState<string>('Semua Sumber'); // Dipakai di mode contoh
  // Urutan: null = otomatis (lihat urutanEfektif); bisa diisi dari ?sort= di URL
  const [selectedSort, setSelectedSort] = useState<UrutanKB | null>(() =>
    urutanDariParam(searchParams.get('sort'))
  );
  const adaKataKunci = debouncedQuery.trim() !== '';
  const effectiveSort = urutanEfektif(selectedSort, adaKataKunci);
  const sortOptions: UrutanKB[] = adaKataKunci
    ? ['relevance', ...URUTAN_TANPA_KATA_KUNCI]
    : URUTAN_TANPA_KATA_KUNCI;

  // Paginasi
  const [currentPage, setCurrentPage] = useState<number>(1);
  const pageSize = 10;

  // Metadata filter dinamis dari API
  const [categoryNodes, setCategoryNodes] = useState<CategoryNode[] | null>(null);
  const [categoryError, setCategoryError] = useState<boolean>(false);

  const [summaryData, setSummaryData] = useState<DashboardSummaryResponse | null>(null);
  const [summaryError, setSummaryError] = useState<boolean>(false);

  // Debounce search input 400ms
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(searchInput);
      setCurrentPage(1);
    }, 400);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Muat dokumen dari Backend API menggunakan hook useFetch (otomatis menangani AbortController per request)
  const {
    data: apiDocuments,
    loading: docsLoading,
    error: docsFetchError,
    refetch: fetchDocuments,
  } = useFetch<DocumentsResponse>(
    (signal) => {
      const skip = (currentPage - 1) * pageSize;
      const params: Record<string, unknown> = {
        skip,
        limit: pageSize,
        document_role: 'corpus_eksisting',
        sort: effectiveSort,
      };

      if (debouncedQuery.trim()) {
        params.q = debouncedQuery.trim();
      }
      if (selectedJenis !== 'Semua Jenis') {
        params.regulation_type = selectedJenis;
      }
      if (selectedTahun !== 'Semua Tahun') {
        params.year = Number(selectedTahun);
      }
      if (selectedBidang !== 'Semua Bidang') {
        params.bidang = selectedBidang;
      }
      if (selectedKategori.id !== null) {
        params.category_id = selectedKategori.id;
      }
      if (!tampilkanLampiran) {
        params.lampiran = false;
      }
      if (selectedStatus === PERLU_KOREKSI) {
        params.processing_status = PERLU_KOREKSI;
      } else if (selectedStatus !== SEMUA_STATUS) {
        // selain opsi "Perlu koreksi", selectedStatus selalu nilai enum status keberlakuan
        params.status_keberlakuan = selectedStatus;
      }

      const qs = buildQueryString(params);
      return apiFetch<DocumentsResponse>(`/api/v1/documents/${qs}`, { signal });
    },
    [
      currentPage,
      debouncedQuery,
      selectedJenis,
      selectedTahun,
      selectedBidang,
      selectedKategori.id,
      selectedStatus,
      effectiveSort,
      tampilkanLampiran,
    ],
    isApiConfigured
  );

  const docsError = docsFetchError ? docsFetchError.message : null;

  // Muat Kategori dari GET /api/v1/categories/tree bila API aktif
  useEffect(() => {
    if (!isApiConfigured) return;

    const controller = new AbortController();
    let isMounted = true;
    // Ditunda satu tick agar mount ganda StrictMode tidak mengirim request dua kali;
    // no-store agar perubahan dari Kelola Kategori langsung terlihat saat kembali ke halaman ini
    const timer = setTimeout(() => {
      apiFetch<CategoryNode[]>('/api/v1/categories/tree', { signal: controller.signal, cache: 'no-store' })
        .then((data) => {
          if (isMounted) {
            setCategoryNodes(data);
            setCategoryError(false);
          }
        })
        .catch((err: unknown) => {
          if (err instanceof DOMException && err.name === 'AbortError') return;
          if (err instanceof Error && err.name === 'AbortError') return;
          if (isMounted) {
            setCategoryError(true);
          }
        });
    }, 0);

    return () => {
      isMounted = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, []);

  // Muat Dashboard Summary dari GET /api/v1/dashboard/summary bila API aktif
  useEffect(() => {
    if (!isApiConfigured) return;

    const controller = new AbortController();
    let isMounted = true;
    apiFetch<DashboardSummaryResponse>('/api/v1/dashboard/summary', { signal: controller.signal })
      .then((data) => {
        if (isMounted) {
          setSummaryData(data);
          setSummaryError(false);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof Error && err.name === 'AbortError') return;
        if (isMounted) {
          setSummaryError(true);
        }
      });

    return () => {
      isMounted = false;
      controller.abort();
    };
  }, []);

  // Flat category list untuk dropdown navigasi folder kategori (spesifikasi S-06)
  const flatCategories = useMemo(() => {
    if (!categoryNodes) return [];
    return flattenCategories(categoryNodes);
  }, [categoryNodes]);

  // Opsi Jenis dinamis dari backend dashboard summary
  const jenisOptions = useMemo(() => {
    if (!isApiConfigured) return fallbackFilterOptions.Jenis;
    if (summaryData?.kb?.by_regulation_type) {
      const types = summaryData.kb.by_regulation_type
        .map((t) => t.regulation_type)
        .filter((t): t is string => Boolean(t));
      const unique = Array.from(new Set(types));
      return ['Semua Jenis', ...unique];
    }
    return ['Semua Jenis', 'POJK', 'SEOJK', 'UU', 'PP'];
  }, [summaryData]);

  // Opsi Tahun dinamis dari backend dashboard summary
  const tahunOptions = useMemo(() => {
    if (!isApiConfigured) return fallbackFilterOptions.Tahun;
    if (summaryData?.kb?.by_year) {
      const years = summaryData.kb.by_year
        .map((y) => (y.year !== null ? String(y.year) : null))
        .filter((y): y is string => Boolean(y));
      const unique = Array.from(new Set(years)).sort((a, b) => Number(b) - Number(a));
      return ['Semua Tahun', ...unique];
    }
    return ['Semua Tahun', '2026', '2025', '2024', '2023', '2022'];
  }, [summaryData]);

  // Opsi Bidang: mode API memakai 8 kode bidang baku (KONTRAK §12.14); nilai yang dikirim ke
  // backend adalah kode, teks yang tampil adalah labelnya. Mode contoh tetap memakai label statis.
  const bidangOptions = useMemo(
    () => (isApiConfigured ? ['Semua Bidang', ...BIDANG_BAKU.map((b) => b.kode)] : fallbackFilterOptions.Bidang),
    []
  );

  // Query URL tanpa ?lampiran: mengubah sakelar lampiran tidak boleh memicu penerapan ulang filter dari URL
  // (bisa mengembalikan filter yang sudah diubah pengguna ke nilai awal tautan)
  const searchTanpaLampiran = useMemo(() => {
    const params = new URLSearchParams(location.search);
    params.delete('lampiran');
    return params.toString();
  }, [location.search]);

  // Tangani query param dari URL Dashboard (regulation_type, year, category_id, status_keberlakuan, q, topik, dll.)
  useEffect(() => {
    const params = new URLSearchParams(searchTanpaLampiran);
    const qParam = params.get('q');
    const kategoriParam = params.get('category_id') || params.get('kategori');
    const jenisParam = params.get('regulation_type') || params.get('jenis');
    const tahunParam = params.get('year') || params.get('tahun');
    const statusParam = params.get('status_keberlakuan') || params.get('status');
    const topikParam = params.get('topik');

    queueMicrotask(() => {
      if (qParam !== null) {
        setSearchInput((prev) => (qParam !== prev ? qParam : prev));
        setDebouncedQuery((prev) => (qParam !== prev ? qParam : prev));
      }

      if (kategoriParam) {
        // Cocokkan ke kategori yang ada
        if (flatCategories.length > 0) {
          const found = flatCategories.find(
            (c) => c.name.toLowerCase() === kategoriParam.toLowerCase() || String(c.id) === kategoriParam
          );
          if (found) {
            setSelectedKategori((prev) =>
              prev.id === found.id && prev.name === found.name
                ? prev
                : { id: found.id, name: found.name }
            );
          } else {
            const num = Number(kategoriParam);
            const targetId = isNaN(num) ? null : num;
            const targetName = isNaN(num) ? kategoriParam : `Kategori #${kategoriParam}`;
            setSelectedKategori((prev) =>
              prev.id === targetId && prev.name === targetName
                ? prev
                : { id: targetId, name: targetName }
            );
          }
        } else {
          const num = Number(kategoriParam);
          const targetId = isNaN(num) ? null : num;
          const targetName = isNaN(num) ? kategoriParam : `Kategori #${kategoriParam}`;
          setSelectedKategori((prev) =>
            prev.id === targetId && prev.name === targetName
              ? prev
              : { id: targetId, name: targetName }
          );
        }
      }

      if (jenisParam) {
        setSelectedJenis((prev) => (jenisParam !== prev ? jenisParam : prev));
      }

      if (tahunParam) {
        setSelectedTahun((prev) => (tahunParam !== prev ? tahunParam : prev));
      }

      if (statusParam) {
        const mapped = statusDariParam(statusParam);
        setSelectedStatus((prev) => (mapped !== prev ? mapped : prev));
      }

      // Topik dari dashboard dipetakan ke bidang bila cocok, atau diabaikan tanpa error
      if (topikParam) {
        const matched = isApiConfigured
          ? cariKodeBidang(topikParam)
          : fallbackFilterOptions.Bidang.find((b) => b.toLowerCase() === topikParam.toLowerCase());
        if (matched) {
          setSelectedBidang((prev) => (matched !== prev ? matched : prev));
        }
      }
    });
  }, [searchTanpaLampiran, flatCategories]);

  // Tutup dropdown jika klik di luar
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (!(e.target as Element).closest('.filter-dropdown-container')) {
        setOpenFilter(null);
      }
    };
    document.addEventListener('click', handleClickOutside);
    return () => document.removeEventListener('click', handleClickOutside);
  }, []);

  // Mode Contoh: Filter data statis regulasiData
  const mockFilteredData = useMemo(() => {
    if (isApiConfigured) return [];

    return regulasiData.filter((item) => {
      // Pencarian
      const q = debouncedQuery.toLowerCase();
      const matchSearch =
        !q ||
        item.judul.toLowerCase().includes(q) ||
        item.nomor.toLowerCase().includes(q) ||
        item.topik.toLowerCase().includes(q);

      // Kategori
      const matchKategori =
        selectedKategori.name === 'Semua Kategori' ||
        item.kategori.toLowerCase() === selectedKategori.name.toLowerCase();

      // Jenis
      const matchJenis =
        selectedJenis === 'Semua Jenis' ||
        item.jenis.toLowerCase() === selectedJenis.toLowerCase();

      // Tahun
      const matchTahun =
        selectedTahun === 'Semua Tahun' ||
        String(item.tahun) === selectedTahun;

      // Bidang (di data statis memakai properti topik/kategori)
      const matchBidang =
        selectedBidang === 'Semua Bidang' ||
        item.kategori.toLowerCase() === selectedBidang.toLowerCase() ||
        item.topik.toLowerCase() === selectedBidang.toLowerCase();

      // Status
      const matchStatus =
        selectedStatus === SEMUA_STATUS ||
        normalisasiStatusKeberlakuan(item.status) === selectedStatus;

      // Sumber
      const matchSumber =
        selectedSumber === 'Semua Sumber' ||
        item.sumber.toLowerCase() === selectedSumber.toLowerCase();

      return (
        matchSearch &&
        matchKategori &&
        matchJenis &&
        matchTahun &&
        matchBidang &&
        matchStatus &&
        matchSumber
      );
    });
  }, [
    debouncedQuery,
    selectedKategori,
    selectedJenis,
    selectedTahun,
    selectedBidang,
    selectedStatus,
    selectedSumber,
  ]);

  // Data yang akan ditampilkan di tabel
  const displayItems = useMemo(() => {
    if (isApiConfigured) {
      return apiDocuments?.items || [];
    }
    const startIndex = (currentPage - 1) * pageSize;
    return mockFilteredData.slice(startIndex, startIndex + pageSize);
  }, [apiDocuments, mockFilteredData, currentPage]);

  const totalDocuments = isApiConfigured
    ? apiDocuments?.total || 0
    : mockFilteredData.length;
  // Badge judul: total korpus KB dari ringkasan dasbor; bila belum tersedia, jumlah hasil daftar
  const totalDokumenKb = isApiConfigured
    ? summaryData?.kb?.corpus_documents ?? totalDocuments
    : regulasiData.length;

  const totalPages = Math.max(1, Math.ceil(totalDocuments / pageSize));

  // Cek ketersediaan kolom sumber (hanya tampilkan jika ada di respons)
  const hasSumberColumn = useMemo(() => {
    if (!isApiConfigured) return true;
    return displayItems.some((item) => {
      const doc = item as DocumentItem;
      return Boolean(doc.source_url);
    });
  }, [displayItems]);

  // Reset Filter
  const handleResetFilters = () => {
    setSearchInput('');
    setDebouncedQuery('');
    setSelectedKategori({ id: null, name: 'Semua Kategori' });
    setSelectedJenis('Semua Jenis');
    setSelectedTahun('Semua Tahun');
    setSelectedBidang('Semua Bidang');
    setSelectedStatus(SEMUA_STATUS);
    setSelectedSumber('Semua Sumber');
    setSelectedSort(null);
    if (tampilkanLampiran) setTampilkanLampiran(false);
    setCurrentPage(1);
  };

  // Navigasi ke detail
  const handleRowClick = (item: DocumentItem | RegulasiItem) => {
    if (isApiConfigured) {
      const doc = item as DocumentItem;
      const adapted = adaptDocumentToDetail(doc);
      navigate(`/knowledge/detail/${doc.id}`, { state: { regulasi: adapted } });
    } else {
      navigate(`/knowledge/detail/${item.id}`, { state: { regulasi: item } });
    }
  };

  // Render Status Badge
  const renderStatusBadge = (statusValue: string) => {
    // Nilai enum dari API atau label lama pada data contoh; nilai tak dikenal tampil rapi & netral
    const gaya = gayaStatusKeberlakuan(statusValue);
    return (
      <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-semibold border ${gaya.badge}`}>
        <span className={`w-1.5 h-1.5 rounded-full ${gaya.titik}`}></span>
        {labelStatusKeberlakuan(statusValue)}
      </span>
    );
  };

  // Render Pagination Text
  const paginationText = useMemo(() => {
    if (totalDocuments === 0) return 'Menampilkan 0 regulasi';
    const start = (currentPage - 1) * pageSize + 1;
    const end = Math.min(currentPage * pageSize, totalDocuments);
    const keterangan = isApiConfigured && tampilkanLampiran ? ' (termasuk lampiran)' : '';
    return `Menampilkan ${start}-${end} dari ${totalDocuments} regulasi${keterangan}`;
  }, [currentPage, totalDocuments, pageSize, tampilkanLampiran]);

  return (
    <div className="max-w-[1200px] mx-auto space-y-6 relative">
      {/* Breadcrumb */}
      <AppBreadcrumb items={[{ label: 'Knowledge Base', isCurrent: true }]} />

      {/* Header */}
      <div>
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold text-gray-900 tracking-tight">Knowledge Base</h1>
          <span className="bg-red-50 text-red-700 px-2.5 py-1 rounded-full text-xs font-semibold border border-red-100">
            {/* Jumlah seluruh dokumen KB (tidak ikut berubah saat mencari/menyaring; hasil saring ada di "Menampilkan …") */}
            {totalDokumenKb} dokumen
          </span>
          {!isApiConfigured && (
            <span className="bg-amber-50 text-amber-800 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border border-amber-200">
              Data contoh
            </span>
          )}
          {isApiConfigured && (
            <Link
              to="/knowledge/kategori"
              className="ml-auto inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-gray-300 bg-white text-xs font-semibold text-gray-700 hover:bg-gray-50 shadow-sm"
            >
              <FolderTree className="w-3.5 h-3.5 text-red-700" /> Kelola Kategori
            </Link>
          )}
        </div>
        <p className="text-sm text-gray-500 mt-1">Kelola dan temukan regulasi yang tersimpan dalam sistem.</p>
      </div>

      {/* Search and Filters Container */}
      <div className="bg-gray-50 p-4 rounded-xl border border-gray-200 space-y-4">
        {/* Search Bar + Helper Text (UAT 1.2) */}
        <div className="space-y-1.5">
          <div className="relative w-full">
            <div className="absolute inset-y-0 left-0 flex items-center pl-4 pointer-events-none">
              <Search className="w-5 h-5 text-gray-400" />
            </div>
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              className="w-full pl-11 pr-4 py-3 bg-white border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-red-500/20 focus:border-red-500 transition-colors placeholder-gray-400 shadow-sm"
              placeholder="Cari kata kunci atau nomor regulasi (mis. manajemen risiko, 11/POJK.03/2022)"
            />
          </div>
          <p className="text-xs text-gray-500 pl-1">
            Mencocokkan frasa kata kunci yang berurutan atau nomor regulasi pada judul, nomor,
            jenis, dan isi dokumen (contoh: &quot;manajemen risiko&quot; atau &quot;11/POJK.03/2022&quot;).
          </p>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-3 relative z-20">
          {/* Filter 1: Kategori (Tree / Navigasi Folder) */}
          <div className="flex items-center gap-1">
            <div className="relative filter-dropdown-container">
              <button
                onClick={() => setOpenFilter(openFilter === 'Kategori' ? null : 'Kategori')}
                disabled={categoryError}
                className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                  categoryError
                    ? 'border-gray-200 bg-gray-100 text-gray-400 cursor-not-allowed'
                    : openFilter === 'Kategori'
                    ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                    : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
                }`}
              >
                <FolderTree className="w-4 h-4 text-gray-400" />
                <span>{selectedKategori.name}</span>
                {categoryError ? (
                  <span className="text-[10px] text-red-500 font-normal">(Gagal)</span>
                ) : (
                  <ChevronDown
                    className={`w-4 h-4 transition-transform ${
                      openFilter === 'Kategori' ? 'rotate-180 text-red-500' : 'text-gray-400'
                    }`}
                  />
                )}
              </button>

            {openFilter === 'Kategori' && !categoryError && (
              <div className="absolute top-full left-0 mt-2 w-72 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-72 overflow-y-auto">
                <button
                  onClick={() => {
                    setSelectedKategori({ id: null, name: 'Semua Kategori' });
                    setOpenFilter(null);
                    setCurrentPage(1);
                  }}
                  className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                    selectedKategori.id === null ? 'bg-red-50 text-red-700 font-semibold' : 'text-gray-700 hover:bg-gray-50'
                  }`}
                >
                  <span>Semua Kategori</span>
                  {selectedKategori.id === null && <CheckCircle className="w-4 h-4 text-red-600" />}
                </button>

                {isApiConfigured && flatCategories.length > 0 ? (
                  flatCategories.map((cat) => (
                    <button
                      key={cat.id}
                      onClick={() => {
                        setSelectedKategori({ id: cat.id, name: cat.name });
                        setOpenFilter(null);
                        setCurrentPage(1);
                      }}
                      style={{ paddingLeft: `${Math.max(16, 16 + cat.depth * 16)}px` }}
                      className={`w-full text-left pr-4 py-2 text-sm transition-colors flex items-center justify-between ${
                        selectedKategori.id === cat.id
                          ? 'bg-red-50 text-red-700 font-semibold'
                          : 'text-gray-700 hover:bg-gray-50'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 truncate">
                        <Folder className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                        <span className="truncate">{cat.name}</span>
                        {cat.count > 0 && (
                          <span className="text-[10px] text-gray-400 shrink-0">({cat.count})</span>
                        )}
                      </div>
                      {selectedKategori.id === cat.id && <CheckCircle className="w-4 h-4 text-red-600 shrink-0" />}
                    </button>
                  ))
                ) : (
                  fallbackFilterOptions.Kategori.slice(1).map((catName) => (
                    <button
                      key={catName}
                      onClick={() => {
                        setSelectedKategori({ id: null, name: catName });
                        setOpenFilter(null);
                        setCurrentPage(1);
                      }}
                      className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                        selectedKategori.name === catName
                          ? 'bg-red-50 text-red-700 font-semibold'
                          : 'text-gray-700 hover:bg-gray-50'
                      }`}
                    >
                      <span>{catName}</span>
                      {selectedKategori.name === catName && <CheckCircle className="w-4 h-4 text-red-600" />}
                    </button>
                  ))
                )}
              </div>
            )}
            </div>
            <FilterInfoTooltip
              label="Filter Kategori"
              description="Folder penyimpanan dokumen di Knowledge Base, tersusun per jenis lalu tahun (mis. POJK / 2024). Pilih satu folder untuk melihat isinya saja. Berbeda dengan Jenis Regulasi yang menyaring semua tahun sekaligus."
            />
          </div>

          {/* Filter 2: Jenis */}
          <div className="flex items-center gap-1">
            <div className="relative filter-dropdown-container">
              <button
                onClick={() => setOpenFilter(openFilter === 'Jenis' ? null : 'Jenis')}
                disabled={summaryError}
                className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                  summaryError
                    ? 'border-gray-200 bg-gray-100 text-gray-400 cursor-not-allowed'
                    : openFilter === 'Jenis'
                    ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                    : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
                }`}
              >
                <span>{selectedJenis}</span>
                {summaryError ? (
                  <span className="text-[10px] text-red-500 font-normal">(Gagal)</span>
                ) : (
                  <ChevronDown
                    className={`w-4 h-4 transition-transform ${
                      openFilter === 'Jenis' ? 'rotate-180 text-red-500' : 'text-gray-400'
                    }`}
                  />
                )}
              </button>

              {openFilter === 'Jenis' && !summaryError && (
                <div className="absolute top-full left-0 mt-2 w-52 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-60 overflow-y-auto">
                  {jenisOptions.map((option) => (
                    <button
                      key={option}
                      onClick={() => {
                        setSelectedJenis(option);
                        setOpenFilter(null);
                        setCurrentPage(1);
                      }}
                      className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                        selectedJenis === option ? 'bg-red-50 text-red-700 font-semibold' : 'text-gray-700 hover:bg-gray-50'
                      }`}
                    >
                      <span>{option}</span>
                      {selectedJenis === option && <CheckCircle className="w-4 h-4 text-red-600" />}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <FilterInfoTooltip
              label="Filter Jenis Regulasi"
              description="Bentuk produk hukum dokumen, seperti POJK, SEOJK, PDK, UU, atau PP, di semua tahun. Untuk melihat satu jenis pada tahun tertentu, gunakan Kategori."
            />
          </div>

          {/* Filter 3: Tahun */}
          <div className="relative filter-dropdown-container">
            <button
              onClick={() => setOpenFilter(openFilter === 'Tahun' ? null : 'Tahun')}
              disabled={summaryError}
              className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                summaryError
                  ? 'border-gray-200 bg-gray-100 text-gray-400 cursor-not-allowed'
                  : openFilter === 'Tahun'
                  ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                  : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
              }`}
            >
              <span>{selectedTahun}</span>
              {summaryError ? (
                <span className="text-[10px] text-red-500 font-normal">(Gagal)</span>
              ) : (
                <ChevronDown
                  className={`w-4 h-4 transition-transform ${
                    openFilter === 'Tahun' ? 'rotate-180 text-red-500' : 'text-gray-400'
                  }`}
                />
              )}
            </button>

            {openFilter === 'Tahun' && !summaryError && (
              <div className="absolute top-full left-0 mt-2 w-48 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-60 overflow-y-auto">
                {tahunOptions.map((option) => (
                  <button
                    key={option}
                    onClick={() => {
                      setSelectedTahun(option);
                      setOpenFilter(null);
                      setCurrentPage(1);
                    }}
                    className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                      selectedTahun === option ? 'bg-red-50 text-red-700 font-semibold' : 'text-gray-700 hover:bg-gray-50'
                    }`}
                  >
                    <span>{option}</span>
                    {selectedTahun === option && <CheckCircle className="w-4 h-4 text-red-600" />}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Filter 4: Bidang (Menggantikan Topik) */}
          <div className="relative filter-dropdown-container">
            <button
              onClick={() => setOpenFilter(openFilter === 'Bidang' ? null : 'Bidang')}
              className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                openFilter === 'Bidang'
                  ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                  : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
              }`}
            >
              <span className="max-w-[14rem] truncate" title={labelBidang(selectedBidang)}>{labelBidang(selectedBidang)}</span>
              <ChevronDown
                className={`w-4 h-4 transition-transform ${
                  openFilter === 'Bidang' ? 'rotate-180 text-red-500' : 'text-gray-400'
                }`}
              />
            </button>

            {openFilter === 'Bidang' && (
              <div className="absolute top-full left-0 mt-2 w-72 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-60 overflow-y-auto">
                {bidangOptions.map((option) => (
                  <button
                    key={option}
                    onClick={() => {
                      setSelectedBidang(option);
                      setOpenFilter(null);
                      setCurrentPage(1);
                    }}
                    className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                      selectedBidang === option ? 'bg-red-50 text-red-700 font-semibold' : 'text-gray-700 hover:bg-gray-50'
                    }`}
                  >
                    <span>{labelBidang(option)}</span>
                    {selectedBidang === option && <CheckCircle className="w-4 h-4 text-red-600" />}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Filter 5: Status */}
          <div className="relative filter-dropdown-container">
            <button
              onClick={() => setOpenFilter(openFilter === 'Status' ? null : 'Status')}
              className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                openFilter === 'Status'
                  ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                  : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
              }`}
            >
              <span>{labelOpsiStatus(selectedStatus)}</span>
              <ChevronDown
                className={`w-4 h-4 transition-transform ${
                  openFilter === 'Status' ? 'rotate-180 text-red-500' : 'text-gray-400'
                }`}
              />
            </button>

            {openFilter === 'Status' && (
              <div className="absolute top-full left-0 mt-2 w-52 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-60 overflow-y-auto">
                {statusOptions.map((option) => (
                  <button
                    key={option}
                    onClick={() => {
                      setSelectedStatus(option);
                      setOpenFilter(null);
                      setCurrentPage(1);
                    }}
                    className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                      selectedStatus === option ? 'bg-red-50 text-red-700 font-semibold' : 'text-gray-700 hover:bg-gray-50'
                    }`}
                  >
                    <span>{labelOpsiStatus(option)}</span>
                    {selectedStatus === option && <CheckCircle className="w-4 h-4 text-red-600" />}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Urutkan (hanya mode API: pengurutan dilakukan backend) */}
          {isApiConfigured && (
            <div className="relative filter-dropdown-container">
              <button
                onClick={() => setOpenFilter(openFilter === 'Urutkan' ? null : 'Urutkan')}
                aria-label={`Urutkan: ${LABEL_URUTAN[effectiveSort]}`}
                title="Urutkan daftar regulasi"
                className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                  openFilter === 'Urutkan'
                    ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                    : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
                }`}
              >
                <ArrowUpDown className="w-4 h-4 text-gray-500" aria-hidden="true" />
                <span>{LABEL_URUTAN[effectiveSort]}</span>
                <ChevronDown
                  className={`w-4 h-4 transition-transform ${
                    openFilter === 'Urutkan' ? 'rotate-180 text-red-500' : 'text-gray-400'
                  }`}
                />
              </button>

              {openFilter === 'Urutkan' && (
                <div className="absolute top-full left-0 mt-2 w-60 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-72 overflow-y-auto">
                  {sortOptions.map((option) => (
                    <button
                      key={option}
                      onClick={() => {
                        setSelectedSort(option);
                        setOpenFilter(null);
                        setCurrentPage(1);
                      }}
                      className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                        effectiveSort === option ? 'bg-red-50 text-red-700 font-semibold' : 'text-gray-700 hover:bg-gray-50'
                      }`}
                    >
                      <span>{LABEL_URUTAN[option]}</span>
                      {effectiveSort === option && <CheckCircle className="w-4 h-4 text-red-600" />}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Sakelar lampiran (mode API): bawaan mati = lampiran disembunyikan */}
          {isApiConfigured && (
            <label
              className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium shadow-sm cursor-pointer select-none transition-colors ${
                tampilkanLampiran
                  ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                  : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
              }`}
              title="Lampiran (Abstrak, FAQ, Lampiran) tidak dihitung sebagai regulasi tersendiri dan disembunyikan secara bawaan"
            >
              <input
                type="checkbox"
                role="switch"
                checked={tampilkanLampiran}
                onChange={(e) => setTampilkanLampiran(e.target.checked)}
                className="w-4 h-4 accent-red-600 cursor-pointer"
                aria-label="Tampilkan lampiran"
              />
              <Paperclip className="w-4 h-4 text-gray-500" aria-hidden="true" />
              <span>Tampilkan lampiran</span>
            </label>
          )}

          {/* Filter 6: Sumber (Hanya relevan di mode contoh bila ada) */}
          {!isApiConfigured && (
            <div className="relative filter-dropdown-container">
              <button
                onClick={() => setOpenFilter(openFilter === 'Sumber' ? null : 'Sumber')}
                className={`flex items-center gap-2 px-3.5 py-2 bg-white border rounded-lg text-sm font-medium transition-colors shadow-sm ${
                  openFilter === 'Sumber'
                    ? 'border-red-500 text-red-700 ring-2 ring-red-500/20'
                    : 'border-gray-300 text-gray-700 hover:bg-gray-50 hover:border-gray-400'
                }`}
              >
                <span>{selectedSumber}</span>
                <ChevronDown
                  className={`w-4 h-4 transition-transform ${
                    openFilter === 'Sumber' ? 'rotate-180 text-red-500' : 'text-gray-400'
                  }`}
                />
              </button>

              {openFilter === 'Sumber' && (
                <div className="absolute top-full left-0 mt-2 w-52 bg-white border border-gray-200 rounded-xl shadow-xl z-30 py-2 max-h-60 overflow-y-auto">
                  {fallbackFilterOptions.Sumber.map((option) => (
                    <button
                      key={option}
                      onClick={() => {
                        setSelectedSumber(option);
                        setOpenFilter(null);
                        setCurrentPage(1);
                      }}
                      className={`w-full text-left px-4 py-2.5 text-sm transition-colors flex items-center justify-between ${
                        selectedSumber === option
                          ? 'bg-red-50 text-red-700 font-semibold'
                          : 'text-gray-700 hover:bg-gray-50'
                      }`}
                    >
                      <span>{option}</span>
                      {selectedSumber === option && <CheckCircle className="w-4 h-4 text-red-600" />}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Table Section */}
      <div className="space-y-4">
        {/* Table Header Controls */}
        <div className="flex justify-between items-center text-sm">
          <span className="text-gray-500">{paginationText}</span>
          <button
            onClick={handleResetFilters}
            className="text-gray-500 hover:text-gray-900 underline underline-offset-2 transition-colors cursor-pointer"
          >
            Reset Filter
          </button>
        </div>

        {/* Content Box (Table / Loading / Error / Empty) */}
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden">
          {docsLoading && !apiDocuments ? (
            <LoadingState message="Memuat regulasi dari backend..." />
          ) : docsError && !apiDocuments ? (
            <ErrorState
              title="Gagal Memuat Regulasi"
              message={docsError}
              onRetry={fetchDocuments}
              retryText="Coba lagi"
            />
          ) : displayItems.length === 0 ? (
            <EmptyState
              title="Tidak ada regulasi yang cocok"
              message="Coba sesuaikan kata kunci pencarian atau reset filter yang dipilih."
              onAction={handleResetFilters}
              actionLabel="Reset Semua Filter"
            />
          ) : (
            <div className="overflow-x-auto relative">
              {docsLoading && (
                <div className="absolute inset-0 bg-white/50 backdrop-blur-[0.5px] flex items-center justify-center z-10">
                  <div className="w-5 h-5 border-2 border-red-700 border-t-transparent rounded-full animate-spin" />
                </div>
              )}
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-gray-50/80 border-b border-gray-200">
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Judul Regulasi</th>
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Jenis</th>
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Nomor</th>
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Kategori</th>
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Bidang</th>
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Tahun</th>
                    <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Status</th>
                    {hasSumberColumn && (
                      <th className="px-3 py-3 text-[11px] font-bold text-gray-500 uppercase tracking-wider">Sumber</th>
                    )}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {displayItems.map((item) => {
                    const isApiItem = isApiConfigured && 'title' in item;
                    const id = item.id;
                    const judul = isApiItem ? (item as DocumentItem).title : (item as RegulasiItem).judul;
                    const jenis = isApiItem
                      ? (item as DocumentItem).regulation_type || '-'
                      : (item as RegulasiItem).jenis;
                    // Tampilkan nomor apa adanya dari backend
                    const nomor = isApiItem
                      ? (item as DocumentItem).regulation_number || '-'
                      : (item as RegulasiItem).nomor;
                    const kategori = isApiItem
                      ? ((item as DocumentItem).category_path && (item as DocumentItem).category_path!.length > 0
                          ? (item as DocumentItem).category_path!.join(' / ')
                          : '-')
                      : (item as RegulasiItem).kategori;
                    const bidang = isApiItem
                      ? labelBidang((item as DocumentItem).bidang)
                      : (item as RegulasiItem).topik;
                    const docItem = item as DocumentItem;
                    const tahun = isApiItem
                      ? (docItem.release_date && !isNaN(new Date(docItem.release_date).getTime())
                          ? new Date(docItem.release_date).getFullYear()
                          : (docItem.regulation_year ?? '-'))
                      : (item as RegulasiItem).tahun;
                    const status = isApiItem
                      ? (item as DocumentItem).status_keberlakuan
                      : (item as RegulasiItem).status;
                    const sumberVal = isApiItem
                      ? (item as DocumentItem).source_url || '-'
                      : (item as RegulasiItem).sumber;
                    const highlightSnippet =
                      isApiItem && debouncedQuery.trim()
                        ? docItem.highlight?.trim() || null
                        : null;
                    const highlightSegments = highlightSnippet
                      ? parseHighlightSegments(highlightSnippet)
                      : [];

                    return (
                      <tr
                        key={id}
                        onClick={() => handleRowClick(item)}
                        className="hover:bg-gray-50 group cursor-pointer transition-colors"
                      >
                        <td className="px-3 py-3">
                          <div className="flex items-start gap-3">
                            <div className="p-2 rounded-lg bg-red-50 text-red-600 border border-red-100 flex-shrink-0 group-hover:bg-red-100 transition-colors">
                              <FileText className="w-4 h-4" />
                            </div>
                            <div className="min-w-0 flex-1">
                              <span className="font-semibold text-gray-900 text-sm group-hover:text-red-700 transition-colors mt-1 block">
                                {isApiItem && docItem.is_attachment && (
                                  <span
                                    className="inline-flex items-center gap-1 mr-1.5 px-1.5 py-0.5 rounded text-[10px] font-bold border bg-sky-50 text-sky-800 border-sky-200 align-middle"
                                    data-lencana-lampiran
                                  >
                                    <Paperclip className="w-3 h-3" aria-hidden="true" />
                                    {labelLampiran(docItem.attachment_label)}
                                  </span>
                                )}
                                {judul}
                              </span>
                              {isApiItem && docItem.is_attachment && docItem.parent_document_id != null && (
                                <Link
                                  to={`/knowledge/detail/${docItem.parent_document_id}`}
                                  onClick={(e) => e.stopPropagation()}
                                  className="mt-0.5 inline-block text-xs text-gray-500 hover:text-red-700 underline underline-offset-2"
                                >
                                  Lampiran dari dokumen #{docItem.parent_document_id}
                                </Link>
                              )}
                              {highlightSegments.length > 0 && (
                                <p className="mt-1 text-xs text-gray-500 leading-relaxed line-clamp-2 break-words">
                                  {highlightSegments.map((seg, idx) =>
                                    seg.highlighted ? (
                                      <mark
                                        key={idx}
                                        className="bg-amber-100 text-amber-950 font-semibold px-0.5 rounded-sm"
                                      >
                                        {seg.text}
                                      </mark>
                                    ) : (
                                      <span key={idx}>{seg.text}</span>
                                    )
                                  )}
                                </p>
                              )}
                            </div>
                          </div>
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap">
                          <span className="px-2.5 py-1 bg-gray-100 text-gray-700 text-xs font-bold rounded-md border border-gray-200/60">
                            {jenis}
                          </span>
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap text-sm text-gray-500 font-medium group-hover:text-gray-900">
                          {nomor}
                        </td>
                        <td className="px-3 py-3 text-sm text-gray-900 font-medium">
                          {kategori}
                        </td>
                        <td className="px-3 py-3">
                          <span className="px-2.5 py-1 bg-slate-50 text-slate-600 text-[11px] font-semibold border border-slate-200/60 rounded-md">
                            {bidang}
                          </span>
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap text-sm text-gray-500 font-medium">
                          {tahun}
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap">
                          {renderStatusBadge(status)}
                        </td>
                        {hasSumberColumn && (
                          <td className="px-3 py-3 whitespace-nowrap">
                            <div className="flex items-center gap-2 text-gray-500 group-hover:text-gray-700 transition-colors">
                              {sumberVal.includes('Scraping') || sumberVal.startsWith('http') ? (
                                <Globe className="w-4 h-4 text-blue-500" />
                              ) : sumberVal.includes('Upload') ? (
                                <UploadCloud className="w-4 h-4 text-red-600" />
                              ) : sumberVal.includes('Folder') ? (
                                <FolderOpen className="w-4 h-4 text-amber-600" />
                              ) : (
                                <Cloud className="w-4 h-4 text-sky-500" />
                              )}
                              <span className="text-xs font-medium truncate max-w-[150px]">
                                {sumberVal}
                              </span>
                            </div>
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Pagination Section */}
        {totalDocuments > 0 && (
          <div className="flex flex-col sm:flex-row justify-between items-center py-2 text-sm text-gray-500 gap-3">
            <span>{paginationText}</span>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                disabled={currentPage === 1}
                className="inline-flex items-center gap-1 px-3 py-1.5 text-gray-500 hover:text-gray-900 font-medium transition-colors disabled:opacity-40 disabled:hover:text-gray-500 cursor-pointer"
              >
                <ChevronLeft className="w-4 h-4" />
                <span>Sebelumnya</span>
              </button>

              {/* Halaman dinamis */}
              {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                let pageNumber = i + 1;
                if (totalPages > 5 && currentPage > 3) {
                  pageNumber = currentPage - 3 + i;
                  if (pageNumber > totalPages) pageNumber = totalPages - 4 + i;
                }
                return (
                  <button
                    key={pageNumber}
                    onClick={() => setCurrentPage(pageNumber)}
                    className={`w-8 h-8 flex items-center justify-center rounded font-semibold transition-colors cursor-pointer ${
                      currentPage === pageNumber
                        ? 'bg-gray-900 text-white'
                        : 'hover:bg-gray-100 text-gray-700'
                    }`}
                  >
                    {pageNumber}
                  </button>
                );
              })}

              {totalPages > 5 && currentPage < totalPages - 2 && (
                <span className="w-8 h-8 flex items-center justify-center text-gray-400">...</span>
              )}

              {totalPages > 5 && currentPage < totalPages - 2 && (
                <button
                  onClick={() => setCurrentPage(totalPages)}
                  className={`w-8 h-8 flex items-center justify-center rounded font-semibold transition-colors cursor-pointer ${
                    currentPage === totalPages ? 'bg-gray-900 text-white' : 'hover:bg-gray-100 text-gray-700'
                  }`}
                >
                  {totalPages}
                </button>
              )}

              <button
                onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                disabled={currentPage === totalPages}
                className="inline-flex items-center gap-1 px-3 py-1.5 text-gray-900 font-semibold hover:bg-gray-50 rounded transition-colors ml-1 disabled:opacity-40 disabled:hover:bg-transparent cursor-pointer"
              >
                <span>Selanjutnya</span>
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/**
 * Tooltip informasi yang dapat diakses via hover, focus keyboard, maupun klik/tap
 * untuk menjelaskan perbedaan antar filter di Knowledge Base.
 */
function FilterInfoTooltip({ label, description }: { label: string; description: string }) {
  const [isHovered, setIsHovered] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const [isPinned, setIsPinned] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const tooltipRef = useRef<HTMLDivElement>(null);
  const tooltipId = useId();

  const isOpen = isHovered || isFocused || isPinned;

  useEffect(() => {
    if (!isOpen) return;

    const handleOutsidePointer = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsPinned(false);
        setIsHovered(false);
        setIsFocused(false);
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsPinned(false);
        setIsHovered(false);
        setIsFocused(false);
      }
    };

    document.addEventListener('click', handleOutsidePointer);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('click', handleOutsidePointer);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen]);

  useLayoutEffect(() => {
    const el = tooltipRef.current;
    if (!isOpen || !el) return;
    el.style.transform = 'translateX(-50%)';
    const rect = el.getBoundingClientRect();
    const margin = 12;
    let delta = 0;
    if (rect.left < margin) {
      delta = margin - rect.left;
    } else if (rect.right > window.innerWidth - margin) {
      delta = window.innerWidth - margin - rect.right;
    }
    if (delta !== 0) {
      el.style.transform = `translateX(calc(-50% + ${Math.round(delta)}px))`;
    }
  }, [isOpen]);

  return (
    <div
      ref={containerRef}
      className="relative inline-flex items-center"
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      <button
        type="button"
        aria-label={`Informasi ${label}`}
        aria-expanded={isOpen}
        aria-describedby={isOpen ? tooltipId : undefined}
        onFocus={(e) => {
          if (e.currentTarget.matches(':focus-visible')) {
            setIsFocused(true);
          }
        }}
        onBlur={(e) => {
          if (!containerRef.current?.contains(e.relatedTarget as Node)) {
            setIsFocused(false);
          }
        }}
        onClick={() => {
          setIsPinned((prev) => {
            const next = !prev;
            if (!next) {
              setIsHovered(false);
              setIsFocused(false);
            }
            return next;
          });
        }}
        className={`p-1 rounded-full transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-red-500/30 cursor-pointer ${
          isOpen
            ? 'text-red-700 bg-red-50'
            : 'text-gray-400 hover:text-gray-700 hover:bg-gray-200/60'
        }`}
      >
        <Info className="w-4 h-4" aria-hidden="true" />
      </button>

      {isOpen && (
        <div
          ref={tooltipRef}
          id={tooltipId}
          role="tooltip"
          style={{ transform: 'translateX(-50%)' }}
          className="absolute left-1/2 top-full mt-2 w-64 max-w-[calc(100vw-24px)] bg-white border border-gray-200 rounded-xl shadow-lg p-3 text-xs leading-relaxed text-gray-600 z-40"
        >
          <p className="font-semibold text-gray-900 mb-1">{label}</p>
          <p>{description}</p>
        </div>
      )}
    </div>
  );
}

const MARK_OPEN = '<mark>';
const MARK_CLOSE = '</mark>';

/**
 * Memecah snippet ts_headline menjadi segmen teks biasa dan segmen <mark>...</mark>.
 * Hanya pasangan tag <mark> exact yang dikenali; tag HTML lain dan tag tidak lengkap
 * tetap diperlakukan sebagai teks biasa untuk mencegah XSS saat dirender oleh React.
 */
function parseHighlightSegments(
  raw: string
): Array<{ text: string; highlighted: boolean }> {
  const segments: Array<{ text: string; highlighted: boolean }> = [];
  let cursor = 0;

  while (cursor < raw.length) {
    const openIdx = raw.indexOf(MARK_OPEN, cursor);
    if (openIdx === -1) {
      segments.push({ text: raw.slice(cursor), highlighted: false });
      break;
    }

    const contentStart = openIdx + MARK_OPEN.length;
    const closeIdx = raw.indexOf(MARK_CLOSE, contentStart);
    if (closeIdx === -1) {
      segments.push({ text: raw.slice(cursor), highlighted: false });
      break;
    }

    const nestedOpenIdx = raw.indexOf(MARK_OPEN, contentStart);
    if (nestedOpenIdx !== -1 && nestedOpenIdx < closeIdx) {
      segments.push({ text: raw.slice(cursor, nestedOpenIdx), highlighted: false });
      cursor = nestedOpenIdx;
      continue;
    }

    if (openIdx > cursor) {
      segments.push({ text: raw.slice(cursor, openIdx), highlighted: false });
    }

    const markedText = raw.slice(contentStart, closeIdx);
    if (markedText.length > 0) {
      segments.push({ text: markedText, highlighted: true });
    }

    cursor = closeIdx + MARK_CLOSE.length;
  }

  return segments;
}
