import { useState, useEffect, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import { 
  FolderOpen, 
  Cloud, 
  Database, 
  ArrowRight, 
  Loader2, 
  AlertCircle, 
  AlertTriangle,
  RefreshCw, 
  RotateCcw,
  Info, 
  X,
  XCircle,
  FolderCheck
} from 'lucide-react';
import { 
  getFolderOptions,
  getScrapingSources,
  getScrapingSource,
  createScrapingSource,
  updateScrapingSource,
  createScan,
  type ScanCreate,
  getScan,
  cancelScan,
  getScanCandidates,
  updateScanSelection,
  startScanPull,
  getCategories,
  type FolderOptionItem,
  type ScrapingSourceResponse,
  type CategoryDetailResponse,
  type ScanSessionResponse,
  type CandidateResponse,
  type RejectedSelection,
  type KlasifikasiAkses
} from '../../lib/ingestApi';
import { ApiError } from '../../lib/api';
import { usePolling } from '../../lib/usePolling';
import { ErrorState } from '../../components/ErrorState';
import CandidateTable from './components/CandidateTable';
import NamingFormatPicker from './components/NamingFormatPicker';
import PullResultSummary from './components/PullResultSummary';
import JobHistory from './components/JobHistory';
import { getStatusPindaiLabel, formatIngestApiError, KLASIFIKASI_AKSES_LABELS } from './labels';
import { alamatSumberTampil } from '../../lib/urlSumber';

const MIN_ONEDRIVE_CRAWL_DEPTH = 1;
const MAX_ONEDRIVE_CRAWL_DEPTH = 5;
const DEFAULT_ONEDRIVE_CRAWL_DEPTH = 3;

function clampCrawlDepth(depth: number): number {
  if (!Number.isFinite(depth)) return DEFAULT_ONEDRIVE_CRAWL_DEPTH;
  return Math.min(MAX_ONEDRIVE_CRAWL_DEPTH, Math.max(MIN_ONEDRIVE_CRAWL_DEPTH, Math.trunc(depth)));
}

function normalizeOneDriveUrlForMatch(rawUrl: string): string {
  const trimmed = rawUrl.trim();
  try {
    const parsed = new URL(trimmed);
    const normOrigin = `${parsed.protocol.toLowerCase()}//${parsed.host.toLowerCase()}`;
    const normPath = parsed.pathname.replace(/\/+$/, '') || '/';
    return `${normOrigin}${normPath}${parsed.search}${parsed.hash}`;
  } catch {
    return trimmed.replace(/\/+$/, '');
  }
}

function parseExistingSourceIdFromError(message: string): number | null {
  const match = message.match(/\bID\s+(\d+)\b/i);
  if (!match || !match[1]) return null;
  const parsed = Number(match[1]);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function isAlreadyRegisteredUrlError(err: unknown, formattedMessage: string): boolean {
  if (!(err instanceof ApiError) || err.status !== 400) return false;
  return /sudah terdaftar|already registered|sudah digunakan/i.test(formattedMessage);
}

function matchExistingOneDriveSource(
  sources: ScrapingSourceResponse[],
  targetUrl: string,
  hintedId: number | null
): ScrapingSourceResponse | null {
  const oneDriveSources = sources.filter((s) => s.source_type === 'onedrive_public');
  if (hintedId !== null) {
    const byId = oneDriveSources.find((s) => s.id === hintedId);
    if (byId) return byId;
  }

  const trimmedTarget = targetUrl.trim();
  const byExactUrl = oneDriveSources.find(
    (s) => s.url.trim() === trimmedTarget || (s.address || '').trim() === trimmedTarget
  );
  if (byExactUrl) return byExactUrl;

  const normalizedTarget = normalizeOneDriveUrlForMatch(trimmedTarget);
  return (
    oneDriveSources.find(
      (s) =>
        normalizeOneDriveUrlForMatch(s.url) === normalizedTarget ||
        (s.address ? normalizeOneDriveUrlForMatch(s.address) === normalizedTarget : false)
    ) || null
  );
}

export default function RealSyncTab() {
  // Steps: 1 (Config) -> 2 (Scanning & Candidate Selection) -> 3 (Pulling) -> 4 (Result)
  const [step, setStep] = useState<1 | 2 | 3 | 4>(1);
  const [sourceType, setSourceType] = useState<'folder' | 'onedrive'>('folder');

  // Folder options state
  const [folderOptions, setFolderOptions] = useState<FolderOptionItem[]>([]);
  const [selectedFolder, setSelectedFolder] = useState<FolderOptionItem | null>(null);
  const [isLoadingFolders, setIsLoadingFolders] = useState<boolean>(true);
  const [foldersError, setFoldersError] = useState<string | null>(null);

  // OneDrive inline form state (default crawl_depth=3, default classification='non_publik')
  const [oneDriveName, setOneDriveName] = useState<string>('');
  const [oneDriveUrl, setOneDriveUrl] = useState<string>('');
  const [oneDriveCrawlDepth, setOneDriveCrawlDepth] = useState<number>(DEFAULT_ONEDRIVE_CRAWL_DEPTH);
  const [oneDriveAccessClassification, setOneDriveAccessClassification] =
    useState<KlasifikasiAkses>('non_publik');
  const [activeOneDriveSource, setActiveOneDriveSource] = useState<ScrapingSourceResponse | null>(null);
  const [oneDriveDuplicateNotice, setOneDriveDuplicateNotice] = useState<string | null>(null);

  // Configuration state (default Folder Lokal = non_publik, sama dengan backend & form OneDrive)
  const [accessClassification, setAccessClassification] = useState<KlasifikasiAkses>('non_publik');
  // Sumber folder_lokal yang sudah terdaftar untuk folder terpilih (untuk membandingkan klasifikasi)
  const [registeredFolderSource, setRegisteredFolderSource] = useState<ScrapingSourceResponse | null>(null);
  const [categories, setCategories] = useState<CategoryDetailResponse[]>([]);
  const [selectedCategoryId, setSelectedCategoryId] = useState<number | null>(null);
  const [namingFormat, setNamingFormat] = useState<string[]>(['nomor', 'nama', 'tahun']);
  const [namingSeparator, setNamingSeparator] = useState<string>(' ');

  // Scan Session state
  const [activeScanId, setActiveScanId] = useState<number | null>(null);
  const [activeScanSourceType, setActiveScanSourceType] = useState<'folder' | 'onedrive'>('folder');
  const [manualScanSession, setManualScanSession] = useState<ScanSessionResponse | null>(null);
  const [lastScanParams, setLastScanParams] = useState<ScanCreate | null>(null);
  const [isScanInitiating, setIsScanInitiating] = useState<boolean>(false);
  const [isRetryingScan, setIsRetryingScan] = useState<boolean>(false);
  const [isCancellingScan, setIsCancellingScan] = useState<boolean>(false);
  const [scanInitError, setScanInitError] = useState<string | null>(null);
  const [scanActionError, setScanActionError] = useState<string | null>(null);
  const isScanSubmittingRef = useRef<boolean>(false);
  const isSelectionSubmittingRef = useRef<boolean>(false);
  // Pemindaian yang dimulai di sesi ini: centang awal dari backend (semua "baru", termasuk
  // abstrak/FAQ/lampiran) diselaraskan sekali dengan aturan "Pilih Semua Baru" (temuan UAT #17).
  const scanPerluSelarasRef = useRef<Set<number>>(new Set());
  const isPullSubmittingRef = useRef<boolean>(false);

  // Candidate Table state (Step 2)
  const [candidates, setCandidates] = useState<CandidateResponse[]>([]);
  const [candidateTotal, setCandidateTotal] = useState<number>(0);
  const [candidateSkip, setCandidateSkip] = useState<number>(0);
  const candidateLimit = 20;
  const [matchTab, setMatchTab] = useState<string>('all');
  const [docKindFilter, setDocKindFilter] = useState<string>('utama');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [debouncedSearch, setDebouncedSearch] = useState<string>('');
  const [isLoadingCandidates, setIsLoadingCandidates] = useState<boolean>(false);
  const [candidateError, setCandidateError] = useState<string | null>(null);
  const [selectionError, setSelectionError] = useState<string | null>(null);
  const [isUpdatingSelection, setIsUpdatingSelection] = useState<boolean>(false);
  const [rejectedSelections, setRejectedSelections] = useState<RejectedSelection[]>([]);

  // Pulling execution state (Step 3)
  const [isPullInitiating, setIsPullInitiating] = useState<boolean>(false);
  const [isPullRunning, setIsPullRunning] = useState<boolean>(false);
  const [pullStatusMessage, setPullStatusMessage] = useState<string | null>(null);
  const [pullError, setPullError] = useState<string | null>(null);

  // --------------------------------------------------------------------------
  // 1. Load Initial Folder Options & Categories
  // --------------------------------------------------------------------------
  const refetchFolderOptions = useCallback(() => {
    setIsLoadingFolders(true);
    setFoldersError(null);
    getFolderOptions()
      .then((res) => {
        setFolderOptions(res.items);
        if (res.items.length > 0) {
          setSelectedFolder((prev) => {
            if (!prev) return res.items[0];
            const exists = res.items.find((item) => item.path === prev.path);
            return exists || res.items[0];
          });
        }
      })
      .catch((err: unknown) => {
        const msg = err instanceof Error ? err.message : String(err);
        setFoldersError(msg || 'Gagal memuat opsi folder lokal dari server.');
      })
      .finally(() => {
        setIsLoadingFolders(false);
      });
  }, []);

  // Ambil klasifikasi sumber terdaftar untuk folder terpilih agar perbedaan dengan pilihan form terlihat
  const registeredFolderSourceId =
    sourceType === 'folder' ? selectedFolder?.already_registered_source_id ?? null : null;

  useEffect(() => {
    if (!registeredFolderSourceId) return;
    const controller = new AbortController();
    getScrapingSource(registeredFolderSourceId, controller.signal)
      .then((src) => {
        if (!controller.signal.aborted) setRegisteredFolderSource(src);
      })
      .catch(() => {
        // Hanya untuk petunjuk di form; klasifikasi tetap diperiksa ulang saat pemindaian dimulai
      });
    return () => controller.abort();
  }, [registeredFolderSourceId]);

  const currentRegisteredFolderSource =
    registeredFolderSource && registeredFolderSource.id === registeredFolderSourceId
      ? registeredFolderSource
      : null;

  useEffect(() => {
    let mounted = true;
    getFolderOptions()
      .then((res) => {
        if (!mounted) return;
        setFolderOptions(res.items);
        if (res.items.length > 0) {
          setSelectedFolder(res.items[0]);
        }
      })
      .catch((err: unknown) => {
        if (!mounted) return;
        const msg = err instanceof Error ? err.message : String(err);
        setFoldersError(msg || 'Gagal memuat opsi folder lokal dari server.');
      })
      .finally(() => {
        if (mounted) setIsLoadingFolders(false);
      });

    getCategories()
      .then((cats) => {
        if (!mounted) return;
        setCategories(cats);
      })
      .catch((err) => console.warn('Gagal memuat kategori:', err));

    return () => {
      mounted = false;
    };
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
    enabled: Boolean(activeScanId && step === 2),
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
    enabled: Boolean(activeScanId && step === 3 && isPullRunning),
    resetKey: activeScanId,
    onSuccess: (data) => {
      setManualScanSession(data);
      if (data.status === 'selesai') {
        setIsPullRunning(false);
        // Load all final candidates with pull outcome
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
            (data.status === 'dibatalkan'
              ? 'Penarikan dokumen dibatalkan sebelum selesai.'
              : 'Penarikan dokumen gagal atau dibatalkan sebelum selesai.')
        );
      }
    },
    onError: (err) => {
      console.error('Pull polling error:', err);
    },
    maxConsecutiveErrors: 3,
  });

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
  const resetScanSessionState = useCallback(() => {
    setManualScanSession(null);
    setCandidates([]);
    setCandidateTotal(0);
    setCandidateSkip(0);
    setCandidateError(null);
    setSelectionError(null);
    setRejectedSelections([]);
    setPullError(null);
    setPullStatusMessage(null);
    setIsPullRunning(false);
  }, []);

  const loadCandidates = useCallback(async () => {
    if (!activeScanId) return;
    setIsLoadingCandidates(true);
    setCandidateError(null);
    try {
      const res = await getScanCandidates(activeScanId, {
        skip: candidateSkip,
        limit: candidateLimit,
        match_status: matchTab === 'all' ? undefined : matchTab,
        doc_kind: docKindFilter === 'all' ? undefined : docKindFilter,
        q: debouncedSearch.trim() || undefined,
      });
      setCandidates(res.items || []);
      setCandidateTotal(res.total || 0);
    } catch (err: unknown) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (err instanceof Error && err.name === 'AbortError') return;
      console.warn('Gagal memuat kandidat:', err);
      setCandidateError(
        formatIngestApiError(err, 'Gagal memuat daftar kandidat dari peladen.')
      );
    } finally {
      setIsLoadingCandidates(false);
    }
  }, [activeScanId, candidateSkip, candidateLimit, matchTab, docKindFilter, debouncedSearch]);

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

    getScanCandidates(
      activeScanId,
      {
        skip: candidateSkip,
        limit: candidateLimit,
        match_status: matchTab === 'all' ? undefined : matchTab,
        doc_kind: docKindFilter === 'all' ? undefined : docKindFilter,
        q: debouncedSearch.trim() || undefined,
      },
      controller.signal
    )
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
        console.warn('Gagal memuat kandidat:', err);
        setCandidateError(
          formatIngestApiError(err, 'Gagal memuat daftar kandidat dari peladen.')
        );
        setIsLoadingCandidates(false);
      });

    return () => {
      mounted = false;
      controller.abort();
    };
  }, [activeScanId, step, scanSession?.status, candidateSkip, candidateLimit, matchTab, docKindFilter, debouncedSearch]);

  // --------------------------------------------------------------------------
  // Start Scan Flow (Step 1 -> 2)
  // --------------------------------------------------------------------------
  const resolveOneDriveSource = async (
    name: string,
    url: string,
    depth: number
  ): Promise<ScrapingSourceResponse | null> => {
    const normalizedInput = normalizeOneDriveUrlForMatch(url);

    // Jika URL sama dengan sumber OneDrive yang baru dicocokkan sebelumnya, segarkan dari backend
    if (
      activeOneDriveSource &&
      normalizeOneDriveUrlForMatch(activeOneDriveSource.url) === normalizedInput
    ) {
      const oneDriveList = await getScrapingSources({ source_type: 'onedrive_public' });
      const refreshed = matchExistingOneDriveSource(
        oneDriveList,
        url,
        activeOneDriveSource.id
      );
      if (refreshed) {
        setActiveOneDriveSource(refreshed);
        if (!refreshed.is_active) {
          setScanInitError(
            `Sumber OneDrive terdaftar "${refreshed.name}" (ID #${refreshed.id}) sedang berstatus nonaktif. Aktifkan sumber tersebut terlebih dahulu di tab Scraping URL sebelum memindai.`
          );
          return null;
        }
        return refreshed;
      }
    }

    try {
      const created = await createScrapingSource({
        name,
        url,
        source_type: 'onedrive_public',
        crawl_depth: depth,
        recursive: true,
        default_access_classification: oneDriveAccessClassification,
        default_document_role: 'corpus_eksisting',
        default_naming_format: namingFormat.length > 0 ? namingFormat : undefined,
        default_naming_separator: namingSeparator || ' ',
        is_active: true,
      });
      setActiveOneDriveSource(created);
      return created;
    } catch (err: unknown) {
      const backendMsg = formatIngestApiError(
        err,
        'Gagal mendaftarkan sumber OneDrive.'
      );

      if (!isAlreadyRegisteredUrlError(err, backendMsg)) {
        setScanInitError(backendMsg);
        return null;
      }

      // HTTP 400 URL sudah terdaftar: ambil daftar sumber OneDrive dan cocokkan sumber yang tepat
      const existingSources = await getScrapingSources({ source_type: 'onedrive_public' });
      const hintedId = parseExistingSourceIdFromError(backendMsg);
      const matched = matchExistingOneDriveSource(existingSources, url, hintedId);

      if (!matched) {
        setScanInitError(
          `${backendMsg} Sumber OneDrive Publik yang cocok tidak ditemukan di daftar sumber terdaftar.`
        );
        return null;
      }

      setActiveOneDriveSource(matched);
      setOneDriveDuplicateNotice(
        `URL ini sudah terdaftar pada sumber "${matched.name}" (ID #${matched.id}). Sistem menggunakan sumber yang sudah tersedia tanpa membuat duplikasi.`
      );

      if (!matched.is_active) {
        setScanInitError(
          `Sumber OneDrive terdaftar "${matched.name}" (ID #${matched.id}) sedang berstatus nonaktif sehingga tidak dapat dipindai. Aktifkan sumber tersebut terlebih dahulu di tab Scraping URL.`
        );
        return null;
      }

      return matched;
    }
  };

  const handleStartScan = async () => {
    if (isScanSubmittingRef.current || isScanInitiating || isRetryingScan) return;

    setScanInitError(null);
    setScanActionError(null);
    setOneDriveDuplicateNotice(null);

    if (sourceType === 'folder') {
      if (!selectedFolder) {
        setScanInitError('Pilih salah satu folder lokal terlebih dahulu.');
        return;
      }

      isScanSubmittingRef.current = true;
      setIsScanInitiating(true);
      setRejectedSelections([]);

      try {
        let sourceId = selectedFolder.already_registered_source_id;

        // US-16 / TC-05: Bila folder belum terdaftar, buat sumber scraping bertipe folder_lokal
        if (!sourceId) {
          const newSource = await createScrapingSource({
            name: selectedFolder.name,
            url: selectedFolder.path,
            source_type: 'folder_lokal',
            default_access_classification: accessClassification,
            default_document_role: 'corpus_eksisting',
            recursive: true,
            is_active: true,
            default_naming_format: namingFormat.length > 0 ? namingFormat : undefined,
            default_naming_separator: namingSeparator || ' ',
          });
          sourceId = newSource.id;
          setRegisteredFolderSource(newSource);
          setSelectedFolder({
            ...selectedFolder,
            already_registered_source_id: sourceId,
          });
        } else {
          // Folder sudah terdaftar: penarikan memakai default_access_classification milik sumber,
          // jadi samakan dulu dengan pilihan di form sebelum memindai (masukan QA uji_dpea).
          const currentSource = await getScrapingSource(sourceId);
          if (currentSource.default_access_classification !== accessClassification) {
            try {
              const updated = await updateScrapingSource(sourceId, {
                default_access_classification: accessClassification,
              });
              setRegisteredFolderSource(updated);
            } catch (patchErr: unknown) {
              setScanInitError(
                `${formatIngestApiError(
                  patchErr,
                  'Gagal memperbarui klasifikasi sumber folder terdaftar.'
                )} Pemindaian dibatalkan agar dokumen tidak ditarik dengan klasifikasi lama.`
              );
              return;
            }
          } else {
            setRegisteredFolderSource(currentSource);
          }
        }

        const scanPayload: ScanCreate = {
          source_id: sourceId,
        };
        const res = await createScan(scanPayload);

        setActiveScanSourceType('folder');
        setDocKindFilter('utama');
        setLastScanParams(scanPayload);
        resetScanSessionState();
        scanPerluSelarasRef.current.add(res.scan_id);
        setActiveScanId(res.scan_id);
        setStep(2);
      } catch (err: unknown) {
        setScanInitError(
          formatIngestApiError(err, 'Gagal memulai pemindaian folder lokal.')
        );
      } finally {
        isScanSubmittingRef.current = false;
        setIsScanInitiating(false);
      }
      return;
    }

    // OneDrive Public Flow
    const trimmedName = oneDriveName.trim();
    const trimmedUrl = oneDriveUrl.trim();
    if (!trimmedName) {
      setScanInitError('Nama sumber OneDrive wajib diisi.');
      return;
    }
    if (!trimmedUrl) {
      setScanInitError('URL OneDrive wajib diisi.');
      return;
    }

    const validDepth = clampCrawlDepth(oneDriveCrawlDepth);
    if (validDepth !== oneDriveCrawlDepth) {
      setOneDriveCrawlDepth(validDepth);
    }

    isScanSubmittingRef.current = true;
    setIsScanInitiating(true);
    setRejectedSelections([]);

    try {
      const targetSource = await resolveOneDriveSource(trimmedName, trimmedUrl, validDepth);
      if (!targetSource) {
        return;
      }

      const scanPayload: ScanCreate = {
        source_id: targetSource.id,
        crawl_depth: validDepth,
      };
      const res = await createScan(scanPayload);

      setActiveScanSourceType('onedrive');
      setDocKindFilter('all');
      setLastScanParams(scanPayload);
      resetScanSessionState();
      scanPerluSelarasRef.current.add(res.scan_id);
      setActiveScanId(res.scan_id);
      setStep(2);
    } catch (err: unknown) {
      setScanInitError(
        formatIngestApiError(err, 'Gagal memulai pemindaian sumber OneDrive.')
      );
    } finally {
      isScanSubmittingRef.current = false;
      setIsScanInitiating(false);
    }
  };

  // Retry Failed/Cancelled/Zero-Candidate Scan using same source & parameters
  const handleRetryScan = async () => {
    if (isScanSubmittingRef.current || isRetryingScan || isScanInitiating) return;

    const recoveredSourceId =
      scanSession?.source_id ??
      lastScanParams?.source_id ??
      (activeScanSourceType === 'onedrive'
        ? activeOneDriveSource?.id
        : selectedFolder?.already_registered_source_id) ??
      null;

    if (!recoveredSourceId) {
      setScanActionError(
        'Informasi sumber sebelumnya tidak tersedia. Silakan kembali ke konfigurasi untuk memilih sumber.'
      );
      return;
    }

    const isOneDriveSession =
      activeScanSourceType === 'onedrive' ||
      typeof lastScanParams?.crawl_depth === 'number' ||
      (activeOneDriveSource !== null && activeOneDriveSource.id === recoveredSourceId);

    const adapter =
      scanSession?.crawler_adapter ?? lastScanParams?.crawler_adapter ?? undefined;

    let retryPayload: ScanCreate;
    if (isOneDriveSession) {
      const rawDepth =
        scanSession?.crawl_depth ?? lastScanParams?.crawl_depth ?? oneDriveCrawlDepth;
      retryPayload = {
        source_id: recoveredSourceId,
        crawl_depth: clampCrawlDepth(rawDepth),
        ...(adapter ? { crawler_adapter: adapter } : {}),
      };
    } else {
      retryPayload = {
        source_id: recoveredSourceId,
        ...(adapter ? { crawler_adapter: adapter } : {}),
      };
    }

    isScanSubmittingRef.current = true;
    setIsRetryingScan(true);
    setScanActionError(null);

    try {
      const res = await createScan(retryPayload);

      setLastScanParams(retryPayload);
      resetScanSessionState();
      scanPerluSelarasRef.current.add(res.scan_id);
      setActiveScanId(res.scan_id);
      setStep(2);
    } catch (err: unknown) {
      setScanActionError(
        formatIngestApiError(
          err,
          isOneDriveSession
            ? 'Gagal memindai ulang sumber OneDrive. Silakan coba kembali atau kembali ke konfigurasi.'
            : 'Gagal memindai ulang folder lokal. Silakan coba kembali atau kembali ke konfigurasi.'
        )
      );
    } finally {
      isScanSubmittingRef.current = false;
      setIsRetryingScan(false);
    }
  };

  const handleCancelScan = async () => {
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
  // Candidate Selection Handlers (Step 2)
  // --------------------------------------------------------------------------
  const applySelectionSummary = useCallback((summary: ScanSessionResponse['candidates_summary']) => {
    setManualScanSession((prev) => (prev ? { ...prev, candidates_summary: summary } : prev));
  }, []);

  const handleToggleCandidate = async (cand: CandidateResponse) => {
    if (!activeScanId || isSelectionSubmittingRef.current) return;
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
    if (!activeScanId || isSelectionSubmittingRef.current) return;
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
    if (!activeScanId || isSelectionSubmittingRef.current) return;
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
          destination: 'knowledge_base', // Sinkronisasi langsung masuk Knowledge Base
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
        formatIngestApiError(err, 'Gagal memulai penarikan dokumen ke Knowledge Base.')
      );
    } finally {
      isPullSubmittingRef.current = false;
      setIsPullInitiating(false);
    }
  };

  // Reset to Step 1
  const handleResetFlow = (overrideOneDriveDepth?: number) => {
    if (typeof overrideOneDriveDepth === 'number') {
      setSourceType('onedrive');
      setOneDriveCrawlDepth(clampCrawlDepth(overrideOneDriveDepth));
    }
    setStep(1);
    setActiveScanId(null);
    setLastScanParams(null);
    setIsRetryingScan(false);
    setIsCancellingScan(false);
    setScanInitError(null);
    setScanActionError(null);
    resetScanSessionState();
    isScanSubmittingRef.current = false;
    isSelectionSubmittingRef.current = false;
    isPullSubmittingRef.current = false;
    if (sourceType === 'folder' && typeof overrideOneDriveDepth !== 'number') {
      refetchFolderOptions();
    }
  };

  // --------------------------------------------------------------------------
  // RENDER STEP 1: Konfigurasi Parameter Sinkronisasi
  // --------------------------------------------------------------------------
  if (step === 1) {
    const activeClassificationValue =
      sourceType === 'onedrive' ? oneDriveAccessClassification : accessClassification;
    const isOneDriveFormReady =
      oneDriveName.trim().length > 0 && oneDriveUrl.trim().length > 0;
    const isStartDisabled =
      isScanInitiating ||
      isRetryingScan ||
      (sourceType === 'folder' ? !selectedFolder : !isOneDriveFormReady);

    return (
      <div className="space-y-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in slide-in-from-bottom-2 duration-300">
          <div className="mb-6">
            <h3 className="text-lg font-bold text-gray-900">
              {sourceType === 'onedrive'
                ? 'Parameter Sinkronisasi OneDrive Publik'
                : 'Parameter Sinkronisasi Folder Lokal'}
            </h3>
            <p className="text-gray-600 text-sm mt-1">
              {sourceType === 'onedrive'
                ? 'Daftarkan tautan berbagi folder publik OneDrive atau SharePoint untuk memindai dan menarik regulasi PDF.'
                : 'Pilih folder lokal yang terpasang di direktori server untuk memindai berkas regulasi PDF.'}
            </p>
          </div>

          {oneDriveDuplicateNotice && sourceType === 'onedrive' && (
            <div
              role="status"
              className="mb-5 p-3.5 bg-blue-50 border border-blue-200 rounded-xl flex items-start justify-between gap-2 text-xs text-blue-900"
            >
              <div className="flex items-start gap-2">
                <Info size={16} className="text-blue-600 shrink-0 mt-0.5" />
                <span>{oneDriveDuplicateNotice}</span>
              </div>
              <button
                type="button"
                onClick={() => setOneDriveDuplicateNotice(null)}
                aria-label="Tutup informasi sumber terdaftar"
                className="p-0.5 text-blue-600 hover:text-blue-800 rounded cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {scanInitError && (
            <div
              role="alert"
              className="mb-5 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start justify-between gap-2 text-xs text-red-700"
            >
              <div className="flex items-start gap-2">
                <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
                <div>
                  <span className="block">{scanInitError}</span>
                  {sourceType === 'onedrive' &&
                    activeOneDriveSource &&
                    !activeOneDriveSource.is_active && (
                      <Link
                        to="/ingest?tab=scraping"
                        className="inline-flex items-center mt-1.5 font-semibold text-red-800 underline hover:text-red-950"
                      >
                        Kelola Status Sumber di Tab Scraping URL
                        <ArrowRight size={12} className="ml-1" />
                      </Link>
                    )}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setScanInitError(null)}
                aria-label="Tutup pesan galat konfigurasi"
                className="p-0.5 text-red-500 hover:text-red-700 rounded cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
          )}

          <div className="space-y-6">
            {/* SUMBER DOKUMEN (Folder Lokal / OneDrive) */}
            <div>
              <label className="block text-xs font-bold text-gray-900 mb-3 uppercase tracking-wider">
                Sumber Dokumen <span className="text-red-600">*</span>
              </label>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {/* Card 1: Folder Lokal */}
                <button
                  type="button"
                  onClick={() => {
                    setSourceType('folder');
                    setScanInitError(null);
                  }}
                  className={`border-2 rounded-xl p-4 cursor-pointer flex items-start text-left transition-all ${
                    sourceType === 'folder'
                      ? 'bg-[#FDF2F2] border-[#B91C1C] shadow-sm'
                      : 'bg-white border-gray-200 hover:border-gray-300'
                  }`}
                >
                  <div className="mr-3.5 mt-0.5">
                    <div
                      className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                        sourceType === 'folder'
                          ? 'border-[#B91C1C] bg-[#B91C1C]'
                          : 'border-gray-300'
                      }`}
                    >
                      {sourceType === 'folder' && (
                        <div className="w-1.5 h-1.5 bg-white rounded-full"></div>
                      )}
                    </div>
                  </div>
                  <FolderOpen
                    size={24}
                    className={`mr-3 mt-0.5 shrink-0 ${
                      sourceType === 'folder' ? 'text-[#B91C1C]' : 'text-gray-500'
                    }`}
                  />
                  <div className="flex-1">
                    <div className="font-bold text-sm text-gray-900">Folder Lokal</div>
                    <div className="text-xs text-gray-500 mt-0.5">Penyimpanan Direktori Server</div>
                  </div>
                </button>

                {/* Card 2: OneDrive */}
                <button
                  type="button"
                  onClick={() => {
                    setSourceType('onedrive');
                    setScanInitError(null);
                  }}
                  className={`border-2 rounded-xl p-4 cursor-pointer flex items-start text-left transition-all ${
                    sourceType === 'onedrive'
                      ? 'bg-[#FDF2F2] border-[#B91C1C] shadow-sm'
                      : 'bg-white border-gray-200 hover:border-gray-300'
                  }`}
                >
                  <div className="mr-3.5 mt-0.5">
                    <div
                      className={`w-4 h-4 rounded-full border flex items-center justify-center ${
                        sourceType === 'onedrive'
                          ? 'border-[#B91C1C] bg-[#B91C1C]'
                          : 'border-gray-300'
                      }`}
                    >
                      {sourceType === 'onedrive' && (
                        <div className="w-1.5 h-1.5 bg-white rounded-full"></div>
                      )}
                    </div>
                  </div>
                  <Cloud
                    size={24}
                    className={`mr-3 mt-0.5 shrink-0 ${
                      sourceType === 'onedrive' ? 'text-[#B91C1C]' : 'text-gray-500'
                    }`}
                  />
                  <div className="flex-1">
                    <span className="font-bold text-sm text-gray-900">OneDrive</span>
                    <div className="text-xs text-gray-500 mt-0.5">
                      Tautan Berbagi Publik (OneDrive / SharePoint)
                    </div>
                  </div>
                </button>
              </div>
            </div>

            {/* BAGIAN KHUSUS FOLDER LOKAL (G01 / TC-05) */}
            {sourceType === 'folder' && (
              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <label className="block text-xs font-bold text-gray-900 uppercase tracking-wider">
                    Pilih Folder Lokal di Server <span className="text-red-600">*</span>
                  </label>
                  <button
                    type="button"
                    onClick={refetchFolderOptions}
                    disabled={isLoadingFolders}
                    className="text-xs font-semibold text-gray-600 hover:text-red-700 flex items-center gap-1 transition-colors cursor-pointer"
                  >
                    <RefreshCw size={13} className={isLoadingFolders ? 'animate-spin text-red-700' : ''} />
                    Segarkan
                  </button>
                </div>

                {isLoadingFolders ? (
                  <div className="p-8 border border-gray-200 rounded-xl bg-gray-50 flex flex-col items-center justify-center text-sm text-gray-500">
                    <Loader2 size={24} className="animate-spin text-red-700 mb-2" />
                    <span>Memuat daftar opsi folder lokal...</span>
                  </div>
                ) : foldersError ? (
                  <div className="p-4 bg-red-50 border border-red-200 rounded-xl text-xs text-red-700 flex items-start gap-2">
                    <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
                    <span>{foldersError}</span>
                  </div>
                ) : folderOptions.length === 0 ? (
                  <div className="p-6 border border-dashed border-gray-300 rounded-xl text-center text-sm text-gray-500">
                    Tidak ditemukan subfolder berisi PDF di direktori <code>sources/</code>.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                    {folderOptions.map((folder) => {
                      const isSelected = selectedFolder?.path === folder.path;
                      const isRegistered = Boolean(folder.already_registered_source_id);

                      return (
                        <div
                          key={folder.path}
                          onClick={() => setSelectedFolder(folder)}
                          className={`p-4 rounded-xl border-2 cursor-pointer transition-all flex flex-col justify-between ${
                            isSelected
                              ? 'bg-red-50/50 border-red-700 shadow-sm'
                              : 'bg-white border-gray-200 hover:border-gray-300 hover:bg-gray-50/50'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-start gap-2.5">
                              <div className={`p-2 rounded-lg shrink-0 mt-0.5 ${
                                isSelected ? 'bg-red-100 text-red-700' : 'bg-gray-100 text-gray-600'
                              }`}>
                                <FolderOpen size={20} />
                              </div>
                              <div>
                                <div className="font-bold text-sm text-gray-900 leading-snug">
                                  {folder.name}
                                </div>
                                <div className="text-xs font-mono text-gray-500 mt-1 break-all">
                                  {folder.path}
                                </div>
                              </div>
                            </div>

                            <div className="shrink-0 text-right">
                              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-bold bg-gray-100 text-gray-700">
                                {folder.pdf_count} PDF
                              </span>
                            </div>
                          </div>

                          <div className="mt-3 pt-3 border-t border-gray-100 flex items-center justify-between text-xs">
                            {isRegistered ? (
                              <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200/60">
                                <FolderCheck size={13} />
                                Terdaftar (ID: #{folder.already_registered_source_id})
                              </span>
                            ) : (
                              <span className="text-gray-400 italic">
                                Belum terdaftar (akan otomatis didaftarkan)
                              </span>
                            )}

                            <span className={`text-xs font-bold ${isSelected ? 'text-red-700' : 'text-gray-400'}`}>
                              {isSelected ? 'Terpilih' : 'Pilih'}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}

            {/* FORM REGISTRASI URL ONEDRIVE LANGSUNG */}
            {sourceType === 'onedrive' && (
              <div className="space-y-4 pt-2 border-t border-gray-100 animate-in fade-in duration-200">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                  <div>
                    <label
                      htmlFor="onedrive-source-name"
                      className="block text-xs font-bold text-gray-900 mb-1.5 uppercase tracking-wider"
                    >
                      Nama Sumber OneDrive <span className="text-red-600">*</span>
                    </label>
                    <input
                      id="onedrive-source-name"
                      type="text"
                      value={oneDriveName}
                      onChange={(e) => {
                        setOneDriveName(e.target.value);
                        if (scanInitError) setScanInitError(null);
                      }}
                      placeholder="Contoh: OneDrive Regulasi Internal DPEA"
                      className="block w-full px-3.5 py-2.5 border border-gray-300 rounded-lg text-sm bg-white focus:outline-none focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                    />
                    <p className="text-xs text-gray-500 mt-1">
                      Nama identifikasi folder OneDrive yang akan disimpan ke daftar sumber.
                    </p>
                  </div>

                  <div>
                    <label
                      htmlFor="onedrive-crawl-depth"
                      className="block text-xs font-bold text-gray-900 mb-1.5 uppercase tracking-wider"
                    >
                      Kedalaman Crawling Subfolder
                    </label>
                    <select
                      id="onedrive-crawl-depth"
                      value={oneDriveCrawlDepth}
                      onChange={(e) =>
                        setOneDriveCrawlDepth(clampCrawlDepth(Number(e.target.value)))
                      }
                      className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                    >
                      <option value={1}>1 Level (Folder Utama Saja)</option>
                      <option value={2}>2 Level (Termasuk Subfolder Tingkat 1)</option>
                      <option value={3}>3 Level (Default / Disarankan)</option>
                      <option value={4}>4 Level (Penelusuran Mendalam)</option>
                      <option value={5}>5 Level (Maksimal)</option>
                    </select>
                    <p className="text-xs text-gray-500 mt-1">
                      Rentang 1–5 level (default 3). Naikkan jika berkas berada di subfolder lebih dalam.
                    </p>
                  </div>
                </div>

                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1 mb-1.5">
                    <label
                      htmlFor="onedrive-source-url"
                      className="block text-xs font-bold text-gray-900 uppercase tracking-wider"
                    >
                      URL Berbagi OneDrive / SharePoint <span className="text-red-600">*</span>
                    </label>
                    <span className="text-xs text-gray-400">
                      Domain didukung: onedrive.live.com, 1drv.ms, *.sharepoint.com
                    </span>
                  </div>
                  <input
                    id="onedrive-source-url"
                    type="text"
                    value={oneDriveUrl}
                    onChange={(e) => {
                      const nextVal = e.target.value;
                      setOneDriveUrl(nextVal);
                      if (
                        activeOneDriveSource &&
                        normalizeOneDriveUrlForMatch(activeOneDriveSource.url) !==
                          normalizeOneDriveUrlForMatch(nextVal)
                      ) {
                        setActiveOneDriveSource(null);
                      }
                      if (oneDriveDuplicateNotice) setOneDriveDuplicateNotice(null);
                      if (scanInitError) setScanInitError(null);
                    }}
                    placeholder="https://oneojk-my.sharepoint.com/:f:/g/personal/..."
                    className="block w-full px-3.5 py-2.5 border border-gray-300 rounded-lg text-sm font-mono bg-white focus:outline-none focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                  />
                  <p className="text-xs text-gray-500 mt-1 leading-relaxed">
                    Pastikan tautan menggunakan <span className="font-mono text-gray-700">https://</span> dan dibagikan untuk{' '}
                    <span className="font-semibold text-gray-700">&quot;Siapa pun yang memiliki tautan&quot;</span>.
                    Jika URL sudah terdaftar sebelumnya, sistem otomatis memakai sumber yang tersedia.
                  </p>
                </div>
              </div>
            )}

            {/* KONFIGURASI BERSAMA (Klasifikasi, Kategori Target, Penamaan Standar) */}
            {(sourceType === 'onedrive' || sourceType === 'folder') && (
              <>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-5 pt-4 border-t border-gray-100">
                  {/* Klasifikasi Akses */}
                  <div>
                    <label
                      htmlFor="sync-access-classification"
                      className="block text-xs font-bold text-gray-900 mb-1.5 uppercase tracking-wider"
                    >
                      Klasifikasi Akses Dokumen <span className="text-red-600">*</span>
                    </label>
                    <select
                      id="sync-access-classification"
                      value={activeClassificationValue}
                      onChange={(e) => {
                        const val = e.target.value as KlasifikasiAkses;
                        if (sourceType === 'onedrive') {
                          setOneDriveAccessClassification(val);
                        } else {
                          setAccessClassification(val);
                        }
                      }}
                      className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
                    >
                      <option value="non_publik">Non-Publik (Internal Terbatas)</option>
                      <option value="publik">Publik (Dapat Diakses Terbuka)</option>
                    </select>
                    <p className="text-xs text-gray-500 mt-1 italic">
                      {sourceType === 'onedrive'
                        ? 'Default untuk sumber OneDrive adalah Non-Publik. Bila memakai sumber terdaftar lama, penarikan mengikuti klasifikasi sumber terdaftar.'
                        : 'Default untuk Folder Lokal adalah Non-Publik. Dokumen Non-Publik belum dapat dibuka PDF-nya sampai fitur login aktif (Fase 2).'}
                    </p>
                    {sourceType === 'folder' && currentRegisteredFolderSource && (
                      currentRegisteredFolderSource.default_access_classification !== accessClassification ? (
                        <div
                          role="status"
                          data-testid="sync-folder-klasifikasi-berubah"
                          className="mt-2 p-2.5 rounded-lg border bg-amber-50 border-amber-200 text-amber-900 text-xs flex items-start gap-2"
                        >
                          <AlertTriangle size={14} className="text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
                          <span className="leading-relaxed">
                            Folder ini sudah terdaftar (sumber #{currentRegisteredFolderSource.id}) dengan klasifikasi{' '}
                            <strong>{KLASIFIKASI_AKSES_LABELS[currentRegisteredFolderSource.default_access_classification]}</strong>.
                            Saat pemindaian dimulai, klasifikasi sumber akan diperbarui menjadi{' '}
                            <strong>{KLASIFIKASI_AKSES_LABELS[accessClassification]}</strong> sehingga dokumen yang ditarik ikut klasifikasi ini.
                          </span>
                        </div>
                      ) : (
                        <p
                          data-testid="sync-folder-klasifikasi-sama"
                          className="text-xs text-emerald-700 mt-1"
                        >
                          Sesuai klasifikasi sumber terdaftar #{currentRegisteredFolderSource.id} (
                          {KLASIFIKASI_AKSES_LABELS[currentRegisteredFolderSource.default_access_classification]}).
                        </p>
                      )
                    )}
                  </div>

                  {/* Kategori Target di Knowledge Base */}
                  <div>
                    <label
                      htmlFor="sync-target-category"
                      className="block text-xs font-bold text-gray-900 mb-1.5 uppercase tracking-wider"
                    >
                      Kategori Target Knowledge Base
                    </label>
                    <select
                      id="sync-target-category"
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
                    <p className="text-xs text-gray-500 mt-1">
                      Penempatan otomatis ke struktur folder Knowledge Base bila dibiarkan &quot;Semua Kategori (Otomatis)&quot;.
                    </p>
                  </div>
                </div>

                {/* Format Penamaan Berkas Standar */}
                <div className="pt-4 border-t border-gray-100">
                  <NamingFormatPicker
                    value={namingFormat}
                    onChange={setNamingFormat}
                    separator={namingSeparator}
                    onSeparatorChange={setNamingSeparator}
                  />
                </div>

                {/* Catatan Tujuan Penarikan (KB) */}
                <div className="p-4 bg-gray-50 border border-gray-200 rounded-xl flex items-start gap-3 text-xs text-gray-700">
                  <Database size={20} className="text-red-700 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-gray-900 text-sm block">
                      Tujuan Penarikan: Knowledge Base
                    </span>
                    <span className="text-gray-600 mt-0.5 block">
                      {sourceType === 'onedrive'
                        ? 'Berkas PDF terpilih dari tautan OneDrive publik akan diunduh, divalidasi, dan dimasukkan ke repositori Knowledge Base sesuai kategori target.'
                        : 'Berkas PDF dari folder lokal akan langsung dimasukkan ke repositori Knowledge Base sesuai kategori yang dipilih. Opsi arsip ZIP tidak disediakan untuk sumber folder lokal karena berkas sudah berada di filesystem lokal.'}
                    </span>
                  </div>
                </div>

                {/* Tombol Mulai Pindai */}
                <div className="flex justify-end pt-4 border-t border-gray-100">
                  <button
                    id="btn-sync-start-scan"
                    type="button"
                    onClick={handleStartScan}
                    disabled={isStartDisabled}
                    className="px-6 py-2.5 bg-red-700 hover:bg-red-800 text-white font-semibold text-sm rounded-lg shadow-sm transition-all flex items-center disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
                  >
                    {isScanInitiating ? (
                      <>
                        <Loader2 size={16} className="animate-spin mr-2" />
                        Memulai Pemindaian...
                      </>
                    ) : (
                      <>
                        {sourceType === 'onedrive'
                          ? 'Daftarkan & Pindai OneDrive'
                          : 'Mulai Pindai Folder'}
                        <ArrowRight size={16} className="ml-2" />
                      </>
                    )}
                  </button>
                </div>
              </>
            )}
          </div>
        </div>

        {/* Riwayat Job Ingest Terakhir */}
        <JobHistory />
      </div>
    );
  }

  // --------------------------------------------------------------------------
  // RENDER STEP 2: Pemindaian & Pemilihan Kandidat
  // --------------------------------------------------------------------------
  if (step === 2) {
    const isOneDriveView = activeScanSourceType === 'onedrive';
    const isScanReady = scanSession?.status === 'siap_dipilih';
    const isScanning =
      scanSession?.status === 'memindai' ||
      scanSession?.status === 'antrian' ||
      (!scanSession && !scanPolling.error);
    const isScanFailed = scanSession?.status === 'gagal';
    const isScanCancelled = scanSession?.status === 'dibatalkan';
    const isZeroCandidateNotice = Boolean(
      isScanReady &&
        !isScanFailed &&
        !isScanCancelled &&
        (scanSession?.candidates_summary?.total ?? 0) === 0 &&
        scanSession?.error_message
    );
    const sessionStats = (scanSession?.stats ?? null) as Record<string, unknown> | null;
    const missedSubfolders = Number(sessionStats?.subfolder_tidak_ditelusuri ?? 0);
    const effectiveCrawlDepth =
      clampCrawlDepth(
        Number(
          sessionStats?.kedalaman_maks ??
            scanSession?.crawl_depth ??
            lastScanParams?.crawl_depth ??
            oneDriveCrawlDepth
        )
      ) || oneDriveCrawlDepth;
    const isAtMaxCrawlDepth = effectiveCrawlDepth >= MAX_ONEDRIVE_CRAWL_DEPTH;
    const nextSuggestedDepth = clampCrawlDepth(effectiveCrawlDepth + 1);
    const showSubfolderNotice =
      missedSubfolders > 0 && (isScanReady || isScanCancelled);

    const sessionSourceLabel = isOneDriveView
      ? activeOneDriveSource?.name || oneDriveName.trim() || alamatSumberTampil(scanSession?.start_url) || '-'
      : selectedFolder?.name || scanSession?.start_url || '-';
    const sessionSourceAddress = isOneDriveView
      ? alamatSumberTampil(scanSession?.start_url || activeOneDriveSource?.url || oneDriveUrl.trim())
      : selectedFolder?.path || scanSession?.start_url || '';

    return (
      <div className="space-y-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in duration-300">
          {/* Header Sesi Pemindaian */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-5 border-b border-gray-100 gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold text-gray-900 text-base break-words">
                  {isOneDriveView ? 'Pemindaian OneDrive' : 'Pemindaian Folder'}: {sessionSourceLabel}
                </span>
                <span className="text-xs px-2.5 py-0.5 rounded-full font-semibold bg-gray-100 text-gray-700">
                  {getStatusPindaiLabel(scanSession?.status)}
                </span>
                {isOneDriveView && (
                  <span className="text-xs px-2.5 py-0.5 rounded-full font-medium bg-blue-50 text-blue-700 border border-blue-200">
                    Kedalaman: {effectiveCrawlDepth} Level
                  </span>
                )}
              </div>
              <p className="text-xs text-gray-500 font-mono mt-1 break-all">
                {sessionSourceAddress}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              {isScanning && (
                <button
                  type="button"
                  disabled={isCancellingScan}
                  onClick={handleCancelScan}
                  className="px-3.5 py-1.5 border border-red-200 text-red-700 hover:bg-red-50 text-xs font-semibold rounded-lg transition-colors flex items-center disabled:opacity-50 cursor-pointer"
                >
                  {isCancellingScan ? (
                    <Loader2 size={14} className="animate-spin mr-1.5" />
                  ) : (
                    <XCircle size={14} className="mr-1.5" />
                  )}
                  {isCancellingScan ? 'Membatalkan...' : 'Batalkan Pemindaian'}
                </button>
              )}

              {(isScanFailed || isScanCancelled || isZeroCandidateNotice) && (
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
            </div>
          </div>

          {/* Galat aksi sesi (misal gagal memulai pindai ulang / 409) */}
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

          {/* ErrorState bila koneksi polling gagal */}
          {scanPolling.error && (
            <div className="my-4">
              <ErrorState
                title="Gagal Terhubung ke Peladen"
                message={formatIngestApiError(
                  scanPolling.error,
                  isOneDriveView
                    ? 'Koneksi ke peladen terputus saat memantau pemindaian OneDrive.'
                    : 'Koneksi ke peladen terputus saat memantau pemindaian folder.'
                )}
                onRetry={scanPolling.retry}
              />
            </div>
          )}

          {/* Banner Progres Pemindaian */}
          {isScanning && (
            <div className="my-5 p-5 bg-red-50/50 border border-red-100 rounded-xl">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-semibold text-red-900 flex items-center">
                  <Loader2 size={16} className="animate-spin text-red-700 mr-2" />
                  {isOneDriveView
                    ? 'Menelusuri folder & berkas PDF pada tautan OneDrive...'
                    : 'Membaca berkas PDF dalam folder lokal...'}
                </span>
                <span className="text-xs font-mono text-red-700">
                  {scanSession?.candidates_summary?.total ?? 0} berkas terdeteksi
                </span>
              </div>
              <div className="w-full bg-red-100 rounded-full h-2 overflow-hidden">
                <div className="bg-red-700 h-2 rounded-full w-2/3 animate-pulse"></div>
              </div>
            </div>
          )}

          {/* Informasi Non-Fatal saat selesai dengan 0 kandidat (siap_dipilih) */}
          {isZeroCandidateNotice && (
            <div
              role="status"
              className="my-5 p-4 bg-amber-50 border border-amber-200 rounded-xl flex items-start text-xs text-amber-900"
            >
              <AlertTriangle size={16} className="text-amber-600 mr-2.5 shrink-0 mt-0.5" />
              <span className="leading-relaxed">{scanSession?.error_message}</span>
            </div>
          )}

          {/* Peringatan Subfolder Belum Ditelusuri (termasuk saat kandidat PDF ditemukan > 0) */}
          {showSubfolderNotice && (
            <div
              role="status"
              className="my-4 p-4 bg-amber-50 border border-amber-200 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-amber-900"
            >
              <div className="flex items-start gap-2.5">
                <AlertTriangle size={16} className="text-amber-600 shrink-0 mt-0.5" />
                <div>
                  <p className="font-bold text-amber-950">
                    {missedSubfolders} subfolder tidak ditelusuri pada kedalaman {effectiveCrawlDepth} level
                  </p>
                  <p className="mt-0.5 leading-relaxed">
                    {isAtMaxCrawlDepth
                      ? `Batas maksimal kedalaman crawling (${MAX_ONEDRIVE_CRAWL_DEPTH} level) telah tercapai sehingga subfolder lebih dalam tidak ditelusuri. Bagikan tautan langsung subfolder terkait atau unggah berkas secara manual jika masih ada dokumen di dalam subfolder tersebut.`
                      : `Sebagian subfolder tidak dibuka karena batas kedalaman saat ini (${effectiveCrawlDepth}). Anda dapat kembali ke konfigurasi dan menaikkan kedalaman crawling hingga maksimal ${MAX_ONEDRIVE_CRAWL_DEPTH} level (misal ${nextSuggestedDepth} level) agar seluruh subfolder ikut dipindai.`}
                  </p>
                </div>
              </div>
              {!isAtMaxCrawlDepth && (
                <button
                  type="button"
                  onClick={() => handleResetFlow(nextSuggestedDepth)}
                  className="shrink-0 px-3 py-1.5 bg-amber-700 hover:bg-amber-800 text-white font-semibold rounded-lg text-xs transition-colors cursor-pointer"
                >
                  Naikkan ke {nextSuggestedDepth} Level
                </button>
              )}
            </div>
          )}

          {/* Banner Galat */}
          {(isScanFailed || (!isScanReady && Boolean(scanSession?.error_message))) && (
            <div
              role="alert"
              className="my-5 p-4 bg-red-50 border border-red-200 rounded-xl flex items-start text-xs text-red-700"
            >
              <AlertCircle size={16} className="text-red-600 mr-2.5 shrink-0 mt-0.5" />
              <div>
                <p className="font-bold text-sm">Pemindaian Gagal</p>
                <p className="mt-0.5 leading-relaxed">
                  {scanSession?.error_message ||
                    (isOneDriveView
                      ? 'Terjadi kesalahan saat memindai tautan OneDrive.'
                      : 'Terjadi kesalahan saat membaca folder lokal.')}
                </p>
              </div>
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

          {/* Footer Back & Proceed Button */}
          <div className="flex flex-wrap justify-between items-center gap-3 pt-5 border-t border-gray-100 mt-6">
            <button
              type="button"
              onClick={() => handleResetFlow()}
              className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors cursor-pointer"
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
                className="px-5 py-2.5 bg-red-700 hover:bg-red-800 text-white font-semibold text-xs rounded-lg shadow-sm transition-all flex items-center disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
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
  // RENDER STEP 3: Konfirmasi & Eksekusi Penarikan Dokumen ke KB
  // --------------------------------------------------------------------------
  if (step === 3) {
    const isOneDriveView = activeScanSourceType === 'onedrive';
    const selectedCount = scanSession?.candidates_summary?.terpilih ?? candidates.filter((c) => c.selected).length;
    const targetCat = categories.find((c) => c.id === selectedCategoryId);
    const effectiveStep3Classification = isOneDriveView
      ? activeOneDriveSource?.default_access_classification ?? oneDriveAccessClassification
      : accessClassification;
    const classificationLabel =
      KLASIFIKASI_AKSES_LABELS[effectiveStep3Classification] ||
      (effectiveStep3Classification === 'publik' ? 'Publik' : 'Non-Publik');

    return (
      <div className="space-y-6">
        <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in duration-300">
          <div className="mb-6">
            <h3 className="text-lg font-bold text-gray-900">Konfirmasi Penarikan ke Knowledge Base</h3>
            <p className="text-gray-600 text-sm mt-1">
              Periksa ringkasan berkas yang akan ditarik ke dalam repositori Knowledge Base.
            </p>
          </div>

          {pullError && (
            <div
              role="alert"
              className="mb-5 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start justify-between gap-2 text-xs text-red-700"
            >
              <div className="flex items-start gap-2">
                <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
                <span>{pullError}</span>
              </div>
              <button
                type="button"
                onClick={() => setPullError(null)}
                aria-label="Tutup pesan galat penarikan"
                className="p-0.5 text-red-500 hover:text-red-700 rounded cursor-pointer"
              >
                <X size={14} />
              </button>
            </div>
          )}

          {pullStatusMessage && !pullError && isPullRunning && (
            <div className="mb-5 p-3 bg-blue-50 border border-blue-200 rounded-xl text-xs text-blue-800">
              {pullStatusMessage}
            </div>
          )}

          {/* Kartu Ringkasan Konfigurasi */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">
            <div className="p-4 bg-gray-50 border border-gray-200 rounded-xl min-w-0">
              <span className="text-xs font-bold text-gray-500 uppercase tracking-wider block">
                {isOneDriveView ? 'Sumber OneDrive' : 'Folder Sumber'}
              </span>
              <span className="font-bold text-sm text-gray-900 mt-1 block truncate">
                {isOneDriveView
                  ? activeOneDriveSource?.name || oneDriveName.trim() || 'OneDrive Publik'
                  : selectedFolder?.name}
              </span>
              <span className="text-xs font-mono text-gray-500 mt-0.5 block truncate">
                {isOneDriveView
                  ? alamatSumberTampil(scanSession?.start_url || activeOneDriveSource?.url || oneDriveUrl.trim())
                  : selectedFolder?.path}
              </span>
            </div>

            <div className="p-4 bg-gray-50 border border-gray-200 rounded-xl">
              <span className="text-xs font-bold text-gray-500 uppercase tracking-wider block">Kategori Target</span>
              <span className="font-bold text-sm text-gray-900 mt-1 block">
                {targetCat?.name || 'Semua Kategori (Otomatis)'}
              </span>
              <span className="text-xs text-gray-500 mt-0.5 block">
                Klasifikasi: {classificationLabel}
              </span>
            </div>

            <div className="p-4 bg-gray-50 border border-gray-200 rounded-xl">
              <span className="text-xs font-bold text-gray-500 uppercase tracking-wider block">Dokumen Dipilih</span>
              <span className="font-extrabold text-2xl text-red-700 mt-1 block">{selectedCount}</span>
              <span className="text-xs text-gray-500 block">Siap diproses ke Knowledge Base</span>
            </div>
          </div>

          {/* Status Penarikan Berjalan */}
          {isPullRunning && (
            <div className="p-6 bg-red-50/40 border border-red-100 rounded-xl mb-6 text-center animate-in fade-in">
              <Loader2 size={32} className="animate-spin text-red-700 mx-auto mb-3" />
              <h4 className="font-bold text-gray-900 text-sm">Menarik Dokumen ke Knowledge Base...</h4>
              <p className="text-xs text-gray-500 mt-1">
                Proses ekstraksi metadata, standarisasi nama berkas, dan penyimpanan repositori sedang berlangsung.
              </p>
              {scanSession?.pull_progress && (
                <div className="mt-4 max-w-md mx-auto">
                  <div className="flex justify-between text-xs text-gray-600 mb-1">
                    <span>
                      Progres: {scanSession.pull_progress.processed_count} dari{' '}
                      {scanSession.pull_progress.total_found ?? selectedCount}
                    </span>
                    <span className="font-mono font-bold">
                      {scanSession.pull_progress.progress_percent ??
                        Math.round(
                          (scanSession.pull_progress.processed_count /
                            Math.max(1, scanSession.pull_progress.total_found ?? selectedCount)) *
                            100
                        )}
                      %
                    </span>
                  </div>
                  <div className="w-full bg-red-100 rounded-full h-2 overflow-hidden">
                    <div 
                      className="bg-red-700 h-2 rounded-full transition-all duration-300"
                      style={{
                        width: `${
                          scanSession.pull_progress.progress_percent ??
                          Math.round(
                            (scanSession.pull_progress.processed_count /
                              Math.max(1, scanSession.pull_progress.total_found ?? selectedCount)) *
                              100
                          )
                        }%`,
                      }}
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Footer Actions */}
          <div className="flex flex-wrap justify-between items-center gap-3 pt-5 border-t border-gray-100">
            <button
              type="button"
              disabled={isPullRunning || isPullInitiating}
              onClick={() => setStep(2)}
              className="px-4 py-2 border border-gray-300 rounded-lg text-xs font-semibold text-gray-700 hover:bg-gray-50 transition-colors disabled:opacity-50 cursor-pointer"
            >
              Kembali ke Pemilihan
            </button>

            {!isPullRunning && (
              <button
                id="btn-sync-execute-pull"
                type="button"
                disabled={selectedCount === 0 || isPullInitiating}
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
                    <Database size={16} className="mr-2" />
                    {pullError ? 'Coba Tarik Ulang ke Knowledge Base' : 'Mulai Tarik Dokumen ke Knowledge Base'}
                  </>
                )}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }

  // --------------------------------------------------------------------------
  // RENDER STEP 4: Ringkasan Hasil Penarikan (PullResultSummary)
  // --------------------------------------------------------------------------
  return (
    <div className="space-y-6">
      <PullResultSummary
        scanId={activeScanId || 0}
        destination="knowledge_base"
        candidates={candidates}
        onReset={() => handleResetFlow()}
      />
    </div>
  );
}
