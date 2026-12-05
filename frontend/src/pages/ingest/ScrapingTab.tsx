import { useState, useEffect, useCallback, useRef } from 'react';
import { 
  ArrowRight, 
  Loader2, 
  AlertCircle, 
  AlertTriangle,
  CheckCircle,
  RotateCcw, 
  Database,
  Archive,
  Layers,
  X,
  XCircle
} from 'lucide-react';
import { 
  getScrapingSources,
  createScrapingSource,
  updateScrapingSource,
  deleteScrapingSource,
  createScan,
  type ScanCreate,
  getScan,
  cancelScan,
  getScanCandidates,
  updateScanSelection,
  startScanPull,
  getCategories,
  type ScrapingSourceResponse,
  type ScrapingSourceCreate,
  type ScrapingSourceUpdate,
  type ScanSessionResponse,
  type CandidateResponse,
  type CategoryDetailResponse,
  type RejectedSelection,
  type NamingSampleInput
} from '../../lib/ingestApi';
import { isApiConfigured } from '../../lib/api';
import { usePolling } from '../../lib/usePolling';
import SourcePicker from './components/SourcePicker';
import SourceFormModal from './components/SourceFormModal';
import NamingFormatPicker from './components/NamingFormatPicker';
import CandidateTable from './components/CandidateTable';
import PullResultSummary from './components/PullResultSummary';
import JobHistory from './components/JobHistory';
import { ErrorState } from '../../components/ErrorState';
import { getStatusPindaiLabel, formatIngestApiError } from './labels';
import { mockScrapedDocs, type MockScrapedDoc } from './mock';
import { alamatSumberTampil } from '../../lib/urlSumber';

// "Semua Halaman (Penuh)" harus benar-benar berarti "tanpa batas buatan", bukan
// angka tetap yang bisa jadi usang begitu register sumber bertambah halaman.
// Samakan dengan langit-langit backend (CRAWL_MAX_PAGES, default 200 — lihat
// backend/app/config.py) supaya memilih opsi ini tidak diam-diam terpotong
// sebelum halaman terakhir yang sesungguhnya (register OJK Regulasi sendiri
// sudah mencapai 159 halaman per 2026-11-05, pernah melebihi batas lama 100).
const MAX_PAGES_PENUH = 200;

