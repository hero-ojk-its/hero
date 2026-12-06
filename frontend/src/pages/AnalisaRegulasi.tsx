import { useState, useEffect, useCallback, useRef } from 'react';
import { useSearchParams, useLocation, Link } from 'react-router-dom';
import {
  UploadCloud,
  FileText,
  Sparkles,
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  ArrowRight,
  RefreshCw,
  Activity,
  Copy,
  RotateCcw,
  Trash2,
  Loader2,
  Info,
  X
} from 'lucide-react';

import {
  uploadDraftPdf,
  getDocumentStatus,
  checkMlHealth,
  extractMetadataFromPdf,
  isDocumentReadyForAnalysis,
  isDocumentProcessingFailed,
  getStoredAnalisaWorkspace,
  saveStoredAnalisaWorkspace,
  clearStoredAnalisaWorkspace,
  periksaHeaderPdf,
  pesanErrorDariKodeBerkas,
  deteksiGalatValidasiEkstraksiMetadata,
  pesanGalatEkstraksiMetadata,
  pesanGalatUnggahDraf,
  normalizeExtractedMetadata,
  REGULATION_TYPE_OPTIONS,
  getMetadataFieldBadgeInfo,
} from '../lib/analisaApi';
import type {
  DocumentStatusResponse,
  DraftUploadMetadata,
  MlHealthResponse,
  UploadProgressEvent,
  PesanErrorUnggah,
  MetadataAutoFieldKey,
  MetadataExtractionStatus,
} from '../lib/analisaApi';
import { potongJudul } from '../lib/kemiripanApi';
import { usePolling } from '../lib/usePolling';
import { ErrorState } from '../components/ErrorState';
import { PeringatanIsiAlert } from '../components/PeringatanIsiAlert';
import { BidangOptions } from '../components/BidangOptions';
import { ApiError, isApiConfigured } from '../lib/api';
import {
  getAppKonfigurasi,
  resolveMaxUploadMb,
  type KonfigurasiResponse,
} from '../lib/configApi';
import AnalisaState2Workspace from '../components/analisa/AnalisaState2Workspace';
import SummaryView from '../components/analisa/SummaryView';
import AnalysisHistory from '../components/analisa/AnalysisHistory';
import AnalisaBreadcrumb from '../components/analisa/AnalisaBreadcrumb';

/** Setelah durasi ini tanpa hasil, pengguna diberi tahu bahwa proses masih berjalan (polling tidak dihentikan). */
const POLLING_SOFT_TIMEOUT_MS = 120_000;

