import { useState, useEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import AppBreadcrumb from '../../components/common/AppBreadcrumb';
import { 
  UploadCloud, 
  FileText, 
  CheckCircle, 
  CheckCircle2, 
  AlertTriangle,
  AlertCircle,
  ArrowRight,
  ArrowLeft, 
  Loader2, 
  RotateCcw,
  X, 
  Info,
  ExternalLink,
  BookOpen,
  FileCode
} from 'lucide-react';
import { 
  uploadManualPdf, 
  checkDuplicate, 
  calculateFileHash,
  getCategories,
  type CategoryDetailResponse,
  type IngestUploadResponse,
  type IngestItemDetailResponse,
  type NamingSampleInput
} from '../../lib/ingestApi';
import { isApiConfigured, ApiError } from '../../lib/api';
import { labelAlasanGagal } from '../../lib/labelStatus';
import {
  extractMetadataFromPdf,
  periksaHeaderPdf,
  deteksiGalatValidasiEkstraksiMetadata,
  pesanErrorDariKodeBerkas,
  type PesanErrorUnggah,
  pesanGalatEkstraksiMetadata,
  normalizeExtractedMetadata,
  REGULATION_TYPE_OPTIONS,
  getMetadataFieldBadgeInfo,
  type MetadataAutoFieldKey,
  type MetadataExtractionStatus,
} from '../../lib/analisaApi';
import {
  getAppKonfigurasi,
  resolveMaxUploadMb,
  formatUploadLimitErrorMessage,
  type KonfigurasiResponse,
} from '../../lib/configApi';
import { PeringatanIsiAlert } from '../../components/PeringatanIsiAlert';
import { BidangOptions } from '../../components/BidangOptions';
import NamingFormatPicker from './components/NamingFormatPicker';
import ManualUploadJobHistory from './components/ManualUploadJobHistory';

/**
 * Berkas yang ditolak sebelum diunggah. Pesannya diambil dari katalog yang sama dengan halaman
 * Analisa (judul, deskripsi, solusi) agar bahasanya seragam dan selalu menyertakan solusi (temuan UAT 1.14).
 */
interface BerkasDitolak extends PesanErrorUnggah {
  nama: string;
}

function berkasDitolak(nama: string, kode: string, maxUploadMb: number, deskripsi?: string): BerkasDitolak {
  const pesan = pesanErrorDariKodeBerkas(kode, maxUploadMb) ?? {
    judul: 'Berkas tidak dapat diproses',
    deskripsi: 'Berkas tidak dapat dibaca sebagai dokumen PDF.',
    solusi: 'Periksa kembali file yang dipilih, lalu unggah ulang dokumen PDF peraturan yang sesuai.',
  };
  return { nama, ...pesan, deskripsi: deskripsi ?? pesan.deskripsi };
}

interface QueuedFileItem {
  id: string;
  file: File;
  name: string;
  size: number;
  sizeFormatted: string;
  hash: string | null;
  preCheckStatus: 'idle' | 'checking' | 'new' | 'duplicate' | 'unchecked';
  preCheckMessage?: string;
  existingDocumentId?: number | null;
  existingRegulationNumber?: string | null;
  // Execution status
  uploadStatus?: 'pending' | 'uploading' | 'success' | 'duplicate' | 'failed';
  uploadResult?: IngestItemDetailResponse;
  uploadError?: string;
}

// Duplikat unggahan KB bisa cocok dengan dokumen KB atau dengan Draft Analisa (backend #286: duplikat_peran).
// Satu berkas hanya boleh ada sekali di sistem, jadi berkas yang sama dengan draf memang ditolak masuk KB.
function duplikatDraf(r?: IngestItemDetailResponse): boolean {
  return r?.duplikat_peran === 'draft_kajian';
}

/** Keterangan baris duplikat: pesan backend bila ada tindakan khusus (draf / dokumen nonaktif), selain itu teks awam */
function keteranganDuplikat(r?: IngestItemDetailResponse): string {
  const pesan = r?.message?.trim();
  if (pesan && (duplikatDraf(r) || r?.duplikat_aktif === false)) return pesan;
  // Duplikat dokumen KB aktif: pesan backend masih menyebut hash/ukuran byte, jadi pakai teks awam
  const id = r?.duplicate_of_document_id;
  const nomor = r?.regulation_number?.trim();
  return `Berkas ini sudah ada di Knowledge Base sebagai dokumen #${id ?? 'terdaftar'}${nomor ? ` (${nomor})` : ''}.`;
}

export default function UploadTab() {
  // Step: 1 = Form & File Configuration, 2 = Uploading / Results
  const [uploadStep, setUploadStep] = useState<1 | 2>(1);
  const [isDragging, setIsDragging] = useState(false);
  const [queuedFiles, setQueuedFiles] = useState<QueuedFileItem[]>([]);
  const [clientErrors, setClientErrors] = useState<BerkasDitolak[]>([]);

  // Peran Dokumen: Wajib dipilih sebelum unggah, TANPA nilai awal
  const [documentRole, setDocumentRole] = useState<'corpus_eksisting' | 'draft_kajian' | null>(null);

  // Parameter Tambahan & Ekstraksi Metadata Otomatis
  const [accessClassification] = useState<'publik' | 'non_publik'>('publik');
  const [isExtractingMetadata, setIsExtractingMetadata] = useState(false);
  const [extractionStatus, setExtractionStatus] = useState<MetadataExtractionStatus | null>(null);
  const [extractionMessage, setExtractionMessage] = useState<string | null>(null);
  // Peringatan isi dari pratinjau /extract-metadata (KONTRAK §6.1); tidak memblokir unggah
  const [peringatanIsi, setPeringatanIsi] = useState<string | null>(null);
  const [autoExtractedFields, setAutoExtractedFields] = useState<Set<MetadataAutoFieldKey>>(
    () => new Set()
  );
  const [manualEditedFields, setManualEditedFields] = useState<Set<MetadataAutoFieldKey>>(
    () => new Set()
  );
  const [categoryId, setCategoryId] = useState<string>('');
  const [categories, setCategories] = useState<CategoryDetailResponse[]>([]);
  const [namingFormat, setNamingFormat] = useState<string[]>(['jenis', 'nomor', 'tahun']);
  const [namingSeparator, setNamingSeparator] = useState<string>('-');

  // Metadata Form (Hanya untuk 1 berkas)
  const [metaTitle, setMetaTitle] = useState('');
  const [metaRegulationNumber, setMetaRegulationNumber] = useState('');
  const [metaRegulationType, setMetaRegulationType] = useState('');
  const [metaBidang, setMetaBidang] = useState('');
  const [metaReleaseDate, setMetaReleaseDate] = useState('');
  const [metaDetectedYear, setMetaDetectedYear] = useState<number | null>(null);

  // Konfigurasi Aplikasi (Batas unggah dinamis dari backend, fallback 25 MB)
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

  // Upload Execution State
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [completedCount, setCompletedCount] = useState(0);
  const [historyRefreshTrigger, setHistoryRefreshTrigger] = useState(0);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const queuedFilesRef = useRef<QueuedFileItem[]>([]);
  const fileIdCounterRef = useRef<number>(0);
  const extractAbortControllerRef = useRef<AbortController | null>(null);
  const extractRequestSeqRef = useRef<number>(0);
  const activeSingleFileIdRef = useRef<string | null>(null);
  const manualEditedFieldsRef = useRef<Set<MetadataAutoFieldKey>>(new Set());
  const isSubmittingUploadRef = useRef<boolean>(false);

  useEffect(() => {
    queuedFilesRef.current = queuedFiles;
  }, [queuedFiles]);

  useEffect(() => {
    return () => {
      extractAbortControllerRef.current?.abort();
    };
  }, []);

  // Load Categories from Backend
  useEffect(() => {
    let mounted = true;
    if (isApiConfigured) {
      getCategories()
        .then((cats) => {
          if (mounted && cats) setCategories(cats);
        })
        .catch((err) => {
          console.warn('Gagal memuat kategori:', err);
        });
    }
    return () => {
      mounted = false;
    };
  }, []);

  // Pre-check duplicate for added files
  const runPreCheck = async (item: QueuedFileItem) => {
    // If not in secure context / crypto.subtle not available
    const isCryptoAvailable = typeof window !== 'undefined' && Boolean(window.crypto?.subtle);
    if (!isCryptoAvailable) {
      setQueuedFiles((prev) =>
        prev.map((f) =>
          f.id === item.id
            ? { ...f, preCheckStatus: 'unchecked', preCheckMessage: 'akan dicek saat unggah' }
            : f
        )
      );
      return;
    }

    setQueuedFiles((prev) =>
      prev.map((f) =>
        f.id === item.id ? { ...f, preCheckStatus: 'checking' } : f
      )
    );

    try {
      const hash = await calculateFileHash(item.file);
      if (!hash) {
        setQueuedFiles((prev) =>
          prev.map((f) =>
            f.id === item.id
              ? { ...f, hash: null, preCheckStatus: 'unchecked', preCheckMessage: 'akan dicek saat unggah' }
              : f
          )
        );
        return;
      }

      if (!isApiConfigured) {
        // Mode contoh (Mock)
        setQueuedFiles((prev) =>
          prev.map((f) =>
            f.id === item.id
              ? {
                  ...f,
                  hash,
                  preCheckStatus: item.name.toLowerCase().includes('duplikat') ? 'duplicate' : 'new',
                  existingDocumentId: item.name.toLowerCase().includes('duplikat') ? 101 : null,
                  preCheckMessage: item.name.toLowerCase().includes('duplikat')
                    ? 'Duplikat dari dokumen #101'
                    : 'Dokumen baru',
                }
              : f
          )
        );
        return;
      }

      const checkRes = await checkDuplicate({ file_hash: hash, file_size: item.size });
      setQueuedFiles((prev) =>
        prev.map((f) => {
          if (f.id !== item.id) return f;
          if (checkRes.is_duplicate) {
            return {
              ...f,
              hash,
              preCheckStatus: 'duplicate',
              existingDocumentId: checkRes.existing_document_id,
              existingRegulationNumber: checkRes.regulation_number,
              preCheckMessage: `Duplikat dari dokumen #${checkRes.existing_document_id || 'terdaftar'}`,
            };
          }
          return {
            ...f,
            hash,
            preCheckStatus: 'new',
            preCheckMessage: 'Dokumen baru',
          };
        })
      );
    } catch (err) {
      console.warn('Pra-cek duplikasi gagal:', err);
      setQueuedFiles((prev) =>
        prev.map((f) =>
          f.id === item.id
            ? { ...f, preCheckStatus: 'unchecked', preCheckMessage: 'akan dicek saat unggah' }
            : f
        )
      );
    }
  };

  const abortActiveExtraction = () => {
    extractRequestSeqRef.current += 1;
    if (extractAbortControllerRef.current) {
      extractAbortControllerRef.current.abort();
      extractAbortControllerRef.current = null;
    }
    setIsExtractingMetadata(false);
  };

  const resetSingleFileMetadata = (clearManualEdits = true) => {
    setMetaTitle('');
    setMetaRegulationNumber('');
    setMetaRegulationType('');
    setMetaBidang('');
    setMetaReleaseDate('');
    setMetaDetectedYear(null);
    setExtractionStatus(null);
    setExtractionMessage(null);
    setPeringatanIsi(null);
    setAutoExtractedFields(new Set());
    if (clearManualEdits) {
      manualEditedFieldsRef.current = new Set();
      setManualEditedFields(new Set());
    }
  };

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

  const runMetadataExtraction = async (targetItem: QueuedFileItem, isRetry = false) => {
    abortActiveExtraction();
    activeSingleFileIdRef.current = targetItem.id;
    const seq = extractRequestSeqRef.current;

    if (!isRetry) {
      resetSingleFileMetadata(true);
    } else {
      setExtractionStatus(null);
      setExtractionMessage(null);
      setPeringatanIsi(null);
    }

    if (!isApiConfigured) {
      setExtractionStatus('empty');
      setExtractionMessage(
        'Mode contoh aktif tanpa peladen backend. Lengkapi kolom metadata di bawah secara manual bila diperlukan.'
      );
      return;
    }

    const controller = new AbortController();
    extractAbortControllerRef.current = controller;
    setIsExtractingMetadata(true);

    try {
      const extracted = await extractMetadataFromPdf(targetItem.file, controller.signal);
      if (
        controller.signal.aborted ||
        seq !== extractRequestSeqRef.current ||
        activeSingleFileIdRef.current !== targetItem.id
      ) {
        return;
      }

      const cleanBase = targetItem.name.replace(/\.[^/.]+$/, '').replace(/[_-]/g, ' ');
      const normalized = normalizeExtractedMetadata(extracted, cleanBase);
      const edited = manualEditedFieldsRef.current;
      const nextAutoFields = new Set<MetadataAutoFieldKey>();

      if (normalized.title && !edited.has('title')) {
        setMetaTitle(normalized.title);
        nextAutoFields.add('title');
      }
      if (normalized.regulationNumber && !edited.has('regulation_number')) {
        setMetaRegulationNumber(normalized.regulationNumber);
        nextAutoFields.add('regulation_number');
      }
      if (normalized.regulationType && !edited.has('regulation_type')) {
        setMetaRegulationType(normalized.regulationType);
        nextAutoFields.add('regulation_type');
      }
      if (normalized.bidang && !edited.has('bidang')) {
        setMetaBidang(normalized.bidang);
        nextAutoFields.add('bidang');
      }
      if (normalized.releaseDate && !edited.has('release_date')) {
        setMetaReleaseDate(normalized.releaseDate);
        nextAutoFields.add('release_date');
      }
      if (normalized.regulationYear !== null) {
        setMetaDetectedYear(normalized.regulationYear);
        nextAutoFields.add('regulation_year');
      } else {
        setMetaDetectedYear(null);
      }

      setAutoExtractedFields(nextAutoFields);
      setExtractionStatus(normalized.status);
      setPeringatanIsi(extracted.peringatan_isi?.trim() || null);

      if (normalized.status === 'success') {
        setExtractionMessage(
          'Metadata berhasil terdeteksi otomatis dari naskah PDF. Periksa dan koreksi bila diperlukan sebelum mengunggah.'
        );
      } else if (normalized.status === 'partial') {
        setExtractionMessage(
          'Sebagian metadata berhasil dideteksi dari naskah PDF. Lengkapi kolom lain yang belum teridentifikasi di bawah.'
        );
      } else {
        setExtractionMessage(
          'Tidak ada metadata terstruktur yang teridentifikasi dari naskah PDF. Silakan lengkapi kolom di bawah secara manual atau coba Ekstrak Ulang.'
        );
      }
    } catch (err: unknown) {
      if (
        controller.signal.aborted ||
        seq !== extractRequestSeqRef.current ||
        activeSingleFileIdRef.current !== targetItem.id
      ) {
        return;
      }
      if (err instanceof DOMException && err.name === 'AbortError') return;
      if (err instanceof Error && err.name === 'AbortError') return;

      const invalidFileErr = deteksiGalatValidasiEkstraksiMetadata(err, maxUploadMb);
      if (invalidFileErr) {
        setQueuedFiles((prev) => prev.filter((f) => f.id !== targetItem.id));
        activeSingleFileIdRef.current = null;
        resetSingleFileMetadata(true);
        setClientErrors((prev) => [...prev, { nama: targetItem.name, ...invalidFileErr }]);
        return;
      }

      setExtractionStatus('error');
      setExtractionMessage(pesanGalatEkstraksiMetadata(err));
    } finally {
      if (seq === extractRequestSeqRef.current) {
        setIsExtractingMetadata(false);
        if (extractAbortControllerRef.current === controller) {
          extractAbortControllerRef.current = null;
        }
      }
    }
  };

  // Handle files added via input or drag-drop
  const handleFilesAdded = async (rawFiles: File[]) => {
    const newErrors: BerkasDitolak[] = [];
    const validItems: QueuedFileItem[] = [];

    for (const file of rawFiles) {
      // Validasi Ekstensi PDF di sisi klien
      const isPdf = file.name.toLowerCase().endsWith('.pdf') || file.type === 'application/pdf';
      if (!isPdf) {
        newErrors.push(berkasDitolak(file.name, 'format_tidak_didukung', maxUploadMb));
        continue;
      }

      const sizeMB = (file.size / (1024 * 1024)).toFixed(1);
      const sizeStr =
        file.size > 1024 * 1024 ? `${sizeMB} MB` : `${Math.max(1, Math.round(file.size / 1024))} KB`;

      // Ditolak di sini, sebelum satu byte pun diunggah
      if (file.size > maxUploadBytes) {
        newErrors.push(
          berkasDitolak(
            file.name,
            'ukuran_melebihi_batas',
            maxUploadMb,
            `Ukuran berkas ${sizeStr}, melebihi batas ${maxUploadMb}MB per berkas.`
          )
        );
        continue;
      }

      // Berkas 0 byte tidak akan pernah lolos validasi backend (berkas_kosong).
      if (file.size === 0) {
        newErrors.push(berkasDitolak(file.name, 'berkas_kosong', maxUploadMb));
        continue;
      }

      // Validasi magic bytes %PDF-
      const headerValid = await periksaHeaderPdf(file);
      if (!headerValid) {
        newErrors.push(
          berkasDitolak(
            file.name,
            'pdf_rusak',
            maxUploadMb,
            'Nama berkas berakhiran .pdf, tetapi isinya bukan dokumen PDF atau berkasnya rusak.'
          )
        );
        continue;
      }

      fileIdCounterRef.current += 1;
      validItems.push({
        id: `file-${fileIdCounterRef.current}-${file.size}`,
        file,
        name: file.name,
        size: file.size,
        sizeFormatted: sizeStr,
        hash: null,
        preCheckStatus: 'idle',
      });
    }

    if (newErrors.length > 0) {
      setClientErrors((prev) => [...prev, ...newErrors]);
    }

    if (validItems.length > 0) {
      const nextQueue = [...queuedFilesRef.current, ...validItems];
      queuedFilesRef.current = nextQueue;
      setQueuedFiles(nextQueue);

      if (nextQueue.length === 1) {
        if (nextQueue[0].id !== activeSingleFileIdRef.current) {
          void runMetadataExtraction(nextQueue[0], false);
        }
      } else {
        abortActiveExtraction();
        activeSingleFileIdRef.current = null;
        resetSingleFileMetadata(true);
      }

      // Jalankan pra-cek duplikasi untuk berkas baru
      validItems.forEach((item) => void runPreCheck(item));
    }
  };

  const handleRemoveFile = (id: string) => {
    const nextQueue = queuedFilesRef.current.filter((f) => f.id !== id);
    queuedFilesRef.current = nextQueue;
    setQueuedFiles(nextQueue);

    if (nextQueue.length === 1) {
      if (nextQueue[0].id !== activeSingleFileIdRef.current) {
        void runMetadataExtraction(nextQueue[0], false);
      }
    } else {
      abortActiveExtraction();
      activeSingleFileIdRef.current = null;
      resetSingleFileMetadata(true);
    }
  };

  const handleClearAllFiles = () => {
    abortActiveExtraction();
    activeSingleFileIdRef.current = null;
    queuedFilesRef.current = [];
    setQueuedFiles([]);
    setClientErrors([]);
    resetSingleFileMetadata(true);
  };

  const handleLoadSampleFiles = () => {
    // Mode contoh / simulasi
    const dummyFiles = [
      new File(['%PDF-1.4 dummy 1'], 'POJK_No_12_POJK03_2024_Ketahanan_Siber.pdf', { type: 'application/pdf' }),
      new File(['%PDF-1.4 dummy 2'], 'SEOJK_No_08_SEOJK03_2024_Pedoman_AI.pdf', { type: 'application/pdf' }),
      new File(['%PDF-1.4 dummy 3'], 'POJK_No_03_POJK03_2024_Duplikat.pdf', { type: 'application/pdf' }),
    ];
    void handleFilesAdded(dummyFiles);
  };

  // Eksekusi Unggah Berkas: 1 request per berkas, paralel maksimal 2
  const handleStartUpload = async () => {
    if (
      queuedFiles.length === 0 ||
      !documentRole ||
      isExtractingMetadata ||
      isUploading ||
      isSubmittingUploadRef.current
    ) {
      return;
    }

    isSubmittingUploadRef.current = true;
    setIsUploading(true);
    setUploadStep(2);
    setCompletedCount(0);
    setUploadProgress(0);

    const totalFiles = queuedFiles.length;
    let finishedCount = 0;

    // Inisialisasi status upload
    setQueuedFiles((prev) =>
      prev.map((f) => ({
        ...f,
        uploadStatus: 'pending',
        uploadProgress: 0,
      }))
    );

    // Queue worker dengan concurrency maksimal 2
    const concurrency = 2;
    const itemsToUpload = [...queuedFiles];
    let currentIndex = 0;

    const processItem = async (item: QueuedFileItem) => {
      // Mark as uploading
      setQueuedFiles((prev) =>
        prev.map((f) => (f.id === item.id ? { ...f, uploadStatus: 'uploading' } : f))
      );

      if (!isApiConfigured) {
        // Mode contoh (Mock)
        await new Promise((r) => setTimeout(r, 800));
        const isDupe = item.name.toLowerCase().includes('duplikat');
        const mockDetail: IngestItemDetailResponse = {
          filename: item.name,
          status: isDupe ? 'duplicate' : 'success',
          document_id: isDupe ? undefined : 201 + Math.floor(Math.random() * 50),
          duplicate_of_document_id: isDupe ? 101 : undefined,
          title: item.name.replace(/\.[^/.]+$/, ''),
          regulation_number: isDupe ? 'POJK No. 3/POJK.03/2024' : 'POJK No. 12/POJK.03/2024',
          message: isDupe ? 'Dokumen duplikat terdeteksi di KBS' : 'Dokumen berhasil disimpan di Knowledge Base',
        };

        finishedCount++;
        setCompletedCount(finishedCount);
        setUploadProgress(Math.round((finishedCount / totalFiles) * 100));

        setQueuedFiles((prev) =>
          prev.map((f) =>
            f.id === item.id
              ? {
                  ...f,
                  uploadStatus: isDupe ? 'duplicate' : 'success',
                  uploadResult: mockDetail,
                }
              : f
          )
        );
        return;
      }

      // Mode API Nyata
      try {
        const formData = new FormData();
        formData.append('files', item.file);
        formData.append('access_classification', accessClassification);
        formData.append('document_role', documentRole);
        formData.append('job_type', 'unggah_manual');

        if (categoryId) {
          formData.append('category_id', categoryId);
        }
        if (namingFormat && namingFormat.length > 0) {
          formData.append('naming_format', namingFormat.join(','));
        }
        if (namingSeparator) {
          formData.append('naming_separator', namingSeparator);
        }

        // Metadata hanya jika tepat 1 berkas
        if (totalFiles === 1) {
          if (metaTitle.trim()) formData.append('title', metaTitle.trim());
          if (metaRegulationNumber.trim()) formData.append('regulation_number', metaRegulationNumber.trim());
          if (metaRegulationType.trim()) formData.append('regulation_type', metaRegulationType.trim());
          if (metaBidang.trim()) formData.append('bidang', metaBidang.trim());
          if (metaReleaseDate.trim()) formData.append('release_date', metaReleaseDate.trim());
        }

        const res: IngestUploadResponse = await uploadManualPdf(formData);
        const detail = res.details && res.details.length > 0 ? res.details[0] : null;

        finishedCount++;
        setCompletedCount(finishedCount);
        setUploadProgress(Math.round((finishedCount / totalFiles) * 100));

        if (!detail) {
          setQueuedFiles((prev) =>
            prev.map((f) =>
              f.id === item.id
                ? {
                    ...f,
                    uploadStatus: 'failed',
                    uploadError: 'Tidak ada rincian hasil dari peladen backend.',
                  }
                : f
            )
          );
        } else if (detail.status === 'success') {
          setQueuedFiles((prev) =>
            prev.map((f) =>
              f.id === item.id
                ? {
                    ...f,
                    uploadStatus: 'success',
                    uploadResult: detail,
                  }
                : f
            )
          );
        } else if (detail.status === 'duplicate') {
          setQueuedFiles((prev) =>
            prev.map((f) =>
              f.id === item.id
                ? {
                    ...f,
                    uploadStatus: 'duplicate',
                    uploadResult: detail,
                  }
                : f
            )
          );
        } else {
          setQueuedFiles((prev) =>
            prev.map((f) =>
              f.id === item.id
                ? {
                    ...f,
                    uploadStatus: 'failed',
                    uploadResult: detail,
                    uploadError: detail.error || detail.message || (detail.reason_code ? labelAlasanGagal(detail.reason_code) : null) || 'Gagal diproses di server',
                  }
                : f
            )
          );
        }
      } catch (err: unknown) {
        finishedCount++;
        setCompletedCount(finishedCount);
        setUploadProgress(Math.round((finishedCount / totalFiles) * 100));

        let errMsg = 'Gagal menghubungi peladen saat mengunggah berkas.';
        if (err instanceof ApiError) {
          const detailObj =
            err.detail && typeof err.detail === 'object' && !Array.isArray(err.detail)
              ? (err.detail as Record<string, unknown>)
              : null;

          if (err.status === 413) {
            const batas =
              typeof detailObj?.batas_mb === 'number' && detailObj.batas_mb > 0
                ? detailObj.batas_mb
                : maxUploadMb;
            errMsg = formatUploadLimitErrorMessage(batas);
          } else if (err.status === 422 && detailObj?.code === 'draft_publik_butuh_persetujuan' && typeof detailObj.message === 'string') {
            errMsg = detailObj.message;
          } else if (typeof detailObj?.message === 'string') {
            errMsg = detailObj.message;
          } else {
            errMsg = err.message;
          }
        } else if (err instanceof Error) {
          errMsg = err.message;
        }

        setQueuedFiles((prev) =>
          prev.map((f) =>
            f.id === item.id
              ? {
                  ...f,
                  uploadStatus: 'failed',
                  uploadError: errMsg,
                }
              : f
          )
        );
      }
    };

    // Worker loop with concurrency limit
    const worker = async () => {
      while (currentIndex < itemsToUpload.length) {
        const item = itemsToUpload[currentIndex++];
        await processItem(item);
      }
    };

    const workers = Array.from({ length: Math.min(concurrency, itemsToUpload.length) }, () => worker());
    await Promise.all(workers);

    isSubmittingUploadRef.current = false;
    setIsUploading(false);
    setHistoryRefreshTrigger((prev) => prev + 1);
  };

  const handleResetForm = () => {
    abortActiveExtraction();
    activeSingleFileIdRef.current = null;
    queuedFilesRef.current = [];
    setQueuedFiles([]);
    setClientErrors([]);
    setDocumentRole(null);
    setCategoryId('');
    resetSingleFileMetadata(true);
    setUploadStep(1);
    setCompletedCount(0);
    setUploadProgress(0);
  };

  // Contoh untuk pratinjau nama berkas: hanya metadata yang benar-benar terisi (temuan UAT #21).
  // Nilai karangan (mis. nomor "POJK-1-2026") dulu membuat pratinjau seperti "KEPDK-POJK-1-2026-2026.pdf";
  // field kosong kini dibiarkan kosong sehingga pratinjau menandainya sebagai komponen yang belum ada.
  const tahunContoh = metaReleaseDate ? Number(metaReleaseDate.substring(0, 4)) : metaDetectedYear || null;
  const sampleInput: NamingSampleInput | null =
    queuedFiles.length === 1
      ? {
          title: metaTitle || queuedFiles[0].name.replace(/\.[^/.]+$/, ''),
          regulation_number: metaRegulationNumber.trim() || null,
          regulation_type: metaRegulationType || null,
          bidang: metaBidang || null,
          release_date: metaReleaseDate || null,
          regulation_year: tahunContoh && Number.isFinite(tahunContoh) ? tahunContoh : null,
        }
      : null;

  const successCount = queuedFiles.filter((f) => f.uploadStatus === 'success').length;
  const duplicateCount = queuedFiles.filter((f) => f.uploadStatus === 'duplicate').length;
  const duplikatDrafCount = queuedFiles.filter(
    (f) => f.uploadStatus === 'duplicate' && duplikatDraf(f.uploadResult)
  ).length;
  const duplikatKbCount = duplicateCount - duplikatDrafCount;
  // Rincian duplikat untuk kalimat ringkasan, mis. "2 sudah ada di Knowledge Base, 1 sudah ada sebagai Draft Analisa"
  const rincianDuplikat = [
    duplikatKbCount > 0 ? `${duplikatKbCount} sudah ada di Knowledge Base` : null,
    duplikatDrafCount > 0 ? `${duplikatDrafCount} sudah ada sebagai Draft Analisa` : null,
  ]
    .filter(Boolean)
    .join(' dan ');
  const failedCount = queuedFiles.filter((f) => f.uploadStatus === 'failed').length;

  return (
    <div className="space-y-6">
      {/* ========================================================================= */}
      {/* TAHAP 1: KONFIGURASI & PEMILIHAN BERKAS                                   */}
      {/* ========================================================================= */}
      {uploadStep === 1 && (
        <>
          <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6 animate-in fade-in duration-300">
            <div className="flex justify-between items-center mb-2">
              <h3 className="text-lg font-bold text-gray-900">Upload Manual Dokumen Regulasi</h3>
              <span className="inline-flex items-center bg-gray-100 text-gray-600 text-xs font-semibold px-2.5 py-1 rounded-full">
                <span className="w-1.5 h-1.5 bg-red-700 rounded-full mr-1.5"></span>
                Tahap 1: Unggah & Konfigurasi Berkas
              </span>
            </div>
            <p className="text-gray-600 text-sm mb-6">
              Unggah berkas regulasi PDF secara langsung melalui drag & drop atau pemilih berkas untuk dipindai dan dimasukkan ke Knowledge Base.
            </p>

            <div className="space-y-6">
              {/* 1. PERAN DOKUMEN (WAJIB, TANPA NILAI AWAL) */}
              <div className="border border-gray-200 rounded-xl p-5 bg-gradient-to-br from-gray-50/70 to-white">
                <div className="flex items-center justify-between mb-2">
                  <label className="text-xs font-bold text-gray-900 uppercase tracking-wider flex items-center">
                    Peran Dokumen <span className="text-red-600 ml-1">* (Wajib Dipilih Sebelum Unggah)</span>
                  </label>
                  {!documentRole && (
                    <span className="text-xs font-semibold text-amber-700 bg-amber-50 border border-amber-200 px-2.5 py-0.5 rounded-full flex items-center">
                      <AlertTriangle size={12} className="mr-1" /> Belum dipilih
                    </span>
                  )}
                </div>
                <p className="text-xs text-gray-500 mb-4">
                  Tentukan peran dokumen untuk mengatur penempatan dan fungsi naskah dalam Knowledge Base HERO.
                </p>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {/* Kartu: Peraturan Eksisting */}
                  <div
                    id="card-role-corpus-eksisting"
                    onClick={() => setDocumentRole('corpus_eksisting')}
                    className={`border-2 rounded-xl p-4 cursor-pointer transition-all flex items-start space-x-3.5 select-none ${
                      documentRole === 'corpus_eksisting'
                        ? 'border-red-600 bg-red-50/40 shadow-sm ring-2 ring-red-600/10'
                        : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50/80 bg-white'
                    }`}
                  >
                    <div
                      className={`w-10 h-10 rounded-lg flex items-center justify-center shrink-0 ${
                        documentRole === 'corpus_eksisting'
                          ? 'bg-red-700 text-white'
                          : 'bg-gray-100 text-gray-500'
                      }`}
                    >
                      <BookOpen size={20} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-bold text-gray-900">Peraturan Eksisting</span>
                        <input
                          id="radio-role-corpus-eksisting"
                          type="radio"
                          name="document_role"
                          checked={documentRole === 'corpus_eksisting'}
                          onChange={() => setDocumentRole('corpus_eksisting')}
                          className="w-4 h-4 text-red-600 accent-red-600 cursor-pointer"
                        />
                      </div>
                      <p className="text-xs text-gray-500 mt-1 leading-relaxed">
                        Regulasi yang berlaku, diubah, atau dicabut untuk korpus acuan hukum Knowledge Base.
                      </p>
                      <span className="inline-block mt-2 text-[10px] font-mono text-gray-500 bg-gray-100 px-2 py-0.5 rounded">
                        document_role: corpus_eksisting
                      </span>
                    </div>
                  </div>

                  {/* Kartu: Draft Peraturan Baru */}
                  <div
                    id="card-role-draft-kajian"
                    onClick={() => setDocumentRole('draft_kajian')}
                    className={`border-2 rounded-xl p-4 cursor-pointer transition-all flex items-start space-x-3.5 select-none ${
                      documentRole === 'draft_kajian'
                        ? 'border-red-600 bg-red-50/40 shadow-sm ring-2 ring-red-600/10'
                        : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50/80 bg-white'
                    }`}
                  >
                    <div
                      className={`w-10 h-10 rounded-lg flex items-center justify-center shrink-0 ${
                        documentRole === 'draft_kajian'
                          ? 'bg-red-700 text-white'
                          : 'bg-gray-100 text-gray-500'
                      }`}
                    >
                      <FileCode size={20} />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-bold text-gray-900">Draft Peraturan Baru</span>
                        <input
                          id="radio-role-draft-kajian"
                          type="radio"
                          name="document_role"
                          checked={documentRole === 'draft_kajian'}
                          onChange={() => setDocumentRole('draft_kajian')}
                          className="w-4 h-4 text-red-600 accent-red-600 cursor-pointer"
                        />
                      </div>
                      <p className="text-xs text-gray-500 mt-1 leading-relaxed">
                        Rancangan peraturan perundang-undangan baru untuk keperluan telaah kajian dan harmonisasi.
                      </p>
                      <span className="inline-block mt-2 text-[10px] font-mono text-gray-500 bg-gray-100 px-2 py-0.5 rounded">
                        document_role: draft_kajian
                      </span>
                    </div>
                  </div>
                </div>
              </div>

              {/* 2. DRAG & DROP ZONE (HANYA BERKAS PDF) */}
              <div>
                <label className="block text-xs font-bold text-gray-900 mb-2 uppercase tracking-wider">
                  Area Unggah Berkas PDF <span className="text-red-600">*</span>
                </label>

                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setIsDragging(true);
                  }}
                  onDragEnter={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setIsDragging(true);
                  }}
                  onDragLeave={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setIsDragging(false);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    setIsDragging(false);
                    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                      handleFilesAdded(Array.from(e.dataTransfer.files));
                    }
                  }}
                  onClick={() => fileInputRef.current?.click()}
                  className={`border-2 border-dashed rounded-xl p-8 text-center transition-all cursor-pointer select-none ${
                    isDragging
                      ? 'border-red-600 bg-red-50/60 ring-4 ring-red-600/10 scale-[1.005]'
                      : 'border-gray-300 hover:border-red-600 hover:bg-gray-50/70 bg-white'
                  }`}
                >
                  <input
                    type="file"
                    ref={fileInputRef}
                    className="hidden"
                    multiple
                    accept=".pdf,application/pdf"
                    onChange={(e) => {
                      if (e.target.files && e.target.files.length > 0) {
                        handleFilesAdded(Array.from(e.target.files));
                        e.target.value = '';
                      }
                    }}
                  />
                  <div className="w-14 h-14 mx-auto rounded-full bg-red-50 text-red-700 flex items-center justify-center mb-3">
                    <UploadCloud size={28} className={isDragging ? 'animate-bounce text-red-700' : 'text-red-700'} />
                  </div>
                  <div className="text-base font-bold text-gray-900 mb-1">
                    {isDragging ? 'Lepaskan berkas di sini untuk mengunggah' : 'Tarik & Lepaskan berkas regulasi ke sini'}
                  </div>
                  <p className="text-sm text-gray-500 mb-3">
                    atau <span className="text-red-700 font-semibold underline underline-offset-2">telusuri file</span> dari komputer Anda
                  </p>
                  <div className="inline-flex items-center gap-2 text-xs text-gray-500 bg-gray-50 px-3.5 py-1.5 rounded-full border border-gray-200">
                    <span className="font-semibold text-gray-700">Hanya berkas PDF yang diterima.</span>
                    <span>•</span>
                    <span>Maksimal {maxUploadMb}MB per berkas</span>
                  </div>
                </div>
              </div>

              {/* CLIENT VALIDATION ERRORS BANNER */}
              {clientErrors.length > 0 && (
                <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-xs text-red-800 space-y-1">
                  <div className="flex items-center font-bold text-sm text-red-900 mb-1">
                    <AlertCircle size={16} className="mr-1.5 text-red-600 shrink-0" />
                    {clientErrors.length > 1
                      ? `${clientErrors.length} berkas tidak dapat ditambahkan`
                      : 'Berkas tidak dapat ditambahkan'}
                  </div>
                  {clientErrors.map((err, idx) => (
                    <div key={idx} className="space-y-0.5 pl-5 pt-1">
                      <p>
                        <span className="font-semibold break-all">{err.nama}</span>
                        {' – '}
                        <span className="font-semibold">{err.judul}.</span> {err.deskripsi}
                      </p>
                      <p className="text-red-700">
                        <span className="font-semibold">Solusi: </span>
                        {err.solusi}
                      </p>
                    </div>
                  ))}
                  <div className="pt-1 text-right">
                    <button
                      type="button"
                      onClick={() => setClientErrors([])}
                      className="text-red-600 hover:text-red-800 font-semibold underline text-[11px]"
                    >
                      Tutup pesan
                    </button>
                  </div>
                </div>
              )}

              {/* 3. DAFTAR BERKAS TERPILIH & PRA-CEK DUPLIKASI */}
              {queuedFiles.length > 0 ? (
                <div>
                  <div className="flex flex-wrap justify-between items-center gap-2 mb-2.5">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                      <label className="text-xs font-bold text-gray-900 uppercase tracking-wider">
                        Berkas Terpilih ({queuedFiles.length})
                      </label>
                      <span className="text-xs text-gray-400">• Pra-cek duplikasi dihitung secara otomatis</span>
                    </div>
                    <div className="flex items-center space-x-3">
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        className="text-xs font-semibold text-red-700 hover:text-red-800 transition-colors cursor-pointer"
                      >
                        + Tambah Berkas
                      </button>
                      <span className="text-gray-300">|</span>
                      <button
                        type="button"
                        onClick={handleClearAllFiles}
                        className="text-xs font-medium text-gray-500 hover:text-red-600 transition-colors cursor-pointer"
                      >
                        Hapus Semua
                      </button>
                    </div>
                  </div>

                  <div className="border border-gray-200 rounded-xl divide-y divide-gray-100 max-h-72 overflow-y-auto bg-gray-50/40">
                    {queuedFiles.map((item) => (
                      <div key={item.id} className="p-3.5 bg-white flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 hover:bg-gray-50/80 transition-colors">
                        <div className="flex items-center space-x-3 min-w-0 sm:pr-4">
                          <div className="w-9 h-9 rounded-lg bg-red-50 text-red-700 border border-red-100 flex items-center justify-center shrink-0">
                            <FileText size={18} />
                          </div>
                          <div className="min-w-0">
                            <div className="text-sm font-semibold text-gray-900 truncate max-w-md" title={item.name}>
                              {item.name}
                            </div>
                            <div className="flex items-center space-x-2 text-xs text-gray-500 mt-0.5">
                              <span>{item.sizeFormatted}</span>
                              {item.hash && (
                                <>
                                  <span>•</span>
                                  <span className="font-mono text-[11px] text-gray-400" title={item.hash}>
                                    SHA: {item.hash.substring(0, 10)}...
                                  </span>
                                </>
                              )}
                            </div>
                          </div>
                        </div>

                        {/* Status Pra-Cek Duplikasi */}
                        <div className="flex items-center space-x-3 shrink-0">
                          {item.preCheckStatus === 'checking' && (
                            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-blue-50 text-blue-700 border border-blue-200">
                              <Loader2 size={12} className="mr-1.5 animate-spin" /> Memeriksa duplikasi...
                            </span>
                          )}
                          {item.preCheckStatus === 'new' && (
                            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                              <CheckCircle size={13} className="mr-1.5 text-emerald-600" />
                              Baru (Aman)
                            </span>
                          )}
                          {item.preCheckStatus === 'duplicate' && (
                            <span
                              className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200"
                              title={item.preCheckMessage || 'Dokumen duplikat terdeteksi'}
                            >
                              <AlertTriangle size={13} className="mr-1.5 text-amber-600" />
                              Duplikat dari dokumen #{item.existingDocumentId || 'KBS'}
                              {item.existingRegulationNumber ? ` (${item.existingRegulationNumber})` : ''}
                            </span>
                          )}
                          {item.preCheckStatus === 'unchecked' && (
                            <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-gray-100 text-gray-600 border border-gray-200">
                              Akan dicek saat unggah
                            </span>
                          )}

                          <button
                            type="button"
                            onClick={() => handleRemoveFile(item.id)}
                            className="text-gray-400 hover:text-red-600 p-1.5 rounded-lg hover:bg-gray-100 transition-colors"
                            title="Hapus berkas"
                          >
                            <X size={16} />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="p-4 bg-gray-50 border border-dashed border-gray-200 rounded-xl flex flex-col sm:flex-row items-center justify-between gap-3 text-center sm:text-left">
                  <div className="text-xs text-gray-500">
                    Belum ada berkas PDF yang dipilih. Anda dapat menarik berkas ke area di atas atau memuat contoh berkas simulasi.
                  </div>
                  <button
                    id="btn-load-sample"
                    type="button"
                    onClick={handleLoadSampleFiles}
                    className="px-3.5 py-1.5 bg-white border border-gray-300 hover:border-gray-400 text-gray-700 text-xs font-semibold rounded-lg shadow-sm hover:bg-gray-50 transition-colors shrink-0"
                  >
                    Muat Contoh Berkas (3 PDF)
                  </button>
                </div>
              )}

              {/* 4. FORMULIR METADATA DOKUMEN (HANYA BISA DIISI BILA 1 BERKAS) */}
              <div className={`border rounded-xl p-5 transition-all ${
                queuedFiles.length === 1 
                  ? 'bg-white border-gray-200' 
                  : 'bg-gray-50/70 border-gray-200 opacity-90'
              }`}>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <label className="text-xs font-bold text-gray-900 uppercase tracking-wider flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span>Metadata Dokumen</span>
                    <span className="text-xs font-normal normal-case text-gray-500">
                      (Hanya dapat diisi manual jika mengunggah tepat 1 berkas)
                    </span>
                  </label>
                  <div className="flex items-center gap-2">
                    {queuedFiles.length === 1 && metaDetectedYear !== null && (
                      <span
                        data-testid="upload-detected-year-badge"
                        className="text-[11px] font-semibold text-gray-700 bg-gray-100 border border-gray-200 px-2 py-0.5 rounded"
                      >
                        Tahun terdeteksi: {metaDetectedYear}
                      </span>
                    )}
                    {queuedFiles.length > 1 && (
                      <span className="text-xs font-semibold text-gray-600 bg-gray-200/80 px-2 py-0.5 rounded">
                        Form Dinonaktifkan ({queuedFiles.length} berkas)
                      </span>
                    )}
                  </div>
                </div>

                {queuedFiles.length > 1 ? (
                  <div className="p-3 bg-amber-50/80 border border-amber-200 rounded-lg text-xs text-amber-800 flex items-start mb-3">
                    <Info size={16} className="text-amber-600 mr-2 shrink-0 mt-0.5" />
                    <div>
                      <strong>Formulir metadata dinonaktifkan untuk unggahan jamak.</strong> Untuk unggahan lebih dari 1 berkas, metadata per-dokumen (judul, nomor, jenis, bidang, tanggal) akan diekstrak secara otomatis oleh sistem atau dapat disesuaikan pada tahap peninjauan.
                    </div>
                  </div>
                ) : queuedFiles.length === 0 ? (
                  <p className="text-xs text-gray-500 mb-4">
                    Pilih berkas PDF terlebih dahulu untuk mengaktifkan pengisian metadata dokumen tunggal.
                  </p>
                ) : (
                  <p className="text-xs text-gray-500 mb-4">
                    Lengkapi metadata awal untuk berkas yang diunggah. Metadata ini akan disimpan langsung ke Knowledge Base.
                  </p>
                )}

                {isExtractingMetadata && (
                  <div
                    role="status"
                    data-testid="upload-extraction-loading"
                    className="p-3 bg-blue-50/70 border border-blue-200 rounded-lg text-xs text-blue-800 flex items-center mb-3"
                  >
                    <Loader2 size={15} className="animate-spin text-blue-600 mr-2 shrink-0" />
                    <span>Mengekstrak metadata dokumen PDF secara otomatis...</span>
                  </div>
                )}

                {!isExtractingMetadata && extractionStatus && extractionMessage && (
                  <div
                    role={extractionStatus === 'error' ? 'alert' : 'status'}
                    data-testid="upload-extraction-banner"
                    data-status={extractionStatus}
                    className={`p-3 rounded-lg text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 mb-3 border ${
                      extractionStatus === 'success'
                        ? 'bg-emerald-50/70 border-emerald-200 text-emerald-900'
                        : extractionStatus === 'partial'
                        ? 'bg-amber-50/70 border-amber-200 text-amber-900'
                        : extractionStatus === 'error'
                        ? 'bg-red-50 border-red-200 text-red-900'
                        : 'bg-gray-50 border-gray-200 text-gray-800'
                    }`}
                  >
                    <div className="flex items-start gap-2 min-w-0">
                      {extractionStatus === 'success' ? (
                        <CheckCircle2 size={15} className="text-emerald-600 shrink-0 mt-0.5" />
                      ) : extractionStatus === 'partial' ? (
                        <AlertTriangle size={15} className="text-amber-600 shrink-0 mt-0.5" />
                      ) : extractionStatus === 'error' ? (
                        <AlertCircle size={15} className="text-red-600 shrink-0 mt-0.5" />
                      ) : (
                        <Info size={15} className="text-gray-500 shrink-0 mt-0.5" />
                      )}
                      <span className="leading-relaxed">{extractionMessage}</span>
                    </div>
                    {queuedFiles.length === 1 && (
                      <button
                        id="btn-reextract-upload-metadata"
                        type="button"
                        onClick={() => void runMetadataExtraction(queuedFiles[0], true)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-current/20 bg-white/80 hover:bg-white text-[11px] font-semibold shrink-0 self-start sm:self-auto cursor-pointer transition-colors"
                      >
                        <RotateCcw size={12} />
                        <span>Ekstrak Ulang</span>
                      </button>
                    )}
                  </div>
                )}

                {!isExtractingMetadata && peringatanIsi && queuedFiles.length === 1 && (
                  <PeringatanIsiAlert
                    kode={peringatanIsi}
                    konteks="pratinjau"
                    className="mb-3"
                    testId="upload-peringatan-isi"
                  />
                )}

                {(() => {
                  const hasSingleFile = queuedFiles.length === 1;
                  const titleBadge = getMetadataFieldBadgeInfo(
                    'title',
                    autoExtractedFields,
                    manualEditedFields,
                    hasSingleFile
                  );
                  const regNumBadge = getMetadataFieldBadgeInfo(
                    'regulation_number',
                    autoExtractedFields,
                    manualEditedFields,
                    hasSingleFile
                  );
                  const regTypeBadge = getMetadataFieldBadgeInfo(
                    'regulation_type',
                    autoExtractedFields,
                    manualEditedFields,
                    hasSingleFile
                  );
                  const bidangBadge = getMetadataFieldBadgeInfo(
                    'bidang',
                    autoExtractedFields,
                    manualEditedFields,
                    hasSingleFile
                  );
                  const releaseDateBadge = getMetadataFieldBadgeInfo(
                    'release_date',
                    autoExtractedFields,
                    manualEditedFields,
                    hasSingleFile
                  );
                  const hasKnownRegType =
                    metaRegulationType === '' ||
                    metaRegulationType === 'Internal' ||
                    REGULATION_TYPE_OPTIONS.some((opt) => opt.value === metaRegulationType);

                  return (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      {/* Judul Dokumen */}
                      <div className="md:col-span-2">
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                          <label htmlFor="input-meta-title" className="block text-xs font-semibold text-gray-700">
                            Judul Dokumen
                          </label>
                          {titleBadge && (
                            <span
                              data-testid="badge-meta-title"
                              className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${titleBadge.className}`}
                            >
                              {titleBadge.label}
                            </span>
                          )}
                        </div>
                        <input
                          id="input-meta-title"
                          type="text"
                          disabled={!hasSingleFile}
                          value={metaTitle}
                          onChange={(e) => handleManualFieldChange('title', setMetaTitle, e.target.value)}
                          placeholder="Contoh: Penerapan Manajemen Risiko dalam Penggunaan Teknologi Informasi"
                          className="block w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-900 focus:ring-red-600 focus:border-red-600 disabled:bg-gray-100 disabled:text-gray-400 placeholder-gray-400"
                        />
                      </div>

                      {/* Nomor Regulasi */}
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                          <label htmlFor="input-meta-reg-num" className="block text-xs font-semibold text-gray-700">
                            Nomor Regulasi
                          </label>
                          {regNumBadge && (
                            <span
                              data-testid="badge-meta-regulation-number"
                              className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${regNumBadge.className}`}
                            >
                              {regNumBadge.label}
                            </span>
                          )}
                        </div>
                        <input
                          id="input-meta-reg-num"
                          type="text"
                          disabled={!hasSingleFile}
                          value={metaRegulationNumber}
                          onChange={(e) =>
                            handleManualFieldChange('regulation_number', setMetaRegulationNumber, e.target.value)
                          }
                          placeholder="Contoh: POJK-12-2024 atau PP-24-2005"
                          className="block w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-900 focus:ring-red-600 focus:border-red-600 disabled:bg-gray-100 disabled:text-gray-400 placeholder-gray-400"
                        />
                      </div>

                      {/* Jenis Regulasi */}
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                          <label htmlFor="select-meta-reg-type" className="block text-xs font-semibold text-gray-700">
                            Jenis Regulasi
                          </label>
                          {regTypeBadge && (
                            <span
                              data-testid="badge-meta-regulation-type"
                              className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${regTypeBadge.className}`}
                            >
                              {regTypeBadge.label}
                            </span>
                          )}
                        </div>
                        <select
                          id="select-meta-reg-type"
                          disabled={!hasSingleFile}
                          value={metaRegulationType}
                          onChange={(e) =>
                            handleManualFieldChange('regulation_type', setMetaRegulationType, e.target.value)
                          }
                          className="block w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-900 focus:ring-red-600 focus:border-red-600 disabled:bg-gray-100 disabled:text-gray-400 bg-white"
                        >
                          <option value="">-- Pilih / Belum Teridentifikasi --</option>
                          {REGULATION_TYPE_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                          <option value="Internal">Internal / Kajian Lainnya</option>
                          {!hasKnownRegType && (
                            <option value={metaRegulationType}>{metaRegulationType}</option>
                          )}
                        </select>
                      </div>

                      {/* Bidang / Sektor */}
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                          <label htmlFor="input-meta-bidang" className="block text-xs font-semibold text-gray-700">
                            Bidang / Sektor
                          </label>
                          {bidangBadge && (
                            <span
                              data-testid="badge-meta-bidang"
                              className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${bidangBadge.className}`}
                            >
                              {bidangBadge.label}
                            </span>
                          )}
                        </div>
                        <select
                          id="input-meta-bidang"
                          disabled={!hasSingleFile}
                          value={metaBidang}
                          onChange={(e) => handleManualFieldChange('bidang', setMetaBidang, e.target.value)}
                          className="block w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-900 bg-white focus:ring-red-600 focus:border-red-600 disabled:bg-gray-100 disabled:text-gray-400"
                        >
                          <BidangOptions nilai={metaBidang} placeholder="-- Pilih bidang (opsional) --" />
                        </select>
                      </div>

                      {/* Tanggal Terbit */}
                      <div>
                        <div className="flex flex-wrap items-center justify-between gap-1.5 mb-1">
                          <label htmlFor="input-meta-release-date" className="block text-xs font-semibold text-gray-700">
                            Tanggal Terbit
                          </label>
                          {releaseDateBadge && (
                            <span
                              data-testid="badge-meta-release-date"
                              className={`inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold ${releaseDateBadge.className}`}
                            >
                              {releaseDateBadge.label}
                            </span>
                          )}
                        </div>
                        <input
                          id="input-meta-release-date"
                          type="date"
                          disabled={!hasSingleFile}
                          value={metaReleaseDate}
                          onChange={(e) =>
                            handleManualFieldChange('release_date', setMetaReleaseDate, e.target.value)
                          }
                          className="block w-full px-3 py-2 border border-gray-300 rounded-lg text-sm text-gray-900 focus:ring-red-600 focus:border-red-600 disabled:bg-gray-100 disabled:text-gray-400 bg-white"
                        />
                        {hasSingleFile && metaDetectedYear !== null && !metaReleaseDate && (
                          <p className="mt-1 text-[11px] text-gray-500">
                            Tahun regulasi {metaDetectedYear} terdeteksi; tanggal terbit spesifik tidak tertera di naskah.
                          </p>
                        )}
                      </div>
                    </div>
                  );
                })()}
              </div>

              {/* 5. KATEGORI TARGET KNOWLEDGE BASE */}
              <div className="border border-gray-200 rounded-xl p-5 bg-white space-y-2">
                <label className="block text-xs font-bold text-gray-900 uppercase tracking-wider">
                  Kategori Target Knowledge Base (Opsional)
                </label>
                <select
                  value={categoryId}
                  onChange={(e) => setCategoryId(e.target.value)}
                  className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm text-gray-900 focus:ring-red-600 focus:border-red-600 bg-white font-medium"
                >
                  <option value="">-- Tanpa Kategori Khusus (Kategori Default) --</option>
                  {categories.map((c) => (
                    <option key={c.id} value={String(c.id)}>
                      {c.name}
                    </option>
                  ))}
                  {categories.length === 0 && (
                    <>
                      <option value="perbankan">Perbankan</option>
                      <option value="pasar_modal">Pasar Modal</option>
                      <option value="fintech">Fintech</option>
                      <option value="asuransi">Asuransi</option>
                    </>
                  )}
                </select>
                <p className="text-xs text-gray-500">
                  Menempatkan berkas pada klasifikasi folder atau sektor tertentu di Knowledge Base.
                </p>
              </div>

              {/* 6. FORMAT PENAMAAN BERKAS DINAMIS */}
              <div className="border border-gray-200 rounded-xl p-5 bg-white">
                <NamingFormatPicker
                  value={namingFormat}
                  onChange={setNamingFormat}
                  separator={namingSeparator}
                  onSeparatorChange={setNamingSeparator}
                  sampleInput={sampleInput}
                />
              </div>

              {/* PETUNJUK BILA PERAN BELUM DIPILIH & TOMBOL UNGGAH */}
              <div className="pt-2">
                {!documentRole && (
                  <div className="mb-3.5 p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-center text-amber-800 text-xs font-medium animate-in fade-in duration-200">
                    <AlertTriangle size={18} className="text-amber-600 mr-2.5 shrink-0" />
                    <span>
                      <strong>Perhatian:</strong> Peran dokumen (Draft Peraturan Baru atau Peraturan Eksisting) wajib dipilih sebelum Anda dapat mengunggah berkas.
                    </span>
                  </div>
                )}

                {peringatanIsi === 'bukan_dokumen_regulasi' && queuedFiles.length === 1 && !isExtractingMetadata && (
                  <div
                    role="alert"
                    data-testid="upload-peringatan-isi-sebelum-unggah"
                    className="mb-3.5 p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-center text-amber-800 text-xs font-medium"
                  >
                    <AlertTriangle size={18} className="text-amber-600 mr-2.5 shrink-0" />
                    <span>
                      <strong>Perhatian:</strong> Berkas "{queuedFiles[0].name}" terdeteksi bukan dokumen peraturan dan kemungkinan besar akan ditolak saat diunggah.
                    </span>
                  </div>
                )}

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="text-xs text-gray-500">
                    {queuedFiles.length > 0
                      ? `${queuedFiles.length} berkas PDF siap diunggah.`
                      : 'Pilih minimal 1 berkas PDF untuk mengunggah.'}
                  </div>

                  <button
                    id="btn-submit-upload"
                    type="button"
                    onClick={handleStartUpload}
                    disabled={queuedFiles.length === 0 || !documentRole || isExtractingMetadata || isUploading}
                    className={`font-semibold px-6 py-2.5 rounded-lg flex items-center justify-center transition-all shadow-sm ${
                      queuedFiles.length === 0 || !documentRole || isExtractingMetadata || isUploading
                        ? 'bg-gray-200 text-gray-400 cursor-not-allowed'
                        : 'bg-red-700 hover:bg-red-800 text-white cursor-pointer active:scale-95'
                    }`}
                  >
                    {isUploading ? (
                      <>
                        <Loader2 size={18} className="mr-2 animate-spin text-white" />
                        Mengunggah ({completedCount}/{queuedFiles.length})...
                      </>
                    ) : isExtractingMetadata ? (
                      <>
                        <Loader2 size={18} className="mr-2 animate-spin text-gray-400" />
                        Mengekstrak Metadata...
                      </>
                    ) : (
                      <>
                        <UploadCloud size={18} className="mr-2" />
                        Unggah Dokumen ke Knowledge Base ({queuedFiles.length})
                      </>
                    )}
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* RIWAYAT UPLOAD MANUAL TERAKHIR */}
          <ManualUploadJobHistory refreshTrigger={historyRefreshTrigger} />
        </>
      )}

      {/* ========================================================================= */}
      {/* TAHAP 2: PROGRES UNGGAH & RINGKASAN HASIL                                */}
      {/* ========================================================================= */}
      {uploadStep === 2 && (
        <div className="space-y-6 animate-in fade-in duration-300">
          {/* Header breadcrumb & title */}
          <div>
            <AppBreadcrumb
              items={[
                {
                  label: 'Ingest Dokumen',
                  onClick: isUploading ? undefined : handleResetForm,
                  title: isUploading ? undefined : 'Kembali ke formulir upload',
                },
                { label: 'Hasil Upload Manual', isCurrent: true },
              ]}
              className="mb-2"
            />
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h3 className="text-2xl font-bold text-gray-900 tracking-tight">
                  {isUploading
                    ? 'Memproses Unggahan Dokumen'
                    : successCount > 0
                    ? failedCount > 0
                      ? 'Unggahan Selesai Sebagian'
                      : 'Unggahan Selesai'
                    : failedCount > 0
                    ? 'Unggahan Gagal'
                    : 'Tidak Ada Berkas Baru'}
                </h3>
                <p className="text-gray-600 mt-0.5 text-sm">
                  {isUploading
                    ? `Mengunggah berkas secara paralel (maksimal 2 bersamaan) ke Knowledge Base.`
                    : successCount > 0
                    ? `${successCount} berkas masuk ke Knowledge Base${duplicateCount > 0 ? `, ${rincianDuplikat}` : ''}${failedCount > 0 ? `, ${failedCount} gagal` : ''}.`
                    : failedCount > 0
                    ? `Tidak ada berkas yang masuk ke Knowledge Base: ${failedCount} gagal${duplicateCount > 0 ? `, ${rincianDuplikat}` : ''}. Tinjau rinciannya di bawah.`
                    : duplikatDrafCount === 0
                    ? 'Semua berkas yang diunggah ternyata sudah ada di Knowledge Base, jadi tidak ada yang ditambahkan.'
                    : duplikatKbCount === 0
                    ? 'Semua berkas yang diunggah sudah ada sebagai Draft Analisa, jadi tidak ada yang ditambahkan ke Knowledge Base. Satu berkas hanya bisa ada sekali di sistem.'
                    : `Tidak ada berkas yang ditambahkan: ${rincianDuplikat}.`}
                </p>
              </div>

              {!isUploading && (
                <div className="flex items-center space-x-3">
                  <button
                    id="btn-reset-upload"
                    type="button"
                    onClick={handleResetForm}
                    className="px-4 py-2 border border-gray-300 bg-white hover:bg-gray-50 text-gray-700 text-xs font-semibold rounded-lg shadow-sm transition-colors flex items-center"
                  >
                    <ArrowLeft size={14} className="mr-1.5" />
                    Unggah Berkas Lain
                  </button>
                  <Link
                    to="/knowledge"
                    className="px-4 py-2 bg-red-700 hover:bg-red-800 text-white text-xs font-semibold rounded-lg shadow-sm transition-colors flex items-center"
                  >
                    Buka Knowledge Base
                    <ArrowRight size={14} className="ml-1.5" />
                  </Link>
                </div>
              )}
            </div>
          </div>

          {/* Progress Bar & Status Cards */}
          <div className="bg-white rounded-xl shadow-sm border border-gray-100 p-6">
            <div className="flex justify-between items-center mb-3">
              <div className="flex items-center text-sm font-semibold text-gray-800">
                {isUploading ? (
                  <>
                    <Loader2 size={18} className="mr-2.5 animate-spin text-red-700" />
                    Sedang Memproses Berkas... ({completedCount} dari {queuedFiles.length} selesai)
                  </>
                ) : (
                  <>
                    <CheckCircle2 size={18} className="mr-2 text-emerald-600" />
                    Seluruh Permintaan Selesai Diproses
                  </>
                )}
              </div>
              <span className="text-base font-bold text-gray-900">{uploadProgress}%</span>
            </div>

            <div className="w-full bg-gray-100 h-2.5 rounded-full overflow-hidden mb-6">
              <div
                className={`h-full transition-all duration-300 ease-out ${
                  failedCount > 0 && !isUploading && successCount === 0 ? 'bg-red-600' : 'bg-red-700'
                }`}
                style={{ width: `${uploadProgress}%` }}
              ></div>
            </div>

            {/* Statistik Ringkasan */}
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-4 pt-2">
              <div className="border border-gray-200 rounded-xl p-3.5 bg-gray-50">
                <div className="text-xs text-gray-500 font-medium">Total Berkas</div>
                <div className="text-xl font-bold text-gray-900 mt-1">{queuedFiles.length}</div>
              </div>
              <div className="border border-emerald-200 rounded-xl p-3.5 bg-emerald-50/50">
                <div className="text-xs text-emerald-700 font-medium">Berhasil Masuk KB</div>
                <div className="text-xl font-bold text-emerald-700 mt-1">{successCount}</div>
              </div>
              <div className="border border-amber-200 rounded-xl p-3.5 bg-amber-50/50">
                <div className="text-xs text-amber-700 font-medium">Duplikat Terdeteksi</div>
                <div className="text-xl font-bold text-amber-700 mt-1">{duplicateCount}</div>
              </div>
              <div className="border border-red-200 rounded-xl p-3.5 bg-red-50/50">
                <div className="text-xs text-red-700 font-medium">Gagal Diproses</div>
                <div className="text-xl font-bold text-red-700 mt-1">{failedCount}</div>
              </div>
            </div>
          </div>

          {/* TABEL HASIL PER BERKAS */}
          <div className="bg-white rounded-xl shadow-sm border border-gray-100 overflow-hidden">
            <div className="p-4 border-b border-gray-100 flex items-center justify-between">
              <h4 className="font-bold text-sm text-gray-900">Rincian Hasil Pemrosesan Berkas</h4>
              <span className="text-xs text-gray-500">Maksimal 2 berkas diproses secara simultan</span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-gray-100 text-xs font-bold text-gray-500 uppercase tracking-wider bg-gray-50/70">
                    <th className="py-3 px-4">Nama Berkas</th>
                    <th className="py-3 px-4">Ukuran</th>
                    <th className="py-3 px-4">Status Hasil</th>
                    <th className="py-3 px-4">Keterangan / Alasan</th>
                    <th className="py-3 px-4 text-right">Tautan / Aksi</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 text-sm">
                  {queuedFiles.map((item) => (
                    <tr key={item.id} className="hover:bg-gray-50/60 transition-colors">
                      <td className="py-3.5 px-4">
                        <div className="flex items-center text-sm font-medium text-gray-900">
                          <FileText size={16} className="text-red-700 mr-2 shrink-0" />
                          <span className="font-semibold text-gray-900">{item.name}</span>
                        </div>
                        {item.uploadResult?.title && (
                          <div className="text-xs text-gray-500 mt-0.5 ml-6">
                            Judul: {item.uploadResult.title}
                          </div>
                        )}
                        {item.uploadResult?.regulation_number && (
                          <div className="text-xs text-gray-400 mt-0.5 ml-6">
                            Nomor: {item.uploadResult.regulation_number}
                          </div>
                        )}
                      </td>

                      <td className="py-3.5 px-4 text-xs text-gray-600 whitespace-nowrap">
                        {item.sizeFormatted}
                      </td>

                      <td className="py-3.5 px-4">
                        {item.uploadStatus === 'pending' && (
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-600">
                            Menunggu antrean
                          </span>
                        )}
                        {item.uploadStatus === 'uploading' && (
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-50 text-blue-700 border border-blue-200">
                            <Loader2 size={12} className="mr-1.5 animate-spin" />
                            Sedang memproses...
                          </span>
                        )}
                        {item.uploadStatus === 'success' && (
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                            <CheckCircle size={13} className="mr-1.5 text-emerald-600" />
                            Berhasil
                          </span>
                        )}
                        {item.uploadStatus === 'duplicate' && (
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200">
                            <AlertTriangle size={13} className="mr-1.5 text-amber-600" />
                            Duplikat
                          </span>
                        )}
                        {item.uploadStatus === 'failed' && (
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-red-50 text-red-700 border border-red-200">
                            <AlertCircle size={13} className="mr-1.5 text-red-600" />
                            Gagal
                          </span>
                        )}
                      </td>

                      <td className="py-3.5 px-4 text-xs">
                        {item.uploadStatus === 'success' && (
                          <div className="space-y-1.5">
                            <span className="text-emerald-700 block">
                              Dokumen berhasil disimpan ke Knowledge Base (ID: #{item.uploadResult?.document_id}).
                            </span>
                            {item.uploadResult?.peringatan?.kode && (
                              <PeringatanIsiAlert
                                kode={item.uploadResult.peringatan.kode}
                                pesan={item.uploadResult.peringatan.pesan}
                                konteks="hasil"
                                ringkas
                                testId="upload-hasil-peringatan"
                              />
                            )}
                          </div>
                        )}
                        {item.uploadStatus === 'duplicate' && (
                          <span className="text-amber-800" data-keterangan-duplikat>
                            {keteranganDuplikat(item.uploadResult)}
                          </span>
                        )}
                        {item.uploadStatus === 'failed' && (
                          <span className="text-red-700 font-medium">
                            {item.uploadError ||
                              item.uploadResult?.error ||
                              (item.uploadResult?.reason_code ? labelAlasanGagal(item.uploadResult.reason_code) : null) ||
                              'Penolakan sistem peladen.'}
                          </span>
                        )}
                        {item.uploadStatus === 'uploading' && (
                          <span className="text-gray-400">Mengunggah ke backend & ekstraksi teks PDF...</span>
                        )}
                        {item.uploadStatus === 'pending' && (
                          <span className="text-gray-400">Menunggu slot pengerjaan paralel...</span>
                        )}
                      </td>

                      <td className="py-3.5 px-4 text-right">
                        {item.uploadStatus === 'success' && item.uploadResult?.document_id && (
                          <Link
                            to={`/knowledge/detail/${item.uploadResult.document_id}`}
                            className="inline-flex items-center text-xs font-semibold text-red-700 hover:text-red-800 underline underline-offset-2"
                          >
                            Buka Dokumen #{item.uploadResult.document_id}
                            <ExternalLink size={12} className="ml-1" />
                          </Link>
                        )}
                        {item.uploadStatus === 'duplicate' &&
                          item.uploadResult?.duplicate_of_document_id &&
                          duplikatDraf(item.uploadResult) &&
                          item.uploadResult.duplikat_aktif !== false && (
                          // Draf dibuka di Analisa Regulasi; draf nonaktif tidak diberi tombol (akan berujung "Dokumen tidak aktif")
                          <Link
                            to={`/analisa?documentId=${item.uploadResult.duplicate_of_document_id}&stage=summary`}
                            className="inline-flex items-center text-xs font-semibold text-amber-700 hover:text-amber-800 underline underline-offset-2"
                          >
                            Buka Draft Analisa #{item.uploadResult.duplicate_of_document_id}
                            <ExternalLink size={12} className="ml-1" />
                          </Link>
                        )}
                        {item.uploadStatus === 'duplicate' &&
                          item.uploadResult?.duplicate_of_document_id &&
                          !duplikatDraf(item.uploadResult) && (
                          <Link
                            to={`/knowledge/detail/${item.uploadResult.duplicate_of_document_id}`}
                            className="inline-flex items-center text-xs font-semibold text-amber-700 hover:text-amber-800 underline underline-offset-2"
                          >
                            Buka Pembanding #{item.uploadResult.duplicate_of_document_id}
                            <ExternalLink size={12} className="ml-1" />
                          </Link>
                        )}
                        {item.uploadStatus === 'failed' && (
                          <span className="text-xs text-gray-400">-</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* RIWAYAT DI TAHAP HASIL */}
          <ManualUploadJobHistory refreshTrigger={historyRefreshTrigger} />
        </div>
      )}
    </div>
  );
}