export default function ScrapingTab() {
  // Step: 1 (Config) -> 2 (Scanning & Candidate Selection) -> 3 (Pulling) -> 4 (Result)
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);

  // Sources state
  const [sources, setSources] = useState<ScrapingSourceResponse[]>([]);
  const [selectedSource, setSelectedSource] = useState<ScrapingSourceResponse | null>(null);
  const [isLoadingSources, setIsLoadingSources] = useState(isApiConfigured);
  const [sourcesError, setSourcesError] = useState<string | null>(null);
  const [sourceSuccessMessage, setSourceSuccessMessage] = useState<string | null>(null);
  const [sourceActionError, setSourceActionError] = useState<string | null>(null);

  // Source Modal state
  const [isSourceModalOpen, setIsSourceModalOpen] = useState(false);
  const [sourceModalMode, setSourceModalMode] = useState<'create' | 'edit'>('create');
  const [sourceModalOpenCount, setSourceModalOpenCount] = useState(0);
  const [editingSource, setEditingSource] = useState<ScrapingSourceResponse | null>(null);
  const [sourceToDelete, setSourceToDelete] = useState<ScrapingSourceResponse | null>(null);
  const [isDeletingSource, setIsDeletingSource] = useState(false);

  // Form parameter states
  const [crawlDepth, setCrawlDepth] = useState<number>(1);
  const [maxPages, setMaxPages] = useState<number>(3);
  // Klasifikasi akses untuk pemindaian ini (temuan UAT #18). Bawaan = klasifikasi sumber terpilih;
  // bila diubah, sumber diperbarui (PATCH) sebelum pemindaian dimulai — sama seperti tab Sinkronisasi.
  const [klasifikasiPilihan, setKlasifikasiPilihan] = useState<{ sourceId: number; nilai: 'publik' | 'non_publik' } | null>(null);
  const [allPagesWarning, setAllPagesWarning] = useState<boolean>(false);
  const [selectedCategoryId, setSelectedCategoryId] = useState<number | null>(null);
  const [categories, setCategories] = useState<CategoryDetailResponse[]>([]);
  const [namingFormat, setNamingFormat] = useState<string[]>([]);
  const [namingSeparator, setNamingSeparator] = useState<string>(' ');

  // Scan Session State
  const [activeScanId, setActiveScanId] = useState<number | null>(null);
  const [manualScanSession, setManualScanSession] = useState<ScanSessionResponse | null>(null);
  const [lastScanParams, setLastScanParams] = useState<ScanCreate | null>(null);
  const [isScanInitiating, setIsScanInitiating] = useState<boolean>(false);
  const [isRetryingScan, setIsRetryingScan] = useState<boolean>(false);
  const [scanInitError, setScanInitError] = useState<string | null>(null);
  const [isCancellingScan, setIsCancellingScan] = useState<boolean>(false);
  const [scanActionError, setScanActionError] = useState<string | null>(null);

  // Candidates Table State
  const [candidates, setCandidates] = useState<CandidateResponse[]>([]);
  const [candidateTotal, setCandidateTotal] = useState<number>(0);
  const [candidateSkip, setCandidateSkip] = useState<number>(0);
  const candidateLimit = 50;
  const [matchTab, setMatchTab] = useState<string>('all');
  const [docKindFilter, setDocKindFilter] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [debouncedSearch, setDebouncedSearch] = useState<string>('');
  const [isLoadingCandidates, setIsLoadingCandidates] = useState<boolean>(false);
  const [candidateError, setCandidateError] = useState<string | null>(null);
  const [isUpdatingSelection, setIsUpdatingSelection] = useState<boolean>(false);
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [rejectedSelections, setRejectedSelections] = useState<RejectedSelection[]>([]);

  // Pulling execution state (Step 3)
  const [pullDestination, setPullDestination] = useState<'knowledge_base' | 'unduh_folder'>('knowledge_base');
  const [isPullInitiating, setIsPullInitiating] = useState<boolean>(false);
  const [isPullRunning, setIsPullRunning] = useState<boolean>(false);
  const [pullStatusMessage, setPullStatusMessage] = useState<string | null>(null);
  const [pullError, setPullError] = useState<string | null>(null);

  const isSelectionSubmittingRef = useRef<boolean>(false);
  // Pemindaian yang dimulai di sesi ini: centang awal dari backend (semua "baru", termasuk
  // abstrak/FAQ/lampiran) diselaraskan sekali dengan aturan "Pilih Semua Baru" (temuan UAT #17).
  const scanPerluSelarasRef = useRef<Set<number>>(new Set());
  const isPullSubmittingRef = useRef<boolean>(false);
  const isScanSubmittingRef = useRef<boolean>(false);

  // Mock Mode States (when !isApiConfigured)
  const [mockDocs] = useState<MockScrapedDoc[]>(mockScrapedDocs);
  const [mockSelectedNums, setMockSelectedNums] = useState<string[]>(
    mockScrapedDocs.filter((d) => d.active).map((d) => d.num)
  );
  const [mockProgress, setMockProgress] = useState<number>(0);
  const [mockPullProgress, setMockPullProgress] = useState<number>(0);

  // --------------------------------------------------------------------------
  // 1. Load Initial Sources & Categories
  // --------------------------------------------------------------------------
  const loadSources = useCallback(async (preferSourceId?: number) => {
    if (!isApiConfigured) return;
    void Promise.resolve().then(() => {
      setIsLoadingSources(true);
      setSourcesError(null);
    });

    try {
      const data = await getScrapingSources();
      setSources(data);
      const scrapingSources = data.filter(
        (s) => s.source_type === 'situs_web' || s.source_type === 'onedrive_public'
      );

      if (scrapingSources.length === 0) {
        setSelectedSource(null);
        return;
      }

      const preferred =
        preferSourceId !== undefined
          ? scrapingSources.find((s) => s.id === preferSourceId)
          : undefined;

      setSelectedSource((prev) => {
        if (preferred) return preferred;
        if (prev) {
          const refreshed = scrapingSources.find((s) => s.id === prev.id);
          if (refreshed) return refreshed;
        }
        const firstActive = scrapingSources.find((s) => s.is_active) || scrapingSources[0];
        return firstActive;
      });

      const targetForDefaults = preferred || scrapingSources.find((s) => s.is_active) || scrapingSources[0];
      if (targetForDefaults && (preferred || preferSourceId !== undefined)) {
        setCrawlDepth(targetForDefaults.crawl_depth || 1);
        if (targetForDefaults.default_naming_format) {
          setNamingFormat(targetForDefaults.default_naming_format);
        }
        if (targetForDefaults.default_naming_separator) {
          setNamingSeparator(targetForDefaults.default_naming_separator);
        }
      }
    } catch (err: unknown) {
      setSourcesError(
        formatIngestApiError(err, 'Gagal memuat daftar sumber scraping dari peladen.')
      );
    } finally {
      setIsLoadingSources(false);
    }
  }, []);

  useEffect(() => {
    if (!isApiConfigured) return;
    void Promise.resolve().then(() => loadSources());
  }, [loadSources]);

  useEffect(() => {
    if (!isApiConfigured) return;
    getCategories()
      .then(setCategories)
      .catch((err) => console.warn('Gagal memuat kategori:', err));
  }, []);

  // Debounce search query
  useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedSearch(searchQuery);
      setCandidateSkip(0);
    }, 300);
    return () => clearTimeout(handler);
  }, [searchQuery]);

  // --------------------------------------------------------------------------
  // 2. Polling Scan Session during Step 2
  // --------------------------------------------------------------------------
  const isScanTerminal = useCallback((data: ScanSessionResponse | null): boolean => {
    if (!data) return false;
    return (
      data.status === 'siap_dipilih' ||
      data.status === 'selesai' ||
      data.status === 'gagal' ||
      data.status === 'dibatalkan'
    );
  }, []);

  const scanPolling = usePolling<ScanSessionResponse>({
    fn: (signal) => {
      if (!activeScanId) throw new Error('No active scan ID');
      return getScan(activeScanId, signal);
    },
    isTerminal: isScanTerminal,
    interval: 2000,
    enabled: Boolean(isApiConfigured && activeScanId && step === 2),
    resetKey: activeScanId,
    onSuccess: (data) => {
      setManualScanSession(data);
      if (data.status === 'siap_dipilih' && scanPerluSelarasRef.current.has(data.id)) {
        scanPerluSelarasRef.current.delete(data.id);
        void handleSelectAllNew();
      }
    },
    onError: (err) => {
      console.error('Scan polling error:', err);
    },
    maxConsecutiveErrors: 3,
  });

  // --------------------------------------------------------------------------
  // 3. Polling Pull Progress during Step 3
  // --------------------------------------------------------------------------
  const isPullTerminal = useCallback((data: ScanSessionResponse | null): boolean => {
    if (!data) return false;
    return (
      data.status === 'selesai' ||
      data.status === 'gagal' ||
      data.status === 'dibatalkan'
    );
  }, []);

  const pullPolling = usePolling<ScanSessionResponse>({
    fn: (signal) => {
      if (!activeScanId) throw new Error('No active scan ID');
      return getScan(activeScanId, signal);
    },
    isTerminal: isPullTerminal,
    interval: 2000,
    enabled: Boolean(isApiConfigured && activeScanId && step === 3 && isPullRunning),
    resetKey: activeScanId,
    onSuccess: (data) => {
      setManualScanSession(data);
      if (data.status === 'selesai') {
        setIsPullRunning(false);
        // Load pulled candidates with pull outcome
        getScanCandidates(data.id, { selected: true, limit: 200 })
          .then((res) => {
            if (res.items && res.items.length > 0) {
              setCandidates(res.items);
            }
            setStep(4);
          })
          .catch((err) => {
            console.warn('Gagal memuat rincian hasil penarikan:', err);
            setStep(4);
          });
      } else if (data.status === 'gagal' || data.status === 'dibatalkan') {
        setIsPullRunning(false);
        setPullError(
          data.error_message ||
            'Penarikan dokumen gagal atau dibatalkan sebelum selesai.'
        );
      }
    },
    onError: (err) => {
      console.error('Pull polling error:', err);
    },
    maxConsecutiveErrors: 3,
  });

  // Derived scanSession prioritizing explicit updates (selection/terminal) over stale polling cache
  const activeScanPollData = scanPolling.data?.id === activeScanId ? scanPolling.data : null;
  const activePullPollData = pullPolling.data?.id === activeScanId ? pullPolling.data : null;
  const scanSession =
    step === 3 && isPullRunning
      ? activePullPollData || manualScanSession
      : manualScanSession || (step === 3 ? activePullPollData : activeScanPollData);
  const setScanSession = useCallback((session: ScanSessionResponse | null) => {
    setManualScanSession(session);
  }, []);

  // --------------------------------------------------------------------------
  // 4. Load Candidates when scan session is ready
  // --------------------------------------------------------------------------
  const fetchCandidatePage = useCallback(
    async (scanId: number, signal?: AbortSignal) => {
      const res = await getScanCandidates(
        scanId,
        {
          skip: candidateSkip,
          limit: candidateLimit,
          match_status: matchTab === 'all' ? undefined : matchTab,
          doc_kind: docKindFilter === 'all' ? undefined : docKindFilter,
          q: debouncedSearch.trim() || undefined,
        },
        signal
      );
      return res;
    },
    [candidateSkip, candidateLimit, matchTab, docKindFilter, debouncedSearch]
  );

  const loadCandidates = useCallback(async () => {
    if (!activeScanId) return;
    void Promise.resolve().then(() => {
      setIsLoadingCandidates(true);
      setCandidateError(null);
    });
    try {
      const res = await fetchCandidatePage(activeScanId);
      setCandidates(res.items || []);
      setCandidateTotal(res.total || 0);
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (err instanceof Error && err.name === 'AbortError') return;
      setCandidateError(
        formatIngestApiError(err, 'Gagal memuat daftar kandidat URL dari peladen.')
      );
    } finally {
      setIsLoadingCandidates(false);
    }
  }, [activeScanId, fetchCandidatePage]);

  useEffect(() => {
    if (!activeScanId || step !== 2) return;
    const status = scanSession?.status;
    if (status !== 'siap_dipilih' && status !== 'selesai' && status !== 'dibatalkan') return;

    const controller = new AbortController();
    let mounted = true;

    void Promise.resolve().then(() => {
      if (!mounted) return;
      setIsLoadingCandidates(true);
      setCandidateError(null);
    });

    fetchCandidatePage(activeScanId, controller.signal)
      .then((res) => {
        if (!mounted) return;
        setCandidates(res.items || []);
        setCandidateTotal(res.total || 0);
        setIsLoadingCandidates(false);
      })
      .catch((err: unknown) => {
        if (!mounted) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof Error && err.name === 'AbortError') return;
        setCandidateError(
          formatIngestApiError(err, 'Gagal memuat daftar kandidat URL dari peladen.')
        );
        setIsLoadingCandidates(false);
      });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, [activeScanId, step, scanSession?.status, fetchCandidatePage]);


  // --------------------------------------------------------------------------
  // Event Handlers for Source Modal
  // --------------------------------------------------------------------------
  const handleOpenAddSource = () => {
    setEditingSource(null);
    setSourceModalMode('create');
    setSourceModalOpenCount((c) => c + 1);
    setSourceActionError(null);
    setIsSourceModalOpen(true);
  };

  const handleOpenEditSource = (source: ScrapingSourceResponse) => {
    setEditingSource(source);
    setSourceModalMode('edit');
    setSourceModalOpenCount((c) => c + 1);
    setSourceActionError(null);
    setIsSourceModalOpen(true);
  };

  const handleSaveSource = async (payload: ScrapingSourceCreate | ScrapingSourceUpdate) => {
    setSourceActionError(null);
    setScanInitError(null);

    if (sourceModalMode === 'edit' && editingSource) {
      const updated = await updateScrapingSource(editingSource.id, payload as ScrapingSourceUpdate);
      setSources((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      if (selectedSource?.id === updated.id) {
        setSelectedSource(updated);
        setCrawlDepth(updated.crawl_depth || 1);
      }
      setSourceSuccessMessage(`Konfigurasi sumber "${updated.name}" berhasil diperbarui.`);
      void getScrapingSources().then(setSources).catch(() => {});
    } else {
      const created = await createScrapingSource(payload as ScrapingSourceCreate);
      setSources((prev) => [created, ...prev]);
      setSelectedSource(created);
      setCrawlDepth(created.crawl_depth || 1);
      setSourceSuccessMessage(`Sumber "${created.name}" (${alamatSumberTampil(created.url)}) berhasil ditambahkan dan dipilih.`);
      void loadSources(created.id);
    }
  };

  const handleToggleActiveSource = async (source: ScrapingSourceResponse) => {
    setSourceActionError(null);
    try {
      const updated = await updateScrapingSource(source.id, { is_active: !source.is_active });
      setSources((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      if (selectedSource?.id === updated.id) {
        setSelectedSource(updated);
      }
      setSourceSuccessMessage(
        `Sumber "${updated.name}" sekarang ${updated.is_active ? 'diaktifkan' : 'dinonaktifkan'}.`
      );
    } catch (err: unknown) {
      setSourceActionError(
        formatIngestApiError(err, 'Gagal mengubah status aktif sumber regulasi.')
      );
    }
  };

  const handleDeleteSource = async () => {
    if (!sourceToDelete || isDeletingSource) return;
    setIsDeletingSource(true);
    setSourceActionError(null);
    try {
      const deletedName = sourceToDelete.name;
      const deletedId = sourceToDelete.id;
      await deleteScrapingSource(deletedId);
      setSources((prev) => prev.filter((s) => s.id !== deletedId));
      if (selectedSource?.id === deletedId) {
        const remaining = sources.filter(
          (s) => s.id !== deletedId && (s.source_type === 'situs_web' || s.source_type === 'onedrive_public')
        );
        setSelectedSource(remaining.length > 0 ? remaining[0] : null);
      }
      setSourceToDelete(null);
      setSourceSuccessMessage(`Sumber "${deletedName}" berhasil dihapus.`);
    } catch (err: unknown) {
      setSourceToDelete(null);
      setSourceActionError(
        formatIngestApiError(err, 'Gagal menghapus sumber regulasi. Silakan coba kembali.')
      );
    } finally {
      setIsDeletingSource(false);
    }
  };

  // --------------------------------------------------------------------------
  // Start Scan Flow (Step 1 -> 2)
  // --------------------------------------------------------------------------
  const klasifikasiSumber: 'publik' | 'non_publik' =
    selectedSource?.default_access_classification === 'non_publik' ? 'non_publik' : 'publik';
  const klasifikasiScan =
    klasifikasiPilihan && klasifikasiPilihan.sourceId === selectedSource?.id ? klasifikasiPilihan.nilai : klasifikasiSumber;

  const handleStartScan = async () => {
    if (!isApiConfigured) {
      // Mock Mode Flow
      setStep(2);
      setMockProgress(10);
      const timer = setInterval(() => {
        setMockProgress((prev) => {
          if (prev >= 100) {
            clearInterval(timer);
            return 100;
          }
          return prev + 25;
        });
      }, 500);
      return;
    }

    if (!selectedSource) {
      setScanInitError('Pilih salah satu sumber regulasi terdaftar terlebih dahulu.');
      return;
    }
    if (isScanSubmittingRef.current || isScanInitiating) return;

    isScanSubmittingRef.current = true;
    setIsScanInitiating(true);
    setScanInitError(null);
    setScanActionError(null);
    setSourceSuccessMessage(null);
    setManualScanSession(null);
    setCandidates([]);
    setCandidateTotal(0);
    setCandidateSkip(0);
    setCandidateError(null);
    setSelectionError(null);
    setRejectedSelections([]);
    setPullError(null);
    setPullStatusMessage(null);

    try {
      if (isApiConfigured && klasifikasiScan !== klasifikasiSumber) {
        try {
          const updated = await updateScrapingSource(selectedSource.id, {
            default_access_classification: klasifikasiScan,
          } as ScrapingSourceUpdate);
          setSelectedSource(updated);
          setKlasifikasiPilihan(null);
        } catch (err: unknown) {
          setScanInitError(
            formatIngestApiError(err, 'Gagal menyimpan klasifikasi akses sumber. Pemindaian belum dimulai.')
          );
          return;
        }
      }

      const scanPayload: ScanCreate = {
        source_id: selectedSource.id,
        crawl_depth: crawlDepth,
        max_pages: maxPages,
      };
      const res = await createScan(scanPayload);

      setLastScanParams(scanPayload);
      scanPerluSelarasRef.current.add(res.scan_id);
      setActiveScanId(res.scan_id);
      setStep(2);
    } catch (err: unknown) {
      setScanInitError(
        formatIngestApiError(err, 'Gagal memulai pemindaian sumber. Silakan coba kembali.')
      );
    } finally {
      isScanSubmittingRef.current = false;
      setIsScanInitiating(false);
    }
  };

  // Retry Failed/Cancelled Scan using same source & parameters
  const handleRetryScan = async () => {
    if (!isApiConfigured) {
      handleResetFlow();
      return;
    }
    if (isScanSubmittingRef.current || isRetryingScan || isScanInitiating) return;

    const recoveredSourceId =
      scanSession?.source_id ?? lastScanParams?.source_id ?? selectedSource?.id ?? null;

    if (!recoveredSourceId) {
      setScanActionError(
        'Informasi sumber pemindaian sebelumnya tidak tersedia. Silakan kembali ke konfigurasi untuk memilih sumber.'
      );
      return;
    }

    const rawDepth =
      scanSession?.crawl_depth ??
      lastScanParams?.crawl_depth ??
      (selectedSource && selectedSource.id === recoveredSourceId ? crawlDepth : undefined);
    const validDepth =
      typeof rawDepth === 'number' && rawDepth >= 1 && rawDepth <= 5 ? rawDepth : undefined;

    const statsMaxPages =
      scanSession?.stats &&
      typeof scanSession.stats.max_pages === 'number' &&
      scanSession.stats.max_pages >= 1
        ? scanSession.stats.max_pages
        : undefined;
    const rawMaxPages =
      statsMaxPages ??
      lastScanParams?.max_pages ??
      (selectedSource && selectedSource.id === recoveredSourceId ? maxPages : undefined);
    const validMaxPages =
      typeof rawMaxPages === 'number' && rawMaxPages >= 1 ? rawMaxPages : undefined;

    const adapter =
      scanSession?.crawler_adapter ?? lastScanParams?.crawler_adapter ?? undefined;

    const retryPayload: ScanCreate = {
      source_id: recoveredSourceId,
      ...(validDepth !== undefined ? { crawl_depth: validDepth } : {}),
      ...(validMaxPages !== undefined ? { max_pages: validMaxPages } : {}),
      ...(adapter ? { crawler_adapter: adapter } : {}),
    };

    isScanSubmittingRef.current = true;
    setIsRetryingScan(true);
    setScanActionError(null);

    try {
      const res = await createScan(retryPayload);

      setLastScanParams(retryPayload);
      setManualScanSession(null);
      setCandidates([]);
      setCandidateTotal(0);
      setCandidateSkip(0);
      setCandidateError(null);
      setSelectionError(null);
      setRejectedSelections([]);
      setPullError(null);
      setPullStatusMessage(null);
      scanPerluSelarasRef.current.add(res.scan_id);
      setActiveScanId(res.scan_id);
      setStep(2);
    } catch (err: unknown) {
      setScanActionError(
        formatIngestApiError(
          err,
          'Gagal memindai ulang sumber. Silakan coba kembali atau kembali ke konfigurasi.'
        )
      );
    } finally {
      isScanSubmittingRef.current = false;
      setIsRetryingScan(false);
    }
  };

  // Cancel Scan Handler
  const handleCancelScan = async () => {
    if (!isApiConfigured) {
      setStep(1);
      return;
    }
    if (!activeScanId || isCancellingScan) return;

    setIsCancellingScan(true);
    setScanActionError(null);
    try {
      const res = await cancelScan(activeScanId);
      setScanSession(res);
    } catch (err: unknown) {
      setScanActionError(
        formatIngestApiError(err, 'Gagal membatalkan pemindaian. Silakan coba kembali.')
      );
    } finally {
      setIsCancellingScan(false);
    }
  };

  // --------------------------------------------------------------------------
  // Selection Handlers (Candidate Selection)
  // --------------------------------------------------------------------------
  const applySelectionSummary = useCallback((summary: ScanSessionResponse['candidates_summary']) => {
    setManualScanSession((prev) => (prev ? { ...prev, candidates_summary: summary } : prev));
  }, []);

  const handleToggleCandidate = async (cand: CandidateResponse) => {
    if (!isApiConfigured || !activeScanId || isSelectionSubmittingRef.current) return;
    isSelectionSubmittingRef.current = true;
    setIsUpdatingSelection(true);
    setSelectionError(null);
    try {
      const nextSelected = !cand.selected;
      const res = await updateScanSelection(activeScanId, {
        action: 'set',
        candidate_ids: [cand.id],
        selected: nextSelected,
      });

      const rejectedSet = new Set((res.rejected_ids || []).map((r) => r.id));
      if (!rejectedSet.has(cand.id)) {
        setCandidates((prev) =>
          prev.map((c) => (c.id === cand.id ? { ...c, selected: nextSelected } : c))
        );
      }

      applySelectionSummary(res.summary);
      setRejectedSelections(res.rejected_ids || []);
    } catch (err: unknown) {
      setSelectionError(
        formatIngestApiError(err, 'Gagal memperbarui pilihan kandidat. Silakan coba kembali.')
      );
    } finally {
      isSelectionSubmittingRef.current = false;
      setIsUpdatingSelection(false);
    }
  };

  const handleSelectAllNew = async () => {
    if (!isApiConfigured || !activeScanId || isSelectionSubmittingRef.current) return;
    isSelectionSubmittingRef.current = true;
    setIsUpdatingSelection(true);
    setSelectionError(null);
    try {
      const res = await updateScanSelection(activeScanId, {
        action: 'select_all_new',
      });

      await loadCandidates();
      applySelectionSummary(res.summary);
      setRejectedSelections(res.rejected_ids || []);
    } catch (err: unknown) {
      setSelectionError(
        formatIngestApiError(err, 'Gagal memilih seluruh kandidat baru. Silakan coba kembali.')
      );
    } finally {
      isSelectionSubmittingRef.current = false;
      setIsUpdatingSelection(false);
    }
  };

  const handleSelectNone = async () => {
    if (!isApiConfigured || !activeScanId || isSelectionSubmittingRef.current) return;
    isSelectionSubmittingRef.current = true;
    setIsUpdatingSelection(true);
    setSelectionError(null);
    try {
      const res = await updateScanSelection(activeScanId, {
        action: 'select_none',
      });

      await loadCandidates();
      applySelectionSummary(res.summary);
      setRejectedSelections([]);
    } catch (err: unknown) {
      setSelectionError(
        formatIngestApiError(err, 'Gagal menghapus pilihan kandidat. Silakan coba kembali.')
      );
    } finally {
      isSelectionSubmittingRef.current = false;
      setIsUpdatingSelection(false);
    }
  };

  // --------------------------------------------------------------------------
  // Start Pull Flow (Step 2 -> 3 -> 4)
  // --------------------------------------------------------------------------
  const handleProceedToPull = () => {
    setPullError(null);
    setPullStatusMessage(null);
    setStep(3);
  };

  const handleExecutePull = async () => {
    if (!isApiConfigured) {
      // Mock pull execution
      if (isPullSubmittingRef.current || isPullRunning) return;
      isPullSubmittingRef.current = true;
      setIsPullRunning(true);
      setMockPullProgress(10);
      const timer = setInterval(() => {
        setMockPullProgress((prev) => {
          if (prev >= 100) {
            clearInterval(timer);
            setIsPullRunning(false);
            isPullSubmittingRef.current = false;
            setStep(4);
            return 100;
          }
          return prev + 30;
        });
      }, 600);
      return;
    }

    if (!activeScanId || isPullSubmittingRef.current || isPullInitiating || isPullRunning) {
      return;
    }

    isPullSubmittingRef.current = true;
    setIsPullInitiating(true);
    setPullError(null);
    setPullStatusMessage(null);

    try {
      const res = await startScanPull(
        activeScanId,
        {
          destination: pullDestination,
          category_id: selectedCategoryId || null,
          naming_format: namingFormat.length > 0 ? namingFormat : null,
          naming_separator: namingSeparator || ' ',
        },
        false // asynchronous (wait=false)
      );

      if ('status' in res && res.status === 'selesai') {
        setManualScanSession(res as ScanSessionResponse);
        const pulledRes = await getScanCandidates(activeScanId, { selected: true, limit: 200 });
        if (pulledRes.items && pulledRes.items.length > 0) {
          setCandidates(pulledRes.items);
        }
        setStep(4);
      } else {
        if ('message' in res && typeof res.message === 'string') {
          setPullStatusMessage(res.message);
        }
        setIsPullRunning(true);
      }
    } catch (err: unknown) {
      setPullError(
        formatIngestApiError(err, 'Gagal memulai penarikan dokumen terpilih. Silakan coba kembali.')
      );
    } finally {
      isPullSubmittingRef.current = false;
      setIsPullInitiating(false);
    }
  };

  // Reset to Step 1
  const handleResetFlow = () => {
    setStep(1);
    setActiveScanId(null);
    setScanSession(null);
    setLastScanParams(null);
    setIsRetryingScan(false);
    setScanActionError(null);
    setCandidates([]);
    setCandidateTotal(0);
    setCandidateSkip(0);
    setCandidateError(null);
    setSelectionError(null);
    setRejectedSelections([]);
    setPullError(null);
    setPullStatusMessage(null);
    setMockProgress(0);
    setMockPullProgress(0);
    setIsPullRunning(false);
    isSelectionSubmittingRef.current = false;
    isPullSubmittingRef.current = false;
  };

  // Sample metadata for naming preview
  const firstSelectedCandidate = candidates.find((c) => c.selected);
  const sampleForNaming: NamingSampleInput = firstSelectedCandidate
    ? {
        regulation_number: firstSelectedCandidate.regulation_number,
        title: firstSelectedCandidate.document_title || firstSelectedCandidate.filename,
        regulation_type: firstSelectedCandidate.regulation_type,
        bidang: firstSelectedCandidate.bidang,
        regulation_year: firstSelectedCandidate.regulation_year,
      }
    : {
        regulation_number: 'POJK 11/POJK.03/2024',
        title: 'Ketahanan dan Keamanan Siber Bank Umum',
        regulation_type: 'POJK',
        regulation_year: 2024,
        bidang: 'perbankan',
      };

  // Status checks for UI
  const isScanningActive =
    scanSession?.status === 'antrian' ||
    scanSession?.status === 'memindai' ||
    (step === 2 && !scanSession && !scanPolling.error);
  const isScanReady =
    scanSession?.status === 'siap_dipilih' || scanSession?.status === 'selesai';
  const isScanCancelled = scanSession?.status === 'dibatalkan';
  const isScanFailed = scanSession?.status === 'gagal';

  // --------------------------------------------------------------------------
  // RENDER STEP 1: Konfigurasi Parameter Scraping
  // --------------------------------------------------------------------------
  if (step === 1) {
    return (
      <div className="space-y-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in duration-300">
          <div className="flex justify-between items-center mb-2">
            <h3 className="text-lg font-bold text-gray-900">Parameter Scraping URL</h3>
            <span className="inline-flex items-center bg-gray-100 text-gray-700 text-xs font-semibold px-2.5 py-1 rounded-full">
              <span className="w-1.5 h-1.5 bg-red-700 rounded-full mr-1.5"></span>
              Tahap 1: Konfigurasi Sumber & Parameter
            </span>
          </div>
          <p className="text-gray-600 text-sm mb-6">
            Pilih sumber regulasi terdaftar atau tambahkan URL portal baru untuk memindai berkas PDF.
          </p>

          {sourceSuccessMessage && (
            <div
              role="status"
              className="mb-4 p-3.5 bg-emerald-50 border border-emerald-200 rounded-xl flex items-start justify-between gap-2 text-xs text-emerald-800"
            >
              <div className="flex items-start gap-2">
                <CheckCircle size={16} className="text-emerald-600 shrink-0 mt-0.5" />
                <span>{sourceSuccessMessage}</span>
              </div>
              <button
                type="button"
                onClick={() => setSourceSuccessMessage(null)}
                aria-label="Tutup notifikasi sukses sumber"
                className="p-0.5 text-emerald-600 hover:text-emerald-800 rounded cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {sourceActionError && (
            <div
              role="alert"
              className="mb-4 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start justify-between gap-2 text-xs text-red-700"
            >
              <div className="flex items-start gap-2">
                <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
                <span>{sourceActionError}</span>
              </div>
              <button
                type="button"
                onClick={() => setSourceActionError(null)}
                aria-label="Tutup pesan galat sumber"
                className="p-0.5 text-red-500 hover:text-red-700 rounded cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {scanInitError && (
            <div
              role="alert"
              className="mb-5 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start text-xs text-red-700"
            >
              <AlertCircle size={16} className="text-red-600 mr-2 shrink-0 mt-0.5" />
              <span>{scanInitError}</span>
            </div>
          )}

          <div className="space-y-6">
            {/* Pemilih Sumber Terdaftar */}
            {isApiConfigured ? (
              <SourcePicker
                sources={sources}
                selectedSourceId={selectedSource?.id || null}
                onSelectSource={(s) => {
                  setSelectedSource(s);
                  setCrawlDepth(s.crawl_depth || 1);
                  if (s.default_naming_format) {
                    setNamingFormat(s.default_naming_format);
                  }
                  if (s.default_naming_separator) {
                    setNamingSeparator(s.default_naming_separator);
                  }
                }}
                onAddSourceClick={handleOpenAddSource}
                onEditSourceClick={handleOpenEditSource}
                onDeleteSourceClick={(s) => setSourceToDelete(s)}
                onToggleActiveClick={handleToggleActiveSource}
                isLoading={isLoadingSources}
                error={sourcesError}
                onRetry={() => {
                  void loadSources();
                }}
              />
            ) : (
              // Mode contoh static input
              <div>
                <label className="block text-sm font-medium text-gray-900 mb-1">
                  URL Sumber Regulasi (Mode Contoh)
                </label>
                <input
                  type="text"
                  readOnly
                  value="https://jdih.ojk.go.id/peraturan/sektor-perbankan"
                  className="block w-full px-3.5 py-2.5 border border-gray-300 rounded-lg text-sm bg-gray-50 text-gray-700 font-mono"
                />
              </div>
            )}

            {/* Parameter Batas Halaman, Kedalaman, Kategori */}
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5 pt-2 border-t border-gray-100">
              {/* Kedalaman Scraping */}
              <div>
                <label className="block text-sm font-semibold text-gray-900 mb-1">
                  Kedalaman Scraping
                </label>
                <select
                  value={crawlDepth}
                  onChange={(e) => setCrawlDepth(Number(e.target.value))}
                  className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                >
                  <option value={1}>1 Level (Halaman Ini Saja)</option>
                  <option value={2}>2 Level (Rekomendasi)</option>
                  <option value={3}>3 Level (Mendalam)</option>
                  <option value={4}>4 Level (Sangat Dalam)</option>
                </select>
                <p className="text-[11px] text-gray-500 mt-1">
                  Menentukan seberapa dalam tautan sub-halaman dijelajahi.
                </p>
              </div>

              {/* Batas Halaman */}
              <div>
                <label className="block text-sm font-semibold text-gray-900 mb-1">
                  Batas Halaman
                </label>
                <select
                  value={maxPages}
                  onChange={(e) => {
                    const val = Number(e.target.value);
                    setMaxPages(val);
                    setAllPagesWarning(val >= MAX_PAGES_PENUH);
                  }}
                  className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                >
                  <option value={1}>1 Halaman (Uji Cepat)</option>
                  <option value={3}>3 Halaman (Standar - 3 halaman)</option>
                  <option value={5}>5 Halaman (Luas)</option>
                  <option value={10}>10 Halaman (Banyak)</option>
                  <option value={MAX_PAGES_PENUH}>Semua Halaman (Penuh)</option>
                </select>
                <p className="text-[11px] text-gray-500 mt-1">
                  Membatasi jumlah halaman perambatan crawler.
                </p>
              </div>

              {/* Kategori Target */}
              <div>
                <label className="block text-sm font-semibold text-gray-900 mb-1">
                  Kategori Target KB
                </label>
                <select
                  value={selectedCategoryId ?? ''}
                  onChange={(e) =>
                    setSelectedCategoryId(e.target.value ? Number(e.target.value) : null)
                  }
                  className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                >
                  <option value="">Semua Kategori (Otomatis)</option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                <p className="text-[11px] text-gray-500 mt-1">
                  Penempatan otomatis ke struktur folder Knowledge Base.
                </p>
              </div>

              {/* Klasifikasi Akses */}
              <div>
                <label htmlFor="select-scrape-klasifikasi" className="block text-sm font-semibold text-gray-900 mb-1">
                  Klasifikasi Akses
                </label>
                <select
                  id="select-scrape-klasifikasi"
                  value={klasifikasiScan}
                  disabled={!selectedSource}
                  onChange={(e) =>
                    selectedSource &&
                    setKlasifikasiPilihan({ sourceId: selectedSource.id, nilai: e.target.value as 'publik' | 'non_publik' })
                  }
                  className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500 disabled:bg-gray-100"
                >
                  <option value="publik">Publik (Terbuka)</option>
                  <option value="non_publik">Non-Publik (Internal)</option>
                </select>
                <p className={`text-[11px] mt-1 ${selectedSource && klasifikasiScan !== klasifikasiSumber ? 'text-amber-700' : 'text-gray-500'}`}>
                  {selectedSource && klasifikasiScan !== klasifikasiSumber
                    ? 'Klasifikasi bawaan sumber ini akan diperbarui saat pemindaian dimulai.'
                    : 'Hak akses dokumen hasil pemindaian (mengikuti pengaturan sumber).'}
                </p>
              </div>
            </div>

            {/* Peringatan jika memilih semua halaman */}
            {allPagesWarning && (
              <div className="p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-start text-xs text-amber-800 animate-in fade-in">
                <AlertTriangle size={16} className="text-amber-600 mr-2 shrink-0 mt-0.5" />
                <div>
                  <span className="font-bold">Perhatian: Pemindaian Penuh Seluruh Halaman</span>
                  <p className="mt-0.5">
                    Memindai seluruh portal (misal: JDIH OJK) membutuhkan waktu sekitar ±50 menit
                    dan akan mengunduh ribuan dokumen. Disarankan menggunakan batas 3 atau 5 halaman
                    untuk pengujian reguler.
                  </p>
                </div>
              </div>
            )}

            {/* Format Penamaan Berkas Dinamis */}
            <div className="pt-2 border-t border-gray-100">
              <NamingFormatPicker
                value={namingFormat}
                onChange={setNamingFormat}
                separator={namingSeparator}
                onSeparatorChange={setNamingSeparator}
                sampleInput={sampleForNaming}
              />
            </div>

            {/* Info Box */}
            <div className="bg-[#F8F9FA] border border-gray-100 rounded-xl p-4 flex items-start text-xs text-gray-600">
              <Layers size={18} className="text-red-700 mr-3 shrink-0 mt-0.5" />
              <div>
                <span className="font-bold text-gray-900 block mb-0.5">
                  Pipeline Ingest Regulasi HERO
                </span>
                Sistem akan merambati situs web sumber, mendeteksi berkas PDF baru dan membandingkan
                hash dengan koleksi Knowledge Base agar terhindar dari duplikasi berkas.
              </div>
            </div>

            {/* Tombol Eksekusi Mulai Scraping */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2">
              <div className="text-xs text-amber-700">
                {isApiConfigured && selectedSource && !selectedSource.is_active && (
                  <span>
                    Sumber terpilih sedang nonaktif. Aktifkan sumber atau pilih sumber lain untuk
                    memulai pemindaian.
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={handleStartScan}
                disabled={
                  isScanInitiating ||
                  (isApiConfigured && (!selectedSource || !selectedSource.is_active))
                }
                className="inline-flex items-center justify-center px-6 py-2.5 bg-red-700 hover:bg-red-800 text-white font-semibold text-sm rounded-lg shadow-sm transition-all disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                {isScanInitiating ? (
                  <>
                    <Loader2 size={16} className="animate-spin mr-2" />
                    Menjadwalkan Pemindaian...
                  </>
                ) : (
                  <>
                    Mulai Scraping URL
                    <ArrowRight size={16} className="ml-2" />
                  </>
                )}
              </button>
            </div>
          </div>
        </div>

        {/* Riwayat Scraping Terakhir */}
        <JobHistory
          onSelectScan={(scan) => {
            setActiveScanId(scan.id);
            setScanSession(scan);
            setScanActionError(null);
            setCandidates([]);
            setCandidateTotal(0);
            setCandidateSkip(0);
            setCandidateError(null);
            setSelectionError(null);
            setRejectedSelections([]);
            if (scan.source_id) {
              const recoveredMaxPages =
                scan.stats &&
                typeof scan.stats.max_pages === 'number' &&
                scan.stats.max_pages >= 1
                  ? scan.stats.max_pages
                  : undefined;
              setLastScanParams({
                source_id: scan.source_id,
                ...(scan.crawl_depth >= 1 && scan.crawl_depth <= 5
                  ? { crawl_depth: scan.crawl_depth }
                  : {}),
                ...(recoveredMaxPages !== undefined ? { max_pages: recoveredMaxPages } : {}),
                ...(scan.crawler_adapter ? { crawler_adapter: scan.crawler_adapter } : {}),
              });
            } else {
              setLastScanParams(null);
            }
            setStep(2);
          }}
        />

        {/* Modal Tambah/Ubah Sumber */}
        <SourceFormModal
          key={
            editingSource
              ? `edit-${editingSource.id}-${sourceModalOpenCount}`
              : `new-source-${sourceModalOpenCount}`
          }
          isOpen={isSourceModalOpen}
          mode={sourceModalMode}
          initialData={editingSource}
          onClose={() => setIsSourceModalOpen(false)}
          onSubmit={handleSaveSource}
        />

        {/* Modal Konfirmasi Hapus Sumber */}
        {sourceToDelete && (
          <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
            <div className="bg-white rounded-xl shadow-xl max-w-sm w-full p-6 space-y-4 border border-gray-100">
              <div className="w-12 h-12 rounded-full bg-red-100 text-red-700 flex items-center justify-center mx-auto">
                <AlertCircle size={24} />
              </div>
              <div className="text-center">
                <h4 className="text-base font-bold text-gray-900">Hapus Sumber Regulasi?</h4>
                <p className="text-xs text-gray-500 mt-1">
                  Sumber <span className="font-semibold text-gray-800">{sourceToDelete.name}</span>{' '}
                  akan dihapus dari daftar perambatan.
                </p>
              </div>
              <div className="flex items-center justify-end space-x-3 pt-2">
                <button
                  type="button"
                  disabled={isDeletingSource}
                  onClick={() => setSourceToDelete(null)}
                  className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 hover:bg-gray-50 disabled:opacity-50"
                >
                  Batal
                </button>
                <button
                  type="button"
                  disabled={isDeletingSource}
                  onClick={handleDeleteSource}
                  className="px-4 py-2 bg-red-700 hover:bg-red-800 text-white rounded-lg text-xs font-semibold shadow-sm inline-flex items-center disabled:opacity-50"
                >
                  {isDeletingSource && <Loader2 size={13} className="animate-spin mr-1.5" />}
                  Ya, Hapus
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  // --------------------------------------------------------------------------
  // RENDER STEP 2: Status Pemindaian & Pilihan Kandidat
  // --------------------------------------------------------------------------
  if (step === 2) {
    // Mode Contoh (Mock)
    if (!isApiConfigured) {
      const isMockDone = mockProgress >= 100;
      return (
        <div className="space-y-6">
          <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6">
            <div className="flex justify-between items-center mb-4">
              <div>
                <h3 className="text-lg font-bold text-gray-900">
                  {isMockDone ? 'Kandidat Berkas Terdeteksi (Mode Contoh)' : 'Memindai URL...'}
                </h3>
                <p className="text-xs text-gray-500">
                  https://jdih.ojk.go.id/peraturan/sektor-perbankan
                </p>
              </div>
              <span className="text-xs font-semibold bg-gray-100 px-3 py-1 rounded-full text-gray-700">
                Tahap 2: Seleksi Berkas
              </span>
            </div>

            {!isMockDone ? (
              <div className="py-12 text-center space-y-4">
                <Loader2 size={36} className="animate-spin text-red-600 mx-auto" />
                <p className="text-sm font-semibold text-gray-800">
                  Merambati halaman regulasi... ({mockProgress}%)
                </p>
                <div className="max-w-md mx-auto bg-gray-200 rounded-full h-2 overflow-hidden">
                  <div
                    className="bg-red-700 h-2 transition-all duration-300"
                    style={{ width: `${mockProgress}%` }}
                  ></div>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="p-3 bg-blue-50 border border-blue-200 rounded-lg text-xs text-blue-800 flex items-center justify-between">
                  <span>
                    Ditemukan <strong>{mockDocs.length}</strong> dokumen regulasi. Pilih berkas yang
                    ingin ditarik ke sistem.
                  </span>
                  <span className="font-semibold text-blue-900">
                    {mockSelectedNums.length} dipilih
                  </span>
                </div>

                <div className="border border-gray-200 rounded-xl overflow-hidden">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-gray-50 text-gray-600 font-bold uppercase tracking-wider text-[11px] border-b">
                      <tr>
                        <th className="p-3 w-10 text-center">Centang</th>
                        <th className="p-3">Judul Regulasi</th>
                        <th className="p-3">Nomor</th>
                        <th className="p-3">Jenis</th>
                        <th className="p-3">Tahun</th>
                        <th className="p-3">Keberlakuan</th>
                        <th className="p-3">Status KB</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-100">
                      {mockDocs.map((doc) => {
                        const isChecked = mockSelectedNums.includes(doc.num);
                        return (
                          <tr key={doc.num} className="hover:bg-gray-50">
                            <td className="p-3 text-center">
                              <input
                                type="checkbox"
                                checked={isChecked}
                                onChange={() => {
                                  setMockSelectedNums((prev) =>
                                    prev.includes(doc.num)
                                      ? prev.filter((n) => n !== doc.num)
                                      : [...prev, doc.num]
                                  );
                                }}
                                className="rounded text-red-600"
                              />
                            </td>
                            <td className="p-3 font-semibold text-gray-900">{doc.title}</td>
                            <td className="p-3 text-gray-700">{doc.num}</td>
                            <td className="p-3">{doc.type}</td>
                            <td className="p-3">{doc.year}</td>
                            <td className="p-3">
                              <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-semibold text-[10px]">
                                {doc.regStatus}
                              </span>
                            </td>
                            <td className="p-3">
                              <span
                                className={`px-2 py-0.5 rounded-full font-semibold text-[10px] ${
                                  doc.kbsStatus === 'Baru'
                                    ? 'bg-blue-50 text-blue-700'
                                    : 'bg-gray-100 text-gray-700'
                                }`}
                              >
                                {doc.kbsStatus}
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <div className="flex justify-between items-center pt-3 border-t">
                  <button
                    type="button"
                    onClick={handleResetFlow}
                    className="px-4 py-2 border rounded-lg text-xs font-semibold text-gray-700"
                  >
                    Batal & Kembali
                  </button>
                  <button
                    type="button"
                    onClick={handleProceedToPull}
                    className="px-5 py-2 bg-red-700 hover:bg-red-800 text-white rounded-lg text-xs font-semibold"
                  >
                    Lanjut ke Penarikan ({mockSelectedNums.length})
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      );
    }

    // Mode API Nyata
    return (
      <div className="space-y-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in duration-300">
          {/* Header Status Sesi */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-gray-100 gap-3">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-lg font-bold text-gray-900">
                  {isScanReady ? 'Daftar Kandidat Berkas' : 'Memindai Sumber Regulasi'}
                </h3>
                <span
                  className={`text-xs font-semibold px-2.5 py-0.5 rounded-full border ${
                    isScanningActive
                      ? 'bg-amber-50 text-amber-700 border-amber-200'
                      : isScanReady
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-red-50 text-red-700 border-red-200'
                  }`}
                >
                  {getStatusPindaiLabel(scanSession?.status)}
                </span>
              </div>
              <p className="text-xs text-gray-500 font-mono mt-1 break-all max-w-xl">
                {alamatSumberTampil(scanSession?.start_url || selectedSource?.url)}
              </p>
            </div>

            <div className="flex items-center space-x-3 shrink-0">
              {isScanningActive && scanSession && (
                <button
                  type="button"
                  disabled={isCancellingScan}
                  onClick={handleCancelScan}
                  className="px-3 py-1.5 border border-red-200 bg-red-50 hover:bg-red-100 text-red-700 text-xs font-semibold rounded-lg transition-colors flex items-center shadow-2xs disabled:opacity-50 cursor-pointer"
                >
                  {isCancellingScan ? (
                    <Loader2 size={14} className="animate-spin mr-1.5" />
                  ) : (
                    <XCircle size={14} className="mr-1.5" />
                  )}
                  {isCancellingScan ? 'Membatalkan...' : 'Batalkan Pemindaian'}
                </button>
              )}

              {(isScanCancelled || isScanFailed) && (
                <button
                  type="button"
                  disabled={isRetryingScan || isScanInitiating}
                  onClick={handleRetryScan}
                  className="px-3.5 py-1.5 bg-red-700 hover:bg-red-800 text-white text-xs font-semibold rounded-lg transition-colors flex items-center shadow-2xs disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                >
                  {isRetryingScan ? (
                    <Loader2 size={14} className="animate-spin mr-1.5" />
                  ) : (
                    <RotateCcw size={14} className="mr-1.5" />
                  )}
                  {isRetryingScan ? 'Memulai Ulang...' : 'Pindai Ulang'}
                </button>
              )}

              {isScanReady && (
                <button
                  type="button"
                  disabled={Boolean(
                    isUpdatingSelection ||
                      !scanSession?.candidates_summary ||
                      scanSession.candidates_summary.terpilih === 0
                  )}
                  onClick={handleProceedToPull}
                  className="px-5 py-2 bg-red-700 hover:bg-red-800 text-white font-semibold text-xs rounded-lg shadow-sm transition-all flex items-center disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                >
                  Lanjut ke Penarikan ({scanSession?.candidates_summary?.terpilih ?? 0})
                  <ArrowRight size={14} className="ml-1.5" />
                </button>
              )}
            </div>
          </div>

          {/* Error dari aksi sesi (misal gagal batalkan) */}
          {scanActionError && (
            <div
              role="alert"
              className="my-4 p-3 bg-red-50 border border-red-200 rounded-xl flex items-start justify-between gap-2 text-xs text-red-700"
            >
              <div className="flex items-start gap-2">
                <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
                <span>{scanActionError}</span>
              </div>
              <button
                type="button"
                onClick={() => setScanActionError(null)}
                aria-label="Tutup pesan galat sesi"
                className="p-0.5 text-red-500 hover:text-red-700 rounded cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {/* Jaringan / ErrorState dari Polling jika koneksi backend bermasalah */}
          {scanPolling.error && (
            <div className="my-4">
              <ErrorState
                title="Gagal Terhubung ke Peladen"
                message={formatIngestApiError(scanPolling.error, 'Koneksi ke peladen terputus saat memantau pemindaian.')}
                onRetry={scanPolling.retry}
              />
            </div>
          )}

          {/* Informasi Non-Fatal saat selesai dengan 0 kandidat (siap_dipilih) */}
          {isScanReady &&
            !isScanFailed &&
            !isScanCancelled &&
            (scanSession?.candidates_summary?.total ?? 0) === 0 &&
            scanSession?.error_message && (
              <div
                role="status"
                className="my-4 p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-start text-xs text-amber-900"
              >
                <AlertTriangle size={16} className="text-amber-600 mr-2 shrink-0 mt-0.5" />
                <span>{scanSession.error_message}</span>
              </div>
            )}

          {/* Error Message dari Backend saat status gagal atau pembatalan bermasalah */}
          {(isScanFailed ||
            (!isScanReady && Boolean(scanSession?.error_message))) && (
            <div
              role="alert"
              className="my-4 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start text-xs text-red-700"
            >
              <AlertCircle size={16} className="text-red-600 mr-2 shrink-0 mt-0.5" />
              <span>
                {scanSession?.error_message ||
                  'Pemindaian sumber gagal diproses oleh peladen. Periksa alamat URL sumber atau coba pindai ulang.'}
              </span>
            </div>
          )}

          {/* Animasi Saat Masih Memindai */}
          {isScanningActive && (
            <div className="py-12 text-center space-y-4">
              <div className="relative w-16 h-16 mx-auto">
                <Loader2 size={64} className="animate-spin text-red-600" />
                <div className="absolute inset-0 flex items-center justify-center font-bold text-xs text-gray-700">
                  {scanSession?.pages_visited ?? 0}
                </div>
              </div>
              <div>
                <h4 className="text-base font-bold text-gray-900">
                  {scanSession?.status === 'antrian'
                    ? 'Menunggu antrean pemindaian...'
                    : 'Sedang merambati halaman situs...'}
                </h4>
                <p className="text-xs text-gray-500 mt-1">
                  Halaman dikunjungi: <strong>{scanSession?.pages_visited ?? 0}</strong> • Dokumen
                  PDF terdeteksi: <strong>{scanSession?.candidates_summary?.total ?? 0}</strong>
                </p>
              </div>
            </div>
          )}

          {/* Tampilan Selesai & Dibatalkan */}
          {isScanCancelled && (
            <div className="py-8 text-center space-y-2 bg-gray-50 rounded-xl my-4 border border-dashed border-gray-200">
              <XCircle size={32} className="text-gray-400 mx-auto" />
              <h4 className="text-sm font-bold text-gray-800">Sesi Pemindaian Dibatalkan</h4>
              <p className="text-xs text-gray-500">
                Pemindaian dihentikan oleh pengguna. Anda dapat memilih dokumen yang sempat ditemukan
                atau memulai pemindaian baru.
              </p>
            </div>
          )}

          {/* Tabel Kandidat (Langkah 2b) */}
          {(isScanReady || (isScanCancelled && (scanSession?.candidates_summary?.total ?? 0) > 0)) && (
            <div className="pt-4">
              <CandidateTable
                scanId={activeScanId}
                candidates={candidates}
                summary={scanSession?.candidates_summary}
                total={candidateTotal}
                skip={candidateSkip}
                limit={candidateLimit}
                onPageChange={(newSkip) => setCandidateSkip(newSkip)}
                activeMatchTab={matchTab}
                onMatchTabChange={(t) => {
                  setMatchTab(t);
                  setCandidateSkip(0);
                }}
                docKindFilter={docKindFilter}
                onDocKindFilterChange={(k) => {
                  setDocKindFilter(k);
                  setCandidateSkip(0);
                }}
                searchQuery={searchQuery}
                onSearchChange={setSearchQuery}
                onToggleCandidate={handleToggleCandidate}
                onSelectAllNew={handleSelectAllNew}
                onSelectNone={handleSelectNone}
                isLoading={isLoadingCandidates}
                isUpdatingSelection={isUpdatingSelection}
                rejectedSelections={rejectedSelections}
                selectionError={selectionError}
                onDismissSelectionError={() => setSelectionError(null)}
                candidateError={candidateError}
                onRetryCandidates={loadCandidates}
              />
            </div>
          )}

          {/* Footer Back Button */}
          <div className="flex justify-between items-center pt-4 border-t border-gray-100">
            <button
              type="button"
              onClick={handleResetFlow}
              className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors"
            >
              Kembali ke Konfigurasi
            </button>

            {isScanReady && (
              <button
                type="button"
                disabled={Boolean(
                  isUpdatingSelection ||
                    !scanSession?.candidates_summary ||
                    scanSession.candidates_summary.terpilih === 0
                )}
                onClick={handleProceedToPull}
                className="px-5 py-2 bg-red-700 hover:bg-red-800 text-white font-semibold text-xs rounded-lg shadow-sm transition-all flex items-center disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                Lanjut ke Penarikan ({scanSession?.candidates_summary?.terpilih ?? 0})
                <ArrowRight size={14} className="ml-1.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  // --------------------------------------------------------------------------
  // RENDER STEP 3: Konfigurasi & Progres Penarikan
  // --------------------------------------------------------------------------
  if (step === 3) {
    const selectedCount = isApiConfigured
      ? scanSession?.candidates_summary?.terpilih ?? candidates.filter((c) => c.selected).length
      : mockSelectedNums.length;

    const pullProcessed = isApiConfigured
      ? scanSession?.pull_progress?.processed_count ?? 0
      : Math.floor((mockPullProgress / 100) * selectedCount);

    const pullTotal = isApiConfigured
      ? scanSession?.pull_progress?.total_found ?? selectedCount
      : selectedCount;

    const percent =
      pullTotal > 0 ? Math.min(100, Math.round((pullProcessed / pullTotal) * 100)) : 0;

    return (
      <div className="space-y-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in duration-300">
          <div className="flex justify-between items-center mb-2">
            <h3 className="text-lg font-bold text-gray-900">
              {isPullRunning ? 'Menarik Berkas Terpilih...' : 'Konfigurasi Penarikan Berkas'}
            </h3>
            <span className="inline-flex items-center bg-gray-100 text-gray-700 text-xs font-semibold px-2.5 py-1 rounded-full">
              Tahap 3: Penarikan Berkas
            </span>
          </div>
          <p className="text-gray-600 text-sm mb-6">
            Pilih tujuan penyimpanan dan konfirmasi format penamaan standar sebelum berkas diunduh.
          </p>

          {pullError && (
            <div className="mb-5 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start text-xs text-red-700">
              <AlertCircle size={16} className="text-red-600 mr-2 shrink-0 mt-0.5" />
              <span>{pullError}</span>
            </div>
          )}

          {/* Polling ErrorState */}
          {pullPolling.error && (
            <div className="my-4">
              <ErrorState
                title="Gagal Terhubung ke Peladen saat Penarikan"
                message={formatIngestApiError(pullPolling.error, 'Koneksi ke peladen terputus saat menarik dokumen.')}
                onRetry={pullPolling.retry}
              />
            </div>
          )}

          {!isPullRunning ? (
            <div className="space-y-6">
              {/* Pilihan Tujuan Penarikan */}
              <div>
                <label className="block text-sm font-semibold text-gray-900 mb-2">
                  Tujuan Penarikan Berkas <span className="text-red-600">*</span>
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div
                    onClick={() => setPullDestination('knowledge_base')}
                    className={`p-4 rounded-xl border cursor-pointer transition-all ${
                      pullDestination === 'knowledge_base'
                        ? 'border-red-600 bg-red-50/30 ring-1 ring-red-600'
                        : 'border-gray-200 hover:border-gray-300 bg-white'
                    }`}
                  >
                    <div className="flex items-start space-x-3">
                      <div
                        className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${
                          pullDestination === 'knowledge_base'
                            ? 'bg-red-100 text-red-700'
                            : 'bg-gray-100 text-gray-600'
                        }`}
                      >
                        <Database size={18} />
                      </div>
                      <div>
                        <span className="text-sm font-bold text-gray-900 block">
                          Masukkan ke Knowledge Base
                        </span>
                        <p className="text-xs text-gray-500 mt-0.5">
                          Dokumen akan diindeks, diekstrak pasalnya, dan dapat dicari di menu
                          Knowledge Base.
                        </p>
                      </div>
                    </div>
                  </div>

                  <div
                    onClick={() => setPullDestination('unduh_folder')}
                    className={`p-4 rounded-xl border cursor-pointer transition-all ${
                      pullDestination === 'unduh_folder'
                        ? 'border-red-600 bg-red-50/30 ring-1 ring-red-600'
                        : 'border-gray-200 hover:border-gray-300 bg-white'
                    }`}
                  >
                    <div className="flex items-start space-x-3">
                      <div
                        className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${
                          pullDestination === 'unduh_folder'
                            ? 'bg-red-100 text-red-700'
                            : 'bg-gray-100 text-gray-600'
                        }`}
                      >
                        <Archive size={18} />
                      </div>
                      <div>
                        <span className="text-sm font-bold text-gray-900 block">
                          Unduh Folder (Arsip ZIP)
                        </span>
                        <p className="text-xs text-gray-500 mt-0.5">
                          Hanya unduh berkas PDF terkompresi ZIP tanpa memproses ekstraksi teks ke
                          basis data.
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Ringkasan Konfigurasi */}
              <div className="p-4 bg-gray-50 rounded-xl border border-gray-200 space-y-2 text-xs">
                <div className="flex justify-between py-1 border-b border-gray-200">
                  <span className="text-gray-500">Jumlah Berkas Terpilih:</span>
                  <span className="font-bold text-gray-900">{selectedCount} dokumen</span>
                </div>
                <div className="flex justify-between py-1 border-b border-gray-200">
                  <span className="text-gray-500">Format Nama Berkas:</span>
                  <span className="font-mono text-gray-800">
                    {namingFormat.length > 0
                      ? namingFormat.join(namingSeparator || ' ')
                      : 'Default Backend'}
                  </span>
                </div>
                {pullDestination === 'knowledge_base' && (
                  <div className="flex justify-between py-1">
                    <span className="text-gray-500">Kategori Target:</span>
                    <span className="font-semibold text-gray-900">
                      {categories.find((c) => c.id === selectedCategoryId)?.name ||
                        'Otomatis / Root'}
                    </span>
                  </div>
                )}
              </div>

              {/* Actions */}
              <div className="flex justify-between items-center pt-3 border-t border-gray-100">
                <button
                  type="button"
                  onClick={() => {
                    setPullError(null);
                    setPullStatusMessage(null);
                    setStep(2);
                  }}
                  className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 hover:bg-gray-50 cursor-pointer"
                >
                  Kembali ke Seleksi
                </button>

                <button
                  type="button"
                  disabled={isPullInitiating || isPullRunning || selectedCount === 0}
                  onClick={handleExecutePull}
                  className="px-6 py-2.5 bg-red-700 hover:bg-red-800 text-white font-semibold text-xs rounded-lg shadow-sm transition-all flex items-center disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                >
                  {isPullInitiating ? (
                    <>
                      <Loader2 size={16} className="animate-spin mr-2" />
                      Memulai Penarikan...
                    </>
                  ) : (
                    <>
                      Eksekusi Penarikan Berkas
                      <ArrowRight size={14} className="ml-1.5" />
                    </>
                  )}
                </button>
              </div>
            </div>
          ) : (
            /* Tampilan Progres Penarikan Berkas Nyata */
            <div className="py-12 text-center space-y-5 max-w-md mx-auto">
              <Loader2 size={40} className="animate-spin text-red-600 mx-auto" />
              <div>
                <h4 className="text-base font-bold text-gray-900">Mengunduh &amp; Menyimpan Berkas...</h4>
                <p className="text-xs text-gray-500 mt-1">
                  Memproses {pullProcessed} dari {pullTotal} dokumen ({percent}%)
                </p>
                {pullStatusMessage && (
                  <p className="text-[11px] text-gray-500 mt-1">{pullStatusMessage}</p>
                )}
              </div>

              <div className="bg-gray-200 rounded-full h-2.5 overflow-hidden w-full">
                <div
                  className="bg-red-700 h-2.5 transition-all duration-300 rounded-full"
                  style={{ width: `${percent}%` }}
                ></div>
              </div>

              <p className="text-[11px] text-gray-400">
                {pullDestination === 'knowledge_base'
                  ? 'Menyimpan berkas PDF dan mendaftarkan metadata ke database HERO.'
                  : 'Mengompresi berkas PDF ke dalam paket ZIP...'}
              </p>
            </div>
          )}
        </div>
      </div>
    );
  }

  // --------------------------------------------------------------------------
  // RENDER STEP 4: Ringkasan Hasil Penarikan
  // --------------------------------------------------------------------------
  if (step === 4) {
    return (
      <PullResultSummary
        scanId={activeScanId || 1}
        destination={pullDestination}
        candidates={candidates}
        onReset={handleResetFlow}
      />
    );
  }

  return null;
}