export default function AnalisaRegulasi() {
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();

  // State Deep Linking URL
  const paramDocId = searchParams.get('documentId');
  const paramMode = searchParams.get('mode') as 'deterministik' | 'ai' | null;
  const paramStage = searchParams.get('stage') as 'summary' | 'analisa' | null;

  // Active Document ID untuk Workspace
  const activeDocumentId = paramDocId && !isNaN(Number(paramDocId)) && Number(paramDocId) > 0
    ? Number(paramDocId)
    : null;
  const activeMode: 'deterministik' | 'ai' = paramMode === 'ai' ? 'ai' : 'deterministik';
  const activeStage: 'summary' | 'analisa' = paramStage === 'analisa' ? 'analisa' : 'summary';

  // 1. Metode Analisis: Selalu 'deterministik' untuk alur awal draf (Summary-First MVP 3)
  const selectedMode: 'deterministik' = 'deterministik';

  // 2. State Unggah Draf PDF
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState<boolean>(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // 3. State Metadata Draf Baru (Mulai kosong — tidak mengisi default menyesatkan sebelum ekstraksi)
  const [title, setTitle] = useState<string>('');
  const [regulationNumber, setRegulationNumber] = useState<string>('');
  const [regulationType, setRegulationType] = useState<string>('');
  const [bidang, setBidang] = useState<string>('');
  const [releaseDate, setReleaseDate] = useState<string>('');
  const [detectedYear, setDetectedYear] = useState<number | null>(null);
  // Klasifikasi akses & peran dokumen: draf kajian selalu dikunci backend menjadi 'non_publik'
  const [accessClassification, setAccessClassification] = useState<'publik' | 'non_publik'>('non_publik');
  const [activeProgressRole, setActiveProgressRole] = useState<'corpus_eksisting' | 'draft_kajian'>('draft_kajian');
  const [isExtractingMetadata, setIsExtractingMetadata] = useState<boolean>(false);
  const [extractionNote, setExtractionNote] = useState<{
    text: string;
    type: MetadataExtractionStatus;
  } | null>(null);
  // Peringatan isi dari pratinjau /extract-metadata (KONTRAK §6.1); tidak memblokir unggah
  const [peringatanIsi, setPeringatanIsi] = useState<string | null>(null);
  // Peringatan isi pada hasil unggah yang tetap sukses (mis. teks_tidak_terbaca)
  const [peringatanUnggah, setPeringatanUnggah] = useState<{ kode: string; pesan: string } | null>(null);
  const [autoExtractedFields, setAutoExtractedFields] = useState<Set<MetadataAutoFieldKey>>(
    () => new Set()
  );
  const [manualEditedFields, setManualEditedFields] = useState<Set<MetadataAutoFieldKey>>(
    () => new Set()
  );
  const extractAbortControllerRef = useRef<AbortController | null>(null);
  const extractRequestSeqRef = useRef<number>(0);
  const activeFileRef = useRef<File | null>(null);
  const manualEditedFieldsRef = useRef<Set<MetadataAutoFieldKey>>(new Set());
  const isSubmittingRef = useRef<boolean>(false);

  // 4. State Layanan ML & Eksekusi Upload
  const [appConfig, setAppConfig] = useState<KonfigurasiResponse | null>(null);

  useEffect(() => {
    let mounted = true;
    getAppKonfigurasi().then((cfg) => {
      if (mounted) {
        setAppConfig(cfg);
      }
    });
    return () => {
      mounted = false;
    };
  }, []);

  const maxUploadMb = resolveMaxUploadMb(appConfig);
  const maxUploadBytes = maxUploadMb * 1024 * 1024;

  const [mlHealth, setMlHealth] = useState<MlHealthResponse | null>(null);
  const [mlHealthLoading, setMlHealthLoading] = useState<boolean>(true);
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [uploadProgress, setUploadProgress] = useState<UploadProgressEvent | null>(null);
  const [uploadError, setUploadError] = useState<PesanErrorUnggah | null>(null);
  const [uploadedDocumentId, setUploadedDocumentId] = useState<number | null>(null);
  const uploadAbortControllerRef = useRef<AbortController | null>(null);
  const isMountedRef = useRef<boolean>(true);
  const isExplicitCancelRef = useRef<boolean>(false);
  // Tipe & state hasil unggah berupa duplikat byte-identik
  interface DuplikatInfo {
    documentId: number;
    judul: string | null;
    filename?: string | null;
    regulationNumber?: string | null;
    fileSizeBytes?: number | null;
    /** Pesan backend (KONTRAK §6.1) yang menjelaskan tindakan atas duplikat */
    pesan?: string | null;
    /** 'draft_kajian' | 'corpus_eksisting'; null bila backend belum mengirim (perilaku lama) */
    peran?: string | null;
    aktif?: boolean | null;
    diaktifkanKembali?: boolean;
  }
  const [duplikat, setDuplikat] = useState<DuplikatInfo | null>(null);

  // Ref elemen untuk auto-scroll yang nyaman saat duplikat, progres ekstraksi, atau kegagalan
  const duplicateAlertRef = useRef<HTMLDivElement | null>(null);
  const uploadErrorAlertRef = useRef<HTMLDivElement | null>(null);
  const progressCardRef = useRef<HTMLDivElement | null>(null);
  const lastScrolledDocIdRef = useRef<number | null>(null);

  // 5. State Polling Kesiapan Dokumen
  const [isPollingActive, setIsPollingActive] = useState<boolean>(false);
  const [pollingTimeoutOccurred, setPollingTimeoutOccurred] = useState<boolean>(false);
  // Galat pemeriksaan status (koneksi terputus 3x beruntun). Dokumen mungkin tetap diproses di peladen.
  const [pollingError, setPollingError] = useState<string | null>(null);

  // 6. State Pemulihan Workspace (Pekerjaan B)
  const isFromSidebarNav = Boolean((location.state as { fromSidebar?: boolean })?.fromSidebar);
  const [isRestoringWorkspace, setIsRestoringWorkspace] = useState<boolean>(!isFromSidebarNav && activeDocumentId === null);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  // Hook Polling Status Dokumen Backend (Interval 2s, tanpa batas waktu: dokumen tebal tetap dipantau sampai selesai)
  const documentPolling = usePolling<DocumentStatusResponse>({
    fn: (signal) => getDocumentStatus(uploadedDocumentId!, signal),
    isTerminal: (doc) => isDocumentReadyForAnalysis(doc) || isDocumentProcessingFailed(doc),
    interval: 2000,
    enabled: isPollingActive && uploadedDocumentId !== null && uploadedDocumentId > 0,
    resetKey: uploadedDocumentId,
    onSuccess: (doc) => {
      setIsPollingActive(false);
      setPollingTimeoutOccurred(false);
      setPollingError(null);
      if (doc.document_role) {
        setActiveProgressRole(doc.document_role);
      }
      // Baca klasifikasi aktual dari response backend (Pekerjaan A)
      if (doc.document_role === 'draft_kajian') {
        setAccessClassification('non_publik');
      } else if (doc.access_classification) {
        setAccessClassification(doc.access_classification);
      }
      if (isDocumentReadyForAnalysis(doc)) {
        // Dokumen siap dianalisis: transisi ke Summary Workspace (Summary-First) via useSearchParams
        const effectiveMode = 'deterministik';
        if (uploadedDocumentId) {
          saveStoredAnalisaWorkspace({
            documentId: uploadedDocumentId,
            mode: effectiveMode,
            stage: 'summary',
          });
        }
        setSearchParams({
          documentId: String(uploadedDocumentId),
          mode: effectiveMode,
          stage: 'summary',
        });
      }
    },
    onError: (err) => {
      setIsPollingActive(false);
      if (err.message && err.message.toLowerCase().includes('melebihi batas waktu')) {
        setPollingTimeoutOccurred(true);
      } else {
        setPollingError(err.message || 'Gagal memeriksa status dokumen di peladen.');
      }
    },
  });

  // Peringatan lunak: bila belum selesai setelah POLLING_SOFT_TIMEOUT_MS, beri tahu pengguna
  // (polling tetap berjalan; dokumen tebal atau scan memang bisa lama).
  useEffect(() => {
    if (!isPollingActive || !uploadedDocumentId) return;
    const timer = setTimeout(() => setPollingTimeoutOccurred(true), POLLING_SOFT_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [isPollingActive, uploadedDocumentId]);

  // Simpan referensi polling terbaru ke dalam ref via effect agar fungsi stop() selalu mutakhir tanpa memicu peringatan render ref
  const documentPollingRef = useRef(documentPolling);
  useEffect(() => {
    documentPollingRef.current = documentPolling;
  }, [documentPolling]);

  // Hentikan dan bersihkan polling serta request in-flight hanya saat komponen dilepas (unmount sejati)
  useEffect(() => {
    isMountedRef.current = true;
    return () => {
      isMountedRef.current = false;
      documentPollingRef.current.stop();
      if (uploadAbortControllerRef.current) {
        uploadAbortControllerRef.current.abort('Komponen AnalisaRegulasi dilepas (unmount).');
      }
      if (extractAbortControllerRef.current) {
        extractAbortControllerRef.current.abort('Komponen AnalisaRegulasi dilepas (unmount).');
      }
    };
  }, []);

  // Efek auto-scroll ke kartu progres ekstraksi (dijaga agar hanya berjalan SATU KALI per docId)
  useEffect(() => {
    if (uploadedDocumentId && isPollingActive && lastScrolledDocIdRef.current !== uploadedDocumentId) {
      lastScrolledDocIdRef.current = uploadedDocumentId;
      const timer = setTimeout(() => {
        if (progressCardRef.current) {
          progressCardRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
          progressCardRef.current.focus({ preventScroll: true });
        }
      }, 100);
      return () => clearTimeout(timer);
    }
  }, [uploadedDocumentId, isPollingActive]);

  // Pengecekan Kesiapan Layanan ML Lapisan Data saat inisialisasi
  const checkHealthStatus = useCallback(async () => {
    setMlHealthLoading(true);
    try {
      const health = await checkMlHealth();
      setMlHealth(health);
    } catch {
      setMlHealth(null);
    } finally {
      setMlHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    let isCancelled = false;

    const runInit = async () => {
      await Promise.resolve();
      if (!isCancelled) {
        checkHealthStatus();
      }
    };

    runInit();

    return () => {
      isCancelled = true;
    };
  }, [checkHealthStatus]);

  // Efek Pemulihan Workspace Analisa Regulasi (Pekerjaan B)
  useEffect(() => {
    const fromSidebar = Boolean((location.state as { fromSidebar?: boolean })?.fromSidebar);
    if (fromSidebar) {
      setUploadedDocumentId(null);
      setSelectedFile(null);
      setUploadError(null);
      setIsPollingActive(false);
      setRestoreError(null);
      setIsRestoringWorkspace(false);
    }
  }, [location.state]);

  useEffect(() => {
    let isCancelled = false;

    const restoreWorkspace = async () => {
      // 1. Jika URL sudah memiliki documentId aktif, simpan ke storage dan selesai
      if (activeDocumentId !== null) {
        saveStoredAnalisaWorkspace({
          documentId: activeDocumentId,
          mode: activeMode,
          stage: activeStage,
        });
        setIsRestoringWorkspace(false);
        return;
      }

      // 2. Jika navigasi berasal dari sidebar, jangan ambil documentId dari sessionStorage (fresh navigation ke upload/pilih draft)
      const fromSidebar = Boolean((location.state as { fromSidebar?: boolean })?.fromSidebar);
      if (fromSidebar) {
        setIsRestoringWorkspace(false);
        return;
      }

      // 3. Jika URL tidak punya documentId, periksa apakah ada session yang tersimpan
      const stored = getStoredAnalisaWorkspace();
      if (!stored || !stored.documentId) {
        setIsRestoringWorkspace(false);
        return;
      }

      // 3. Validasi ke backend via GET /api/v1/documents/{document_id}
      try {
        const doc = await getDocumentStatus(stored.documentId);
        if (isCancelled) return;

        // Baca peran dan klasifikasi aktual dari response backend (Pekerjaan A)
        if (doc.document_role) {
          setActiveProgressRole(doc.document_role);
        }
        if (doc.document_role === 'draft_kajian') {
          setAccessClassification('non_publik');
        } else if (doc.access_classification) {
          setAccessClassification(doc.access_classification);
        }

        if (isDocumentReadyForAnalysis(doc)) {
          // Dokumen sudah terindeks: pulihkan ke Workspace via useSearchParams
          const targetMode = stored.mode || 'deterministik';
          const targetStage = stored.stage || 'summary';
          setSearchParams({
            documentId: String(stored.documentId),
            mode: targetMode,
            stage: targetStage,
          }, { replace: true });
        } else if (doc.processing_status === 'diproses' || doc.processing_status === 'diterima') {
          // Dokumen masih dalam proses: pulihkan State 1 dan aktifkan polling 2 detik
          setUploadedDocumentId(stored.documentId);
          if (doc.title) setTitle(doc.title);
          setIsPollingActive(true);
        } else if (isDocumentProcessingFailed(doc)) {
          // Dokumen gagal diproses
          setUploadedDocumentId(stored.documentId);
        }
      } catch (err: unknown) {
        if (isCancelled) return;
        // Dokumen tidak ditemukan atau akses ditolak
        clearStoredAnalisaWorkspace();
        if (err instanceof ApiError && err.status === 404) {
          setRestoreError(`Dokumen analisis sebelumnya (#${stored.documentId}) tidak ditemukan di peladen.`);
        } else if (err instanceof ApiError && err.status === 403) {
          setRestoreError(`Akses ke dokumen analisis sebelumnya (#${stored.documentId}) dibatasi (memerlukan sesi login).`);
        }
      } finally {
        if (!isCancelled) {
          setIsRestoringWorkspace(false);
        }
      }
    };

    restoreWorkspace();

    return () => {
      isCancelled = true;
    };
  }, [activeDocumentId, activeMode, activeStage, setSearchParams]);

  // Handler Drag & Drop File
  const handleDragOver = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const scrollToUploadError = useCallback(() => {
    setTimeout(() => {
      uploadErrorAlertRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }, 60);
  }, []);

  const abortActiveExtraction = useCallback(() => {
    extractRequestSeqRef.current += 1;
    if (extractAbortControllerRef.current) {
      extractAbortControllerRef.current.abort();
      extractAbortControllerRef.current = null;
    }
    setIsExtractingMetadata(false);
  }, []);

  const resetDraftMetadata = useCallback((clearManualEdits = true) => {
    setTitle('');
    setRegulationNumber('');
    setRegulationType('');
    setBidang('');
    setReleaseDate('');
    setDetectedYear(null);
    setExtractionNote(null);
    setPeringatanIsi(null);
    setAutoExtractedFields(new Set());
    if (clearManualEdits) {
      manualEditedFieldsRef.current = new Set();
      setManualEditedFields(new Set());
    }
  }, []);

  const handleManualFieldChange = (
    field: MetadataAutoFieldKey,
    setter: (value: string) => void,
    value: string
  ) => {
    setter(value);
    const nextManual = new Set(manualEditedFieldsRef.current);
    nextManual.add(field);
    manualEditedFieldsRef.current = nextManual;
    setManualEditedFields(nextManual);
  };

  const tolakBerkasTidakValid = useCallback((galat: PesanErrorUnggah) => {
    abortActiveExtraction();
    activeFileRef.current = null;
    setSelectedFile(null);
    resetDraftMetadata(true);
    setUploadError(galat);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    scrollToUploadError();
  }, [abortActiveExtraction, resetDraftMetadata, scrollToUploadError]);

  const runMetadataExtraction = useCallback(async (file: File, isRetry = false) => {
    abortActiveExtraction();
    activeFileRef.current = file;
    const seq = extractRequestSeqRef.current;

    if (!isRetry) {
      resetDraftMetadata(true);
    } else {
      setExtractionNote(null);
      setPeringatanIsi(null);
    }

    const cleanBase = file.name.replace(/\.pdf$/i, '').replace(/[_-]/g, ' ');

    if (!isApiConfigured) {
      if (!manualEditedFieldsRef.current.has('title')) {
        setTitle(cleanBase);
      }
      setExtractionNote({
        text: 'Mode contoh aktif tanpa peladen backend. Lengkapi kolom informasi draf secara manual sebelum memulai analisa.',
        type: 'empty',
      });
      return;
    }

    const controller = new AbortController();
    extractAbortControllerRef.current = controller;
    setIsExtractingMetadata(true);

    try {
      const extracted = await extractMetadataFromPdf(file, controller.signal);
      if (
        !isMountedRef.current ||
        controller.signal.aborted ||
        seq !== extractRequestSeqRef.current ||
        activeFileRef.current !== file
      ) {
        return;
      }

      const normalized = normalizeExtractedMetadata(extracted, cleanBase);
      const edited = manualEditedFieldsRef.current;
      const nextAutoFields = new Set<MetadataAutoFieldKey>();

      if (normalized.title && !edited.has('title')) {
        setTitle(normalized.title);
        nextAutoFields.add('title');
      }
      if (normalized.regulationNumber && !edited.has('regulation_number')) {
        setRegulationNumber(normalized.regulationNumber);
        nextAutoFields.add('regulation_number');
      }
      if (normalized.regulationType && !edited.has('regulation_type')) {
        setRegulationType(normalized.regulationType);
        nextAutoFields.add('regulation_type');
      }
      if (normalized.bidang && !edited.has('bidang')) {
        setBidang(normalized.bidang);
        nextAutoFields.add('bidang');
      }
      if (normalized.releaseDate && !edited.has('release_date')) {
        setReleaseDate(normalized.releaseDate);
        nextAutoFields.add('release_date');
      }
      if (normalized.regulationYear !== null) {
        setDetectedYear(normalized.regulationYear);
        nextAutoFields.add('regulation_year');
      } else {
        setDetectedYear(null);
      }

      setAutoExtractedFields(nextAutoFields);
      setPeringatanIsi(extracted.peringatan_isi?.trim() || null);

      if (normalized.status === 'success') {
        setExtractionNote({
          text: 'Metadata terdeteksi otomatis dari naskah PDF. Anda dapat memeriksa dan mengoreksinya sebelum memulai analisa.',
          type: 'success',
        });
      } else if (normalized.status === 'partial') {
        setExtractionNote({
          text: 'Sebagian metadata terdeteksi dari naskah PDF. Silakan periksa atau lengkapi kolom yang belum teridentifikasi di bawah.',
          type: 'partial',
        });
      } else {
        setExtractionNote({
          text: 'Tidak ada metadata terstruktur yang teridentifikasi dari naskah PDF. Lengkapi kolom informasi draf secara manual atau coba Ekstrak Ulang.',
          type: 'empty',
        });
      }
    } catch (err: unknown) {
      if (
        !isMountedRef.current ||
        controller.signal.aborted ||
        seq !== extractRequestSeqRef.current ||
        activeFileRef.current !== file
      ) {
        return;
      }
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (err instanceof Error && err.name === 'AbortError') return;

      // Jika backend eksplisit menolak karena file PDF rusak/terenkripsi/format invalid/kebesaran, tampilkan pesan yang jelas
      const galatBerkas = deteksiGalatValidasiEkstraksiMetadata(err, maxUploadMb);
      if (galatBerkas) {
        tolakBerkasTidakValid(galatBerkas);
        return;
      }

      // Tidak memblokir pengguna bila ekstraksi gagal — tampilkan pesan error yang jujur + tombol Ekstrak Ulang
      setExtractionNote({
        text: pesanGalatEkstraksiMetadata(err),
        type: 'error',
      });
    } finally {
      if (seq === extractRequestSeqRef.current) {
        setIsExtractingMetadata(false);
        if (extractAbortControllerRef.current === controller) {
          extractAbortControllerRef.current = null;
        }
      }
    }
  }, [abortActiveExtraction, maxUploadMb, resetDraftMetadata, tolakBerkasTidakValid]);

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      void handleFileSelected(e.dataTransfer.files[0]);
    }
  };

  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    // Reset nilai input agar pengguna dapat memilih ulang berkas yang sama setelah perbaikan
    e.target.value = '';
    if (file) {
      void handleFileSelected(file);
    }
  };

  const handleFileSelected = async (file: File) => {
    // 1. Validasi ekstensi & MIME PDF di frontend
    const namaLower = file.name.toLowerCase();
    const isPdfExt = namaLower.endsWith('.pdf');
    const isPdfMime = file.type === 'application/pdf';
    if (!isPdfExt && !isPdfMime) {
      tolakBerkasTidakValid(
        pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb) ?? {
          judul: 'Berkas tidak dapat diproses',
          deskripsi: 'Pastikan berkas yang diunggah merupakan dokumen peraturan dalam format PDF.',
          solusi: 'Periksa kembali file yang dipilih, lalu unggah ulang dokumen PDF peraturan yang sesuai.',
        }
      );
      return;
    }

    // 2. Validasi berkas kosong (0 byte) sebelum mengirim request
    if (file.size === 0) {
      tolakBerkasTidakValid(pesanErrorDariKodeBerkas('berkas_kosong', maxUploadMb)!);
      return;
    }

    // 3. Validasi batas ukuran unggah (dinamis dari backend, fallback 25 MB)
    if (file.size > maxUploadBytes) {
      tolakBerkasTidakValid(pesanErrorDariKodeBerkas('ukuran_melebihi_batas', maxUploadMb)!);
      return;
    }

    // 4. Validasi magic header '%PDF-' agar file non-PDF yang diubah ekstensinya langsung tertangkap
    const headerValid = await periksaHeaderPdf(file);
    if (!headerValid) {
      tolakBerkasTidakValid(pesanErrorDariKodeBerkas('format_tidak_didukung', maxUploadMb)!);
      return;
    }

    setUploadError(null);
    setDuplikat(null);
    setSelectedFile(file);
    await runMetadataExtraction(file, false);
  };

  const handleRemoveFile = () => {
    abortActiveExtraction();
    activeFileRef.current = null;
    setSelectedFile(null);
    setUploadError(null);
    setDuplikat(null);
    resetDraftMetadata(true);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  // Kartu duplikat -> "Unggah berkas lain": kosongkan berkas & seluruh metadata berkas sebelumnya
  const handleUnggahBerkasLain = () => {
    abortActiveExtraction();
    activeFileRef.current = null;
    clearStoredAnalisaWorkspace();
    setUploadedDocumentId(null);
    lastScrolledDocIdRef.current = null;
    setIsPollingActive(false);
    documentPolling.stop();
    setRestoreError(null);
    setDuplikat(null);
    setSelectedFile(null);
    setUploadError(null);
    setIsUploading(false);
    setUploadProgress(null);
    resetDraftMetadata(true);
    isExplicitCancelRef.current = false;
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  // Handler Submit Unggah Draf
  const handleSubmitUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isExtractingMetadata || isUploading || isPollingActive || isSubmittingRef.current) {
      return;
    }
    if (!selectedFile) {
      setUploadError({
        judul: 'Berkas belum dipilih',
        deskripsi: 'Belum ada dokumen peraturan PDF yang dipilih untuk dianalisis.',
        solusi: 'Pilih atau seret berkas PDF peraturan ke area unggah di atas terlebih dahulu.',
      });
      scrollToUploadError();
      return;
    }
    if (!title.trim()) {
      setUploadError({
        judul: 'Judul draf regulasi wajib diisi',
        deskripsi: 'Judul dokumen masih kosong dan diperlukan untuk identifikasi hasil analisis.',
        solusi: 'Lengkapi kolom Judul Draf Regulasi terlebih dahulu, lalu kirim ulang.',
      });
      scrollToUploadError();
      return;
    }

    isSubmittingRef.current = true;
    setUploadError(null);
    setDuplikat(null);
    setActiveProgressRole('draft_kajian');
    setAccessClassification('non_publik');
    setIsUploading(true);
    setUploadProgress(null);
    setPollingTimeoutOccurred(false);
    setPollingError(null);
    setPeringatanUnggah(null);
    isExplicitCancelRef.current = false;

    if (uploadAbortControllerRef.current) {
      uploadAbortControllerRef.current.abort();
    }
    const uploadCtrl = new AbortController();
    uploadAbortControllerRef.current = uploadCtrl;

    try {
      // Unggah draf analisa tetap memakai uploadDraftPdf (document_role = 'draft_kajian')
      const metadata: DraftUploadMetadata = {
        title: title.trim(),
        regulation_number: regulationNumber.trim() || undefined,
        regulation_type: regulationType.trim() || undefined,
        bidang: bidang.trim() || undefined,
        release_date: releaseDate.trim() || undefined,
        access_classification: 'publik',
      };

      // Unggah via API client dengan pemantauan progress byte riil
      const result = await uploadDraftPdf(
        selectedFile,
        metadata,
        uploadCtrl.signal,
        (progress) => {
          if (isMountedRef.current) {
            setUploadProgress(progress);
          }
        }
      );

      if (!isMountedRef.current) return;

      // Duplikat byte-identik: tampilkan kartu peringatan di State 1 dan lakukan auto-scroll terarah
      if (result.isDuplicate) {
        setIsUploading(false);
        setUploadProgress(null);
        uploadAbortControllerRef.current = null;
        setDuplikat({
          documentId: result.duplicateOfDocumentId ?? result.documentId,
          judul: result.duplicateTitle ?? null,
          filename: result.filename,
          regulationNumber: result.duplicateRegulationNumber ?? null,
          fileSizeBytes: result.fileSizeBytes ?? null,
          pesan: result.duplicateMessage ?? null,
          peran: result.duplicatePeran ?? null,
          aktif: result.duplicateAktif ?? null,
          diaktifkanKembali: result.diaktifkanKembali === true,
        });
        setTimeout(() => {
          duplicateAlertRef.current?.scrollIntoView({
            behavior: 'smooth',
            block: 'center',
          });
        }, 100);
        return;
      }

      const docId = result.documentId;
      setUploadedDocumentId(docId);
      setPeringatanUnggah(result.peringatan ?? null);
      saveStoredAnalisaWorkspace({ documentId: docId, mode: selectedMode, stage: 'summary' });
      setIsUploading(false);
      setUploadProgress(null);
      uploadAbortControllerRef.current = null;

      // Catat docId agar auto-scroll hanya dijalankan satu kali (mencegah scroll berulang saat polling)
      lastScrolledDocIdRef.current = docId;

      // Mulai polling status pemrosesan dokumen di backend
      setIsPollingActive(true);

      // Jadwalkan auto-scroll ke kartu progres ekstraksi setelah komponen ter-mount di DOM
      setTimeout(() => {
        if (progressCardRef.current) {
          progressCardRef.current.scrollIntoView({ behavior: 'smooth', block: 'center' });
          progressCardRef.current.focus({ preventScroll: true });
        }
      }, 100);
    } catch (err: unknown) {
      if (!isMountedRef.current) {
        return;
      }
      const isAborted =
        (err instanceof DOMException && err.name === 'AbortError') ||
        (err instanceof Error && err.name === 'AbortError');
      if (isAborted) {
        setIsUploading(false);
        setUploadProgress(null);
        // Tampilkan pesan jika pembatalan terjadi di luar aksi klik sengaja pengguna
        if (!isExplicitCancelRef.current) {
          setUploadError({
            judul: 'Unggahan terputus atau dibatalkan',
            deskripsi: 'Proses pengiriman berkas ke peladen terhenti sebelum selesai.',
            solusi: 'Pastikan koneksi jaringan stabil, lalu klik Mulai Analisis Regulasi untuk mengunggah ulang.',
          });
          scrollToUploadError();
        }
        return;
      }
      setIsUploading(false);
      setUploadProgress(null);
      setUploadError(pesanGalatUnggahDraf(err, maxUploadMb));
      scrollToUploadError();
    } finally {
      isSubmittingRef.current = false;
    }
  };

  // Handler Pembukaan Dokumen ke Workspace
  const handleOpenWorkspace = (
    docId: number,
    mode: 'deterministik' | 'ai' = selectedMode,
    stage: 'summary' | 'analisa' = 'summary'
  ) => {
    documentPolling.stop();
    setIsPollingActive(false);
    if (uploadAbortControllerRef.current) {
      isExplicitCancelRef.current = true;
      uploadAbortControllerRef.current.abort();
      uploadAbortControllerRef.current = null;
    }
    const effectiveMode = (mlHealth && mlHealth.mode_ai === false) ? 'deterministik' : mode;
    saveStoredAnalisaWorkspace({ documentId: docId, mode: effectiveMode, stage });
    setSearchParams({
      documentId: String(docId),
      mode: effectiveMode,
      stage,
    });
  };

  // Handler Lanjutkan ke Workspace Analisa Lengkap (Stage 2)
  const handleProceedToAnalisa = () => {
    if (activeDocumentId === null) return;
    saveStoredAnalisaWorkspace({
      documentId: activeDocumentId,
      mode: activeMode,
      stage: 'analisa',
    });
    setSearchParams({
      documentId: String(activeDocumentId),
      mode: activeMode,
      stage: 'analisa',
    });
  };

  // Handler Kembali ke Ringkasan Eksekutif & Key Takeaways (Summary View)
  const handleBackToSummary = () => {
    if (activeDocumentId === null) return;
    saveStoredAnalisaWorkspace({
      documentId: activeDocumentId,
      mode: activeMode,
      stage: 'summary',
    });
    setSearchParams({
      documentId: String(activeDocumentId),
      mode: activeMode,
      stage: 'summary',
    });
  };

  // Handler Kembali dari Workspace ke State 1 (Upload Draf Baru)
  const handleBackToState1 = () => {
    clearStoredAnalisaWorkspace();
    setSearchParams({});
    documentPolling.stop();
    setIsPollingActive(false);
    if (uploadAbortControllerRef.current) {
      isExplicitCancelRef.current = true;
      uploadAbortControllerRef.current.abort();
      uploadAbortControllerRef.current = null;
    }
    setIsUploading(false);
    setUploadProgress(null);
    setUploadedDocumentId(null);
    setActiveProgressRole('draft_kajian');
    setAccessClassification('non_publik');
    lastScrolledDocIdRef.current = null;
    setPollingTimeoutOccurred(false);
    setPollingError(null);
    setDuplikat(null);
    setSelectedFile(null);
    setTitle('');
    setRegulationNumber('');
    setExtractionNote(null);
    setIsExtractingMetadata(false);
    setRestoreError(null);
    checkHealthStatus();
  };

  // Tampilan Memulihkan Sesi Ruang Kerja Sebelumnya (Pekerjaan B)
  if (isRestoringWorkspace && activeDocumentId === null && getStoredAnalisaWorkspace() !== null) {
    return (
      <div className="flex flex-col items-center justify-center min-h-[400px] space-y-3">
        <RefreshCw size={24} className="animate-spin text-red-700" />
        <p className="text-xs font-semibold text-gray-600">Memulihkan ruang kerja analisis regulasi...</p>
      </div>
    );
  }

  // ============================================================================
  // TAMPILAN WORKSPACE: SUMMARY VIEW (STAGE 1.5) ATAU ANALISA REGULASI (STAGE 2)
  // ============================================================================
  if (activeDocumentId !== null) {
    if (activeStage === 'analisa') {
      return (
        <AnalisaState2Workspace
          key={`analisa-${activeDocumentId}`}
          documentId={activeDocumentId}
          mode={activeMode}
          onBackToState1={handleBackToState1}
          onBackToSummary={handleBackToSummary}
        />
      );
    }

    return (
      <SummaryView
        key={`summary-${activeDocumentId}`}
        documentId={activeDocumentId}
        onBackToState1={handleBackToState1}
        onProceedToAnalisa={handleProceedToAnalisa}
      />
    );
  }

  // ============================================================================
  // TAMPILAN STATE 1: UNGGAH DRAFT PERATURAN UNTUK DIANALISIS
  // ============================================================================
  return (
    <div className="max-w-[1240px] mx-auto space-y-6 font-sans pb-16">
      {/* 1. Breadcrumb Navigasi */}
      <AnalisaBreadcrumb stage="initial" />

      {/* 2. Top Header Title & Service Status */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 tracking-tight">Analisa Regulasi</h1>
          <p className="text-sm text-gray-500 mt-1 leading-relaxed">
            Unggah dan analisis rancangan regulasi untuk mengidentifikasi kewajiban, larangan, sanksi, dan struktur pasal.
          </p>
        </div>

        {/* Indikator Status Kesiapan Layanan ML Lapisan Data */}
        <div className="shrink-0 flex items-center gap-2">
          {mlHealthLoading ? (
            <div className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-gray-100 text-gray-600 border border-gray-200">
              <RefreshCw size={12} className="animate-spin text-gray-500" />
              <span>Memeriksa layanan...</span>
            </div>
          ) : mlHealth?.status === 'siap' ? (
            <div
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 shadow-2xs"
              title={`Korpus: ${mlHealth.korpus?.dokumen ?? 0} dokumen, ${mlHealth.korpus?.pasal ?? 0} pasal. Mode AI: ${mlHealth.mode_ai ? 'Aktif' : 'Non-aktif'}`}
            >
              <Activity size={13} className="text-emerald-600" />
              <span>Layanan ML Siap</span>
            </div>
          ) : (
            <div
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 shadow-2xs"
              title="Layanan ML Lapisan Data belum aktif. Analisis otomatis memerlukan jembatan 'hero bridge serve'."
            >
              <AlertCircle size={13} className="text-amber-600" />
              <span>Layanan ML Belum Siap (hero bridge serve)</span>
            </div>
          )}
        </div>
      </div>

      {/* Banner Galat Pemulihan Workspace (Pekerjaan B) */}
      {restoreError && (
        <div className="p-4 bg-amber-50 border border-amber-200 rounded-xl flex items-center justify-between text-xs text-amber-900 animate-in fade-in">
          <div className="flex items-center gap-2.5">
            <AlertCircle size={18} className="text-amber-700 shrink-0" />
            <span>{restoreError}</span>
          </div>
          <button
            type="button"
            onClick={() => {
              setRestoreError(null);
              clearStoredAnalisaWorkspace();
            }}
            className="px-3 py-1 bg-white border border-amber-300 hover:bg-amber-100 text-amber-900 rounded-md font-semibold cursor-pointer shrink-0"
          >
            Mulai Analisis Baru
          </button>
        </div>
      )}

      {/* 2b. Hasil unggah duplikat byte-identik (Inline alert dengan role="alert" dan auto-scroll) */}
      {duplikat && (() => {
        // Saran Rafli (PR #286, temuan UAT Fase 3-4 No 1): duplikat dokumen KB dibuka dari KB,
        // draf nonaktif tidak diberi tombol buka hasil (akan berujung "Dokumen tidak aktif")
        const duplikatDiKb = duplikat.peran === 'corpus_eksisting';
        // Pesan backend dipakai hanya bila ada tindakan khusus; duplikat draf aktif biasa memakai teks lama
        // yang lebih awam (pesan backend untuk kasus itu menyebut hash/ukuran byte)
        const pakaiPesanBackend =
          Boolean(duplikat.pesan) && (duplikatDiKb || duplikat.diaktifkanKembali || duplikat.aktif === false);
        return (
        <div
          ref={duplicateAlertRef}
          role="alert"
          className="bg-amber-50/95 border-2 border-amber-300 rounded-xl p-5 shadow-sm space-y-4 animate-in fade-in duration-200"
        >
          <div className="flex items-start gap-3.5">
            <div className="w-10 h-10 rounded-lg bg-amber-100 text-amber-800 border border-amber-200 flex items-center justify-center shrink-0">
              <Copy size={20} />
            </div>
            <div className="min-w-0 space-y-1">
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-bold text-amber-950">
                  {duplikatDiKb ? 'Berkas Sudah Ada di Knowledge Base' : 'Dokumen Terdeteksi Duplikat'}
                </h3>
                <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-200/80 text-amber-900">
                  Sudah Terdaftar
                </span>
                {duplikat.diaktifkanKembali && (
                  <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">
                    Draft diaktifkan kembali
                  </span>
                )}
              </div>
              <p className="text-xs text-amber-900 leading-relaxed">
                {pakaiPesanBackend
                  ? duplikat.pesan
                  : 'Sistem mendeteksi berkas ini memiliki hash identik secara digital dengan dokumen draf regulasi yang sudah pernah diunggah sebelumnya. Berkas tidak diunggah ulang untuk mencegah redundansi pangkalan data.'}
              </p>
            </div>
          </div>

          {/* Rincian Dokumen Terdaftar */}
          <div className="bg-white/80 border border-amber-200 rounded-lg p-3.5 space-y-2 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-gray-700">
              <div>
                <span className="text-[11px] text-gray-500 block">Berkas Baru yang Diuji:</span>
                <span className="font-semibold text-gray-900 truncate block">
                  {duplikat.filename || selectedFile?.name || 'Berkas PDF'}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-gray-500 block">Dokumen Pembanding di Sistem:</span>
                <span className="font-semibold text-red-700 block font-mono">
                  {duplikatDiKb ? 'Dokumen KB' : 'Draft'} #{duplikat.documentId}
                  {duplikat.aktif === false && (
                    <span className="ml-1.5 font-sans text-[10px] font-semibold text-gray-500">(nonaktif)</span>
                  )}
                </span>
              </div>
            </div>

            {duplikat.judul && (
              <div className="pt-1 border-t border-amber-100">
                <span className="text-[11px] text-gray-500 block">Judul Dokumen Terdaftar:</span>
                <p className="font-medium text-gray-900 italic">
                  "{potongJudul(duplikat.judul)}"
                </p>
              </div>
            )}

            {duplikat.regulationNumber && (
              <div>
                <span className="text-[11px] text-gray-500 block">Nomor Regulasi:</span>
                <span className="font-semibold text-gray-800">{duplikat.regulationNumber}</span>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            {duplikatDiKb ? (
              <Link
                to={`/knowledge/detail/${duplikat.documentId}`}
                className="inline-flex items-center gap-1.5 px-4 py-2 bg-red-700 hover:bg-red-800 text-white rounded-lg text-xs font-semibold cursor-pointer shadow-xs transition"
              >
                <span>Lihat di Knowledge Base</span>
                <ArrowRight size={14} />
              </Link>
            ) : duplikat.aktif !== false ? (
              <button
                type="button"
                onClick={() => handleOpenWorkspace(duplikat.documentId)}
                className="inline-flex items-center gap-1.5 px-4 py-2 bg-red-700 hover:bg-red-800 text-white rounded-lg text-xs font-semibold cursor-pointer shadow-xs transition"
              >
                <span>Buka Hasil Draf Sebelumnya</span>
                <ArrowRight size={14} />
              </button>
            ) : null}
            <button
              type="button"
              onClick={handleUnggahBerkasLain}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-white border border-gray-300 hover:bg-gray-50 text-gray-700 rounded-lg text-xs font-semibold cursor-pointer transition shadow-2xs"
            >
              <RotateCcw size={13} className="text-gray-500" />
              <span>Unggah Berkas Lain</span>
            </button>
          </div>
        </div>
        );
      })()}

      {/* 3. MODUL PROGRES & POLLING UNGGAH DRAF (Aktif saat proses upload & ekstraksi berlangsung) */}
      {(isUploading || isPollingActive || pollingTimeoutOccurred || pollingError) && (
        <div
          ref={progressCardRef}
          tabIndex={-1}
          role="region"
          aria-label="Progres Ekstraksi Regulasi"
          className="bg-white rounded-xl border border-gray-200 p-6 shadow-sm space-y-4 focus:outline-none scroll-mt-6"
        >
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3 border-b border-gray-100">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-lg bg-red-50 text-red-700 border border-red-100 flex items-center justify-center shrink-0">
                {isUploading ? (
                  <UploadCloud size={20} className="text-red-700 animate-pulse" />
                ) : (
                  <Clock size={20} className="animate-spin text-red-700" />
                )}
              </div>
              <div className="min-w-0">
                <h3 className="text-sm font-bold text-gray-900">
                  {isUploading
                    ? 'Mengunggah Berkas Draf Regulasi ke Peladen...'
                    : 'Memproses Ekstraksi Naskah di Peladen...'}
                </h3>
                <p className="text-xs text-gray-500 mt-0.5 truncate">
                  {selectedFile ? `${selectedFile.name} • ${(selectedFile.size / (1024 * 1024)).toFixed(2)} MB` : ''}
                  {uploadedDocumentId ? ` • ID Dokumen: #${uploadedDocumentId}` : ''}
                  {(() => {
                    const effectiveRole = documentPolling.data?.document_role ?? activeProgressRole;
                    const effectiveClassification: 'publik' | 'non_publik' =
                      effectiveRole === 'draft_kajian'
                        ? 'non_publik'
                        : documentPolling.data?.access_classification ?? accessClassification;
                    const label =
                      effectiveClassification === 'non_publik'
                        ? effectiveRole === 'draft_kajian'
                          ? 'Non-Publik (Draf Kajian)'
                          : 'Non-Publik (Terbatas)'
                        : 'Publik (Terbuka)';
                    return ` • Klasifikasi: ${label}`;
                  })()}
                </p>
              </div>
            </div>

            {uploadedDocumentId && !isUploading && (
              <span className={`px-2.5 py-1 rounded-md text-xs font-semibold shrink-0 self-start sm:self-auto border ${
                documentPolling.data?.processing_status === 'terindeks' || documentPolling.data?.processing_status === 'perlu_koreksi'
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : documentPolling.data?.processing_status === 'diproses'
                  ? 'bg-amber-50 text-amber-800 border-amber-200'
                  : documentPolling.data?.processing_status === 'gagal' || documentPolling.data?.processing_status === 'ditolak'
                  ? 'bg-rose-50 text-rose-800 border-rose-200'
                  : 'bg-gray-100 text-gray-700 border-gray-200'
              }`}>
                Status: {
                  documentPolling.data?.processing_status === 'diterima'
                    ? 'Dalam Antrean'
                    : documentPolling.data?.processing_status === 'diproses'
                    ? 'Sedang Diproses'
                    : documentPolling.data?.processing_status === 'terindeks' || documentPolling.data?.processing_status === 'perlu_koreksi'
                    ? 'Ekstraksi Selesai'
                    : documentPolling.data?.processing_status === 'gagal' || documentPolling.data?.processing_status === 'ditolak'
                    ? 'Gagal'
                    : 'Memuat...'
                }
              </span>
            )}
          </div>

          {/* Progress Bar Upload Aktual (Aktif hanya selama fase upload HTTP) */}
          {isUploading && (
            <div className="space-y-1.5 p-3 rounded-lg bg-red-50/40 border border-red-100">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-gray-700">Kemajuan Unggah Berkas</span>
                <span className="font-mono text-red-700 font-bold">
                  {uploadProgress?.percent !== null && uploadProgress?.percent !== undefined
                    ? `${uploadProgress.percent}%`
                    : 'Mengirim aliran berkas...'}
                </span>
              </div>
              <div className="w-full h-2 bg-gray-200 rounded-full overflow-hidden relative">
                {uploadProgress?.percent !== null && uploadProgress?.percent !== undefined ? (
                  <div
                    style={{ width: `${uploadProgress.percent}%` }}
                    className="h-full bg-red-700 rounded-full transition-all duration-150"
                  />
                ) : (
                  <div className="h-full bg-red-700 rounded-full animate-pulse w-full" />
                )}
              </div>
              <div className="flex items-center justify-between text-[11px] text-gray-500">
                <span>
                  {uploadProgress
                    ? `${(uploadProgress.loaded / (1024 * 1024)).toFixed(2)} MB terkirim ${
                        uploadProgress.total > 0 ? `dari ${(uploadProgress.total / (1024 * 1024)).toFixed(2)} MB` : ''
                      }`
                    : 'Menghubungkan ke peladen...'}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    isExplicitCancelRef.current = true;
                    if (uploadAbortControllerRef.current) {
                      uploadAbortControllerRef.current.abort();
                      uploadAbortControllerRef.current = null;
                    }
                    setIsUploading(false);
                    setUploadProgress(null);
                  }}
                  className="text-red-700 hover:text-red-900 font-semibold cursor-pointer underline text-[11px]"
                >
                  Batalkan Unggah
                </button>
              </div>
            </div>
          )}

          {/* Stepper Status Progress Tiga Tahap */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            {/* Tahap 1: Unggah PDF */}
            <div className={`p-3 rounded-lg border flex items-center gap-2.5 ${
              uploadedDocumentId
                ? 'border-emerald-200 bg-emerald-50/50 text-emerald-800'
                : isUploading
                ? 'border-red-200 bg-red-50/40 text-red-800 font-semibold'
                : 'border-gray-200 bg-gray-50 text-gray-400'
            }`}>
              <CheckCircle2 size={16} className={uploadedDocumentId ? 'text-emerald-600' : isUploading ? 'text-red-700 animate-pulse' : 'text-gray-400'} />
              <div>
                <span className="block font-semibold">1. Unggah PDF</span>
                <span className="text-[11px] opacity-80 block">
                  {uploadedDocumentId ? 'Berkas berhasil disimpan' : isUploading ? 'Sedang mengirim berkas...' : 'Menunggu berkas'}
                </span>
              </div>
            </div>

            {/* Tahap 2: Ekstraksi Naskah Backend */}
            <div className={`p-3 rounded-lg border flex items-center gap-2.5 ${
              documentPolling.data?.processing_status === 'terindeks' || documentPolling.data?.processing_status === 'perlu_koreksi'
                ? 'border-emerald-200 bg-emerald-50/50 text-emerald-800'
                : documentPolling.data?.processing_status === 'gagal' || documentPolling.data?.processing_status === 'ditolak'
                ? 'border-rose-200 bg-rose-50/50 text-rose-800'
                : documentPolling.data?.processing_status === 'diproses'
                ? 'border-amber-200 bg-amber-50/40 text-amber-900 font-semibold'
                : uploadedDocumentId && isPollingActive
                ? 'border-blue-200 bg-blue-50/30 text-blue-800'
                : 'border-gray-200 bg-gray-50 text-gray-400'
            }`}>
              {documentPolling.data?.processing_status === 'terindeks' || documentPolling.data?.processing_status === 'perlu_koreksi' ? (
                <CheckCircle2 size={16} className="text-emerald-600 shrink-0" />
              ) : documentPolling.data?.processing_status === 'gagal' || documentPolling.data?.processing_status === 'ditolak' ? (
                <AlertCircle size={16} className="text-rose-600 shrink-0" />
              ) : documentPolling.data?.processing_status === 'diproses' ? (
                <Clock size={16} className="text-amber-700 animate-spin shrink-0" />
              ) : (
                <Clock size={16} className={uploadedDocumentId ? 'text-blue-600 shrink-0' : 'text-gray-400 shrink-0'} />
              )}
              <div>
                <span className="block font-semibold">2. Ekstraksi Naskah</span>
                <span className="text-[11px] opacity-80 block">
                  {documentPolling.data?.processing_status === 'terindeks' || documentPolling.data?.processing_status === 'perlu_koreksi'
                    ? 'Ekstraksi naskah selesai'
                    : documentPolling.data?.processing_status === 'gagal' || documentPolling.data?.processing_status === 'ditolak'
                    ? 'Ekstraksi gagal di peladen'
                    : documentPolling.data?.processing_status === 'diproses'
                    ? 'Worker sedang mengekstrak...'
                    : uploadedDocumentId
                    ? 'Menunggu antrean ekstraksi...'
                    : 'Menunggu unggahan'}
                </span>
              </div>
            </div>

            {/* Tahap 3: Kesiapan Analisis ML */}
            <div className={`p-3 rounded-lg border flex items-center gap-2.5 ${
              documentPolling.data && isDocumentReadyForAnalysis(documentPolling.data)
                ? 'border-emerald-200 bg-emerald-50/50 text-emerald-800'
                : 'border-gray-200 bg-gray-50 text-gray-400'
            }`}>
              <Sparkles size={16} className={
                documentPolling.data && isDocumentReadyForAnalysis(documentPolling.data)
                  ? 'text-emerald-600 shrink-0'
                  : 'text-gray-400 shrink-0'
              } />
              <div>
                <span className="block font-semibold">3. Kesiapan Analisis</span>
                <span className="text-[11px] opacity-80 block">
                  {documentPolling.data && isDocumentReadyForAnalysis(documentPolling.data)
                    ? 'Siap membuka workspace'
                    : 'Menunggu ekstraksi pasal'}
                </span>
              </div>
            </div>
          </div>

          {/* Opsi Mulai Dokumen Baru saat Polling Berlangsung */}
          <div className="flex justify-end pt-1">
            <button
              type="button"
              onClick={handleBackToState1}
              className="text-xs font-semibold text-gray-500 hover:text-red-700 underline cursor-pointer"
            >
              Batalkan dan Mulai Analisis Dokumen Baru
            </button>
          </div>

          {/* Detail Ekstraksi Terkini Berdasarkan processing_status Backend (Live Region role="status") */}
          {documentPolling.data && isPollingActive && (
            <div
              role="status"
              aria-live="polite"
              className="p-3 bg-gray-50 border border-gray-100 rounded-lg text-xs text-gray-600 flex flex-wrap items-center justify-between gap-2"
            >
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-red-700 animate-pulse" />
                <span>
                  {documentPolling.data.processing_status === 'diterima' && (
                    <span>Naskah tersimpan di peladen (status: diterima). Menunggu giliran worker ekstraksi...</span>
                  )}
                  {documentPolling.data.processing_status === 'diproses' && (
                    <span>Peladen sedang memproses ekstraksi teks, pasal, dan OCR...</span>
                  )}
                  {(documentPolling.data.processing_status === 'terindeks' || documentPolling.data.processing_status === 'perlu_koreksi') && (
                    <span>
                      Ekstraksi tuntas: <strong>
                        {documentPolling.data.articles?.length || 0}{' '}
                        {documentPolling.data.articles?.length &&
                        documentPolling.data.articles.every((a) =>
                          /^(?:DIKTUM\s+)?KE[A-Za-z0-9]+/i.test(a.article_number.trim())
                        )
                          ? 'diktum'
                          : 'pasal'}
                      </strong> terdeteksi •
                      Teks lengkap: <strong>{documentPolling.data.full_text_length || 0} karakter</strong>
                    </span>
                  )}
                </span>
              </div>
              <span className="font-mono text-[11px] text-gray-500">
                Memperbarui status setiap 2 detik...
              </span>
            </div>
          )}

          {peringatanUnggah?.kode && uploadedDocumentId && !isUploading && (
            <PeringatanIsiAlert
              kode={peringatanUnggah.kode}
              pesan={peringatanUnggah.pesan}
              konteks="hasil"
              testId="analisa-hasil-peringatan"
            />
          )}

          {/* Status Kegagalan Terminal */}
          {documentPolling.data && isDocumentProcessingFailed(documentPolling.data) && (
            <ErrorState
              title="Berkas tidak dapat diproses"
              message="Dokumen tidak berhasil diekstraksi oleh sistem. Pastikan berkas yang diunggah merupakan dokumen peraturan dalam format PDF yang utuh, tidak terkunci kata sandi, dan memiliki teks yang dapat dibaca. Periksa kembali file yang dipilih, lalu unggah ulang dokumen PDF peraturan yang sesuai."
              retryText="Unggah Berkas Baru"
              onRetry={() => {
                clearStoredAnalisaWorkspace();
                setIsPollingActive(false);
                setSelectedFile(null);
                setUploadedDocumentId(null);
                setTitle('');
                setRegulationNumber('');
                setExtractionNote(null);
                setUploadError(null);
                if (fileInputRef.current) {
                  fileInputRef.current.value = '';
                }
              }}
            />
          )}

          {/* Galat pemeriksaan status: kartu tidak boleh menghilang diam-diam */}
          {pollingError && uploadedDocumentId && !isPollingActive && (
            <ErrorState
              title="Status Dokumen Tidak Dapat Diperiksa"
              message={`Koneksi ke peladen terputus saat memeriksa dokumen #${uploadedDocumentId} (${pollingError}). Dokumen mungkin tetap diproses di peladen.`}
              retryText="Coba Lagi"
              onRetry={() => {
                setPollingError(null);
                setIsPollingActive(true);
              }}
            />
          )}

          {/* Timeout Alert & Tombol Lanjut Paksa */}
          {pollingTimeoutOccurred && uploadedDocumentId && (
            <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-900 space-y-2">
              <div className="flex items-center gap-2 font-bold">
                <AlertCircle size={16} className="text-amber-700" />
                <span>Pemrosesan masih berjalan dan lebih lama dari biasanya (lebih dari 2 menit).</span>
              </div>
              <p className="leading-relaxed">
                Dokumen telah tersimpan dengan aman dengan ID <strong>#{uploadedDocumentId}</strong>.
                Anda dapat mencoba langsung membuka ruang kerja analisis regulasi atau membatalkan proses.
              </p>
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => handleOpenWorkspace(uploadedDocumentId)}
                  className="px-3.5 py-1.5 bg-red-700 hover:bg-red-800 text-white rounded-md text-xs font-semibold cursor-pointer"
                >
                  Buka Ruang Kerja Analisis Sekarang
                </button>
                <button
                  type="button"
                  onClick={() => {
                    documentPolling.stop();
                    setIsPollingActive(false);
                    setPollingTimeoutOccurred(false);
                    setPollingError(null);
                  }}
                  className="px-3.5 py-1.5 bg-white border border-gray-300 hover:bg-gray-50 text-gray-700 rounded-md text-xs font-semibold cursor-pointer"
                >
                  Batal
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* 4. FORMULIR UTAMA: UNGGAH DRAFT PERATURAN UNTUK DIANALISIS */}
      <form onSubmit={handleSubmitUpload} className="space-y-6">
        <div className="bg-white rounded-xl border border-gray-200 p-6 shadow-2xs space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pb-3 border-b border-gray-100">
            <h2 className="text-base font-semibold text-gray-900 tracking-tight">
              Unggah Draft Peraturan untuk Dianalisis
            </h2>
          </div>

          {/* Dropzone File */}
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileInputChange}
            className="hidden"
          />

          {!selectedFile ? (
            <div
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              onClick={() => fileInputRef.current?.click()}
              className={`border-2 border-dashed rounded-xl p-8 text-center transition cursor-pointer flex flex-col items-center justify-center space-y-3.5 ${
                isDragging
                  ? 'border-red-600 bg-red-50/60 ring-2 ring-red-400/40'
                  : 'border-red-200/90 bg-red-50/15 hover:border-red-400 hover:bg-red-50/30 shadow-2xs'
              }`}
            >
              <div className="w-13 h-13 rounded-full bg-red-100 text-red-700 flex items-center justify-center shadow-2xs">
                <UploadCloud size={26} />
              </div>
              <div className="space-y-1">
                <p className="text-xs font-bold text-gray-800">
                  Tarik dan lepaskan berkas PDF draf regulasi ke sini, atau{' '}
                  <span className="text-red-700 underline font-semibold hover:text-red-800">pilih dari komputer</span>
                </p>
                <p className="text-[11px] text-gray-500">
                  Format wajib: Dokumen PDF (.pdf) • Batas maksimum ukuran: {maxUploadMb} MB
                </p>
              </div>
            </div>
          ) : (
            <div className="p-4 rounded-xl border border-red-200 bg-red-50/25 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-2xs">
              <div className="flex items-center gap-3.5 min-w-0">
                <div className="w-11 h-11 rounded-lg bg-red-100 text-red-700 flex items-center justify-center shrink-0 border border-red-200/80 shadow-2xs">
                  <FileText size={22} />
                </div>
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-xs font-bold text-gray-900 truncate max-w-[280px] sm:max-w-md" title={selectedFile.name}>
                      {selectedFile.name}
                    </p>
                    <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200 shrink-0">
                      PDF Siap
                    </span>
                  </div>
                  <p className="text-[11px] text-gray-500 mt-0.5">
                    {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB • Berkas PDF Terverifikasi
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0 self-end sm:self-auto">
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-xs font-semibold text-gray-700 transition cursor-pointer shadow-2xs"
                  title="Pilih berkas PDF lain"
                >
                  <RotateCcw size={13} className="text-gray-500" />
                  <span>Ganti Berkas</span>
                </button>
                <button
                  type="button"
                  onClick={handleRemoveFile}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-red-200 bg-red-50/60 hover:bg-red-100/80 text-xs font-semibold text-red-700 transition cursor-pointer shadow-2xs"
                  title="Hapus berkas ini"
                >
                  <Trash2 size={13} className="text-red-700" />
                  <span>Hapus</span>
                </button>
              </div>
            </div>
          )}

          {/* Error Message Box (role="alert" dan auto-scroll, terstruktur Judul + Deskripsi + Solusi) */}
          {uploadError && (
            <div
              ref={uploadErrorAlertRef}
              role="alert"
              className="p-4 bg-red-50 border border-red-200 rounded-xl text-xs text-red-900 flex items-start justify-between gap-3 animate-in fade-in"
            >
              <div className="flex items-start gap-3">
                <AlertCircle size={18} className="shrink-0 mt-0.5 text-red-600" />
                <div className="space-y-1">
                  <h4 className="font-bold text-red-900">{uploadError.judul}</h4>
                  <p className="text-red-800 leading-relaxed">{uploadError.deskripsi}</p>
                  <p className="text-red-700 leading-relaxed">
                    <span className="font-semibold">Solusi: </span>
                    {uploadError.solusi}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setUploadError(null)}
                className="text-red-500 hover:text-red-700 p-1 rounded-md hover:bg-red-100/70 transition cursor-pointer shrink-0"
                aria-label="Tutup pesan galat"
                title="Tutup"
              >
                <X size={15} />
              </button>
            </div>
          )}

          {/* Form Kolom Metadata Draf */}
          {(() => {
            const hasSelectedFile = Boolean(selectedFile);
            const titleBadge = getMetadataFieldBadgeInfo(
              'title',
              autoExtractedFields,
              manualEditedFields,
              hasSelectedFile
            );
            const regNumBadge = getMetadataFieldBadgeInfo(
              'regulation_number',
              autoExtractedFields,
              manualEditedFields,
              hasSelectedFile
            );
            const regTypeBadge = getMetadataFieldBadgeInfo(
              'regulation_type',
              autoExtractedFields,
              manualEditedFields,
              hasSelectedFile
            );
            const bidangBadge = getMetadataFieldBadgeInfo(
              'bidang',
              autoExtractedFields,
              manualEditedFields,
              hasSelectedFile
            );
            const releaseDateBadge = getMetadataFieldBadgeInfo(
              'release_date',
              autoExtractedFields,
              manualEditedFields,
              hasSelectedFile
            );
            const hasKnownRegType =
              regulationType === '' ||
              regulationType === 'Lainnya' ||
              REGULATION_TYPE_OPTIONS.some((opt) => opt.value === regulationType);

            return (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1 items-start">
                {/* Indikator Status Ekstraksi Metadata Otomatis */}
                {isExtractingMetadata && (
                  <div
                    role="status"
                    data-testid="analisa-extraction-loading"
                    className="md:col-span-2 p-3 bg-blue-50/70 border border-blue-200 rounded-xl flex items-center gap-2.5 text-xs text-blue-800 animate-in fade-in duration-200"
                  >
                    <Loader2 size={16} className="animate-spin text-blue-600 shrink-0" />
                    <span className="font-medium">
                      Sedang membaca naskah PDF dan mengekstrak metadata dokumen secara otomatis...
                    </span>
                  </div>
                )}

                {!isExtractingMetadata && extractionNote && (
                  <div
                    role={extractionNote.type === 'error' ? 'alert' : 'status'}
                    data-testid="analisa-extraction-banner"
                    data-status={extractionNote.type}
                    className={`md:col-span-2 p-3 rounded-xl flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 text-xs border animate-in fade-in duration-200 ${
                      extractionNote.type === 'success'
                        ? 'bg-emerald-50/70 border-emerald-200 text-emerald-900'
                        : extractionNote.type === 'partial'
                        ? 'bg-amber-50/70 border-amber-200 text-amber-900'
                        : extractionNote.type === 'error'
                        ? 'bg-red-50 border-red-200 text-red-900'
                        : 'bg-gray-50 border-gray-200 text-gray-800'
                    }`}
                  >
                    <div className="flex items-start gap-2.5 min-w-0">
                      {extractionNote.type === 'success' ? (
                        <CheckCircle2 size={16} className="text-emerald-600 shrink-0 mt-0.5" />
                      ) : extractionNote.type === 'partial' ? (
                        <AlertTriangle size={16} className="text-amber-600 shrink-0 mt-0.5" />
                      ) : extractionNote.type === 'error' ? (
                        <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
                      ) : (
                        <Info size={16} className="text-gray-500 shrink-0 mt-0.5" />
                      )}
                      <div className="space-y-0.5 min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold">
                            {extractionNote.type === 'success'
                              ? 'Ekstraksi Metadata Berhasil'
                              : extractionNote.type === 'partial'
                              ? 'Metadata Terdeteksi Sebagian'
                              : extractionNote.type === 'error'
                              ? 'Ekstraksi Metadata Gagal'
                              : 'Metadata Belum Teridentifikasi'}
                          </span>
                          {detectedYear !== null && (
                            <span
                              data-testid="analisa-detected-year-badge"
                              className="inline-flex items-center px-1.5 py-0.5 rounded bg-white/80 border border-current/20 text-[10px] font-semibold"
                            >
                              Tahun terdeteksi: {detectedYear}
                            </span>
                          )}
                        </div>
                        <span className="text-[11px] leading-relaxed block">
                          {extractionNote.text}
                        </span>
                      </div>
                    </div>
                    {selectedFile && (
                      <button
                        id="btn-reextract-analisa-metadata"
                        type="button"
                        onClick={() => void runMetadataExtraction(selectedFile, true)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-current/20 bg-white/85 hover:bg-white text-[11px] font-semibold shrink-0 self-start sm:self-auto cursor-pointer transition"
                      >
                        <RotateCcw size={12} />
                        <span>Ekstrak Ulang</span>
                      </button>
                    )}
                  </div>
                )}

                {!isExtractingMetadata && selectedFile && peringatanIsi && (
                  <PeringatanIsiAlert
                    kode={peringatanIsi}
                    konteks="pratinjau"
                    className="md:col-span-2"
                    testId="analisa-peringatan-isi"
                  />
                )}

                {/* Judul Draf */}
                <div className="md:col-span-2">
                  <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5">
                    <label htmlFor="input-analisa-title" className="block text-xs font-bold text-gray-700">
                      Judul Draf Regulasi <span className="text-red-600">*</span>
                    </label>
                    {titleBadge && (
                      <span
                        data-testid="badge-analisa-title"
                        className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${titleBadge.className}`}
                      >
                        {titleBadge.label}
                      </span>
                    )}
                  </div>
                  <input
                    id="input-analisa-title"
                    type="text"
                    value={title}
                    onChange={(e) => handleManualFieldChange('title', setTitle, e.target.value)}
                    placeholder="Contoh: Ketahanan dan Keamanan Siber bagi Bank Umum"
                    className="block w-full h-9 px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-red-700 focus:ring-1 focus:ring-red-700 transition"
                    required
                  />
                </div>

                {/* Nomor Regulasi */}
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5">
                    <label htmlFor="input-analisa-reg-num" className="block text-xs font-bold text-gray-700">
                      Nomor / Kode Draf Regulasi (Opsional)
                    </label>
                    {regNumBadge && (
                      <span
                        data-testid="badge-analisa-regulation-number"
                        className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${regNumBadge.className}`}
                      >
                        {regNumBadge.label}
                      </span>
                    )}
                  </div>
                  <input
                    id="input-analisa-reg-num"
                    type="text"
                    value={regulationNumber}
                    onChange={(e) =>
                      handleManualFieldChange('regulation_number', setRegulationNumber, e.target.value)
                    }
                    placeholder="Contoh: RPOJK-Siber-2024 (kosongkan jika belum ada)"
                    className="block w-full h-9 px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-red-700 focus:ring-1 focus:ring-red-700 transition"
                  />
                </div>

                {/* Jenis Regulasi */}
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5">
                    <label htmlFor="select-analisa-reg-type" className="block text-xs font-bold text-gray-700">
                      Jenis Regulasi
                    </label>
                    {regTypeBadge && (
                      <span
                        data-testid="badge-analisa-regulation-type"
                        className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${regTypeBadge.className}`}
                      >
                        {regTypeBadge.label}
                      </span>
                    )}
                  </div>
                  <select
                    id="select-analisa-reg-type"
                    value={regulationType}
                    onChange={(e) =>
                      handleManualFieldChange('regulation_type', setRegulationType, e.target.value)
                    }
                    className="block w-full h-9 px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-red-700 focus:ring-1 focus:ring-red-700 transition text-gray-800"
                  >
                    <option value="">-- Pilih / Belum Teridentifikasi --</option>
                    {REGULATION_TYPE_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                    <option value="Lainnya">Lainnya</option>
                    {!hasKnownRegType && (
                      <option value={regulationType}>{regulationType}</option>
                    )}
                  </select>
                </div>

                {/* Bidang / Sektor */}
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5">
                    <label htmlFor="select-analisa-bidang" className="block text-xs font-bold text-gray-700">
                      Sektor / Bidang Regulasi (Opsional)
                    </label>
                    {bidangBadge && (
                      <span
                        data-testid="badge-analisa-bidang"
                        className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${bidangBadge.className}`}
                      >
                        {bidangBadge.label}
                      </span>
                    )}
                  </div>
                  <select
                    id="select-analisa-bidang"
                    value={bidang}
                    onChange={(e) => handleManualFieldChange('bidang', setBidang, e.target.value)}
                    className="block w-full h-9 px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-red-700 focus:ring-1 focus:ring-red-700 transition text-gray-800"
                  >
                    <BidangOptions nilai={bidang} placeholder="-- Pilih Sektor / Bidang Regulasi (Opsional) --" />
                  </select>
                </div>

                {/* Tanggal Rilis / Draf */}
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1.5">
                    <label htmlFor="input-analisa-release-date" className="block text-xs font-bold text-gray-700">
                      Tanggal Kajian / Draf
                    </label>
                    {releaseDateBadge && (
                      <span
                        data-testid="badge-analisa-release-date"
                        className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${releaseDateBadge.className}`}
                      >
                        {releaseDateBadge.label}
                      </span>
                    )}
                  </div>
                  <input
                    id="input-analisa-release-date"
                    type="date"
                    value={releaseDate}
                    onChange={(e) =>
                      handleManualFieldChange('release_date', setReleaseDate, e.target.value)
                    }
                    className="block w-full h-9 px-3 py-2 text-xs bg-white border border-gray-200 rounded-lg focus:outline-none focus:border-red-700 focus:ring-1 focus:ring-red-700 transition text-gray-800"
                  />
                  {hasSelectedFile && detectedYear !== null && !releaseDate && (
                    <p className="mt-1 text-[11px] text-gray-500">
                      Tahun regulasi {detectedYear} terdeteksi; tanggal terbit spesifik tidak tertera di naskah.
                    </p>
                  )}
                </div>
              </div>
            );
          })()}
        </div>

        {/* Tombol Aksi Mulai Analisis */}
        {peringatanIsi === 'bukan_dokumen_regulasi' && selectedFile && !isExtractingMetadata && (
          <div
            role="alert"
            data-testid="analisa-peringatan-isi-sebelum-unggah"
            className="mt-2 p-3 bg-amber-50 border border-amber-200 rounded-xl flex items-center text-amber-800 text-xs font-medium"
          >
            <AlertTriangle size={16} className="text-amber-600 mr-2.5 shrink-0" />
            <span>
              <strong>Perhatian:</strong> Berkas ini terdeteksi bukan dokumen peraturan dan kemungkinan besar akan ditolak saat diunggah.
            </span>
          </div>
        )}
        <div className="pt-2 flex items-center justify-end">
          <button
            id="btn-submit-analisa-draft"
            type="submit"
            disabled={!selectedFile || isExtractingMetadata || isUploading || isPollingActive}
            className={`inline-flex items-center gap-2 px-6 py-2.5 rounded-lg text-xs font-semibold shadow-xs transition ${
              selectedFile && !isExtractingMetadata && !isUploading && !isPollingActive
                ? 'bg-red-700 hover:bg-red-800 text-white cursor-pointer'
                : 'bg-gray-200 text-gray-500 cursor-not-allowed'
            }`}
          >
            {isUploading ? (
              <>
                <Loader2 size={14} className="animate-spin text-gray-500" />
                <span>Mengunggah Berkas...</span>
              </>
            ) : isExtractingMetadata ? (
              <>
                <Loader2 size={14} className="animate-spin text-gray-500" />
                <span>Mengekstrak Metadata...</span>
              </>
            ) : isPollingActive ? (
              <>
                <Loader2 size={14} className="animate-spin text-gray-500" />
                <span>Memproses Ekstraksi...</span>
              </>
            ) : (
              <>
                <span>Mulai Analisis Regulasi</span>
                <ArrowRight size={14} />
              </>
            )}
          </button>
        </div>
      </form>

      {/* Riwayat Draft Regulasi (Langkah 21 / US-10) */}
      <AnalysisHistory
        onOpenWorkspace={(id, stage) => handleOpenWorkspace(id, 'deterministik', stage)}
      />
    </div>
  );
}
