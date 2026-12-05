import React, { useState, useRef, useEffect } from 'react';
import { X, Globe, Cloud, Loader2, AlertCircle } from 'lucide-react';
import type { ScrapingSourceResponse, ScrapingSourceCreate, ScrapingSourceUpdate } from '../../../lib/ingestApi';
import { ApiError } from '../../../lib/api';
import { formatIngestApiError } from '../labels';

interface SourceFormModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (data: ScrapingSourceCreate | ScrapingSourceUpdate) => Promise<void>;
  initialData?: ScrapingSourceResponse | null;
  mode?: 'create' | 'edit';
}

function validateSourceUrlClient(
  rawUrl: string,
  sourceType: 'situs_web' | 'onedrive_public'
): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) return 'Alamat URL sumber wajib diisi.';
  if (/\s/.test(trimmed)) return 'URL tidak boleh mengandung spasi.';

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return 'Format URL tidak valid. Pastikan diawali http:// atau https:// dan memiliki domain yang benar.';
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    return 'URL harus diawali dengan protokol http:// atau https://.';
  }
  if (!parsed.hostname || !parsed.hostname.includes('.')) {
    return 'URL harus memiliki domain yang valid (misal: https://contoh.go.id/).';
  }

  if (sourceType === 'onedrive_public') {
    if (parsed.protocol !== 'https:') {
      return 'URL OneDrive Publik harus menggunakan protokol https://.';
    }
    const host = parsed.hostname.toLowerCase();
    if (
      host !== 'onedrive.live.com' &&
      host !== '1drv.ms' &&
      !host.endsWith('.sharepoint.com')
    ) {
      return 'Host URL OneDrive harus berupa onedrive.live.com, 1drv.ms, atau *.sharepoint.com.';
    }
  }

  return null;
}

export default function SourceFormModal({
  isOpen,
  onClose,
  onSubmit,
  initialData,
  mode = 'create',
}: SourceFormModalProps) {
  const [name, setName] = useState(initialData?.name || '');
  const [url, setUrl] = useState(initialData?.url || initialData?.address || '');
  const [sourceType, setSourceType] = useState<'situs_web' | 'onedrive_public'>(
    initialData?.source_type === 'onedrive_public' ? 'onedrive_public' : 'situs_web'
  );
  const [crawlDepth, setCrawlDepth] = useState<number>(initialData?.crawl_depth || 1);
  const [accessClassification, setAccessClassification] = useState<'publik' | 'non_publik'>(
    initialData?.default_access_classification === 'non_publik' ? 'non_publik' : 'publik'
  );
  const [isActive, setIsActive] = useState<boolean>(initialData?.is_active ?? true);

  const [urlError, setUrlError] = useState<string | null>(null);
  const [nameError, setNameError] = useState<string | null>(null);
  const [generalError, setGeneralError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const isSubmittingRef = useRef<boolean>(false);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isSubmittingRef.current) {
        onClose();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (isSubmittingRef.current || isSubmitting) return;

    setUrlError(null);
    setNameError(null);
    setGeneralError(null);

    if (!name.trim()) {
      setNameError('Nama sumber wajib diisi.');
      return;
    }

    const clientUrlErr = validateSourceUrlClient(url, sourceType);
    if (clientUrlErr) {
      setUrlError(clientUrlErr);
      return;
    }

    isSubmittingRef.current = true;
    setIsSubmitting(true);
    try {
      const payload: ScrapingSourceCreate = {
        name: name.trim(),
        url: url.trim(),
        source_type: sourceType,
        crawl_depth: crawlDepth,
        recursive: true,
        default_access_classification: accessClassification,
        default_document_role: 'corpus_eksisting',
        is_active: isActive,
      };

      await onSubmit(payload);
      onClose();
    } catch (err: unknown) {
      const readableMsg = formatIngestApiError(
        err,
        mode === 'edit'
          ? 'Gagal memperbarui sumber regulasi. Silakan coba kembali.'
          : 'Gagal menambahkan sumber regulasi. Silakan coba kembali.'
      );

      if (err instanceof ApiError) {
        const detailStr = typeof err.detail === 'string' ? err.detail : '';
        const combined = `${err.message || ''} ${detailStr}`.toLowerCase();

        if (
          combined.includes('url') ||
          combined.includes('alamat') ||
          combined.includes('terdaftar') ||
          combined.includes('protokol') ||
          combined.includes('domain') ||
          combined.includes('host') ||
          combined.includes('ssrf') ||
          combined.includes('onedrive')
        ) {
          setUrlError(readableMsg);
        } else if (combined.includes('nama') || combined.includes('name')) {
          setNameError(readableMsg);
        } else {
          setGeneralError(readableMsg);
        }
      } else {
        setGeneralError(readableMsg);
      }
    } finally {
      isSubmittingRef.current = false;
      setIsSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="source-form-modal-title"
      className="fixed inset-0 z-50 overflow-y-auto bg-black/50 backdrop-blur-sm flex items-start sm:items-center justify-center p-4"
    >
      <div className="bg-white rounded-xl shadow-xl max-w-lg w-full max-h-[90vh] overflow-y-auto border border-gray-100 animate-in fade-in zoom-in-95 duration-200 my-auto">
        {/* Header */}
        <div className="flex items-center justify-between px-5 sm:px-6 py-4 border-b border-gray-100 bg-gray-50/50 sticky top-0 z-10">
          <div>
            <h3 id="source-form-modal-title" className="text-lg font-bold text-gray-900">
              {mode === 'edit' ? 'Ubah Sumber Regulasi' : 'Tambah Sumber Regulasi'}
            </h3>
            <p className="text-xs text-gray-500 mt-0.5">
              Daftarkan URL situs portal atau folder OneDrive publik sebagai target crawling.
            </p>
          </div>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onClose}
            aria-label="Tutup modal sumber"
            className="text-gray-400 hover:text-gray-600 p-1.5 rounded-lg hover:bg-gray-100 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <X size={18} />
          </button>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSubmit} noValidate className="p-5 sm:p-6 space-y-5">
          {generalError && (
            <div className="p-3 bg-red-50 border border-red-200 rounded-lg flex items-start text-xs text-red-700">
              <AlertCircle size={16} className="text-red-500 mr-2 shrink-0 mt-0.5" />
              <span>{generalError}</span>
            </div>
          )}

          {/* Nama Sumber */}
          <div>
            <label className="block text-sm font-medium text-gray-900 mb-1">
              Nama Sumber <span className="text-red-600">*</span>
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (nameError) setNameError(null);
              }}
              placeholder="Contoh: JDIH Kementerian ESDM"
              className={`block w-full px-3.5 py-2.5 border rounded-lg text-sm transition-colors focus:outline-none focus:ring-2 ${
                nameError
                  ? 'border-red-300 focus:ring-red-500/20 focus:border-red-500 bg-red-50/30'
                  : 'border-gray-300 focus:ring-red-500/20 focus:border-red-500'
              }`}
            />
            {nameError && (
              <p className="mt-1.5 text-xs text-red-600 font-medium flex items-center">
                <AlertCircle size={12} className="mr-1 shrink-0" />
                {nameError}
              </p>
            )}
          </div>

          {/* Jenis Sumber */}
          <div>
            <label className="block text-sm font-medium text-gray-900 mb-1.5">
              Jenis Sumber <span className="text-red-600">*</span>
            </label>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => {
                  setSourceType('situs_web');
                  if (urlError) setUrlError(null);
                }}
                className={`flex items-center justify-center p-3 rounded-lg border text-sm font-medium transition-all disabled:opacity-50 cursor-pointer ${
                  sourceType === 'situs_web'
                    ? 'border-red-600 bg-red-50/50 text-red-700 ring-1 ring-red-600'
                    : 'border-gray-200 bg-white text-gray-700 hover:border-gray-300'
                }`}
              >
                <Globe size={16} className="mr-2 text-red-600" />
                Situs Web (HTML)
              </button>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => {
                  setSourceType('onedrive_public');
                  if (urlError) setUrlError(null);
                }}
                className={`flex items-center justify-center p-3 rounded-lg border text-sm font-medium transition-all disabled:opacity-50 cursor-pointer ${
                  sourceType === 'onedrive_public'
                    ? 'border-red-600 bg-red-50/50 text-red-700 ring-1 ring-red-600'
                    : 'border-gray-200 bg-white text-gray-700 hover:border-gray-300'
                }`}
              >
                <Cloud size={16} className="mr-2 text-blue-600" />
                OneDrive Publik
              </button>
            </div>
          </div>

          {/* URL Sumber */}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-1 mb-1">
              <label htmlFor="source-url-input" className="block text-sm font-medium text-gray-900">
                Alamat URL Sumber <span className="text-red-600">*</span>
              </label>
              <span className="text-xs text-gray-400">
                {sourceType === 'onedrive_public'
                  ? 'Wajib diawali https://'
                  : 'Harus diawali http:// atau https://'}
              </span>
            </div>
            <input
              id="source-url-input"
              type="text"
              required
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                if (urlError) setUrlError(null);
              }}
              placeholder={
                sourceType === 'situs_web'
                  ? 'https://ojk.go.id/id/regulasi/default.aspx'
                  : 'https://oneojk-my.sharepoint.com/:f:/...'
              }
              className={`block w-full px-3.5 py-2.5 border rounded-lg text-sm transition-colors focus:outline-none focus:ring-2 font-mono ${
                urlError
                  ? 'border-red-400 focus:ring-red-500/20 focus:border-red-500 bg-red-50/40 text-red-900'
                  : 'border-gray-300 focus:ring-red-500/20 focus:border-red-500'
              }`}
            />
            {sourceType === 'situs_web' ? (
              <p className="mt-1.5 text-xs text-gray-500 leading-relaxed">
                Isi alamat halaman yang memuat daftar dokumen. Agar halaman di bawah jalur itu ikut dipindai, akhiri
                dengan <code className="px-1 py-0.5 bg-gray-100 rounded text-gray-700 font-mono">/</code> atau{' '}
                <code className="px-1 py-0.5 bg-gray-100 rounded text-gray-700 font-mono">/*</code> (keduanya sama;
                sistem menyimpannya sebagai <code className="px-1 py-0.5 bg-gray-100 rounded text-gray-700 font-mono">/</code>).
                Contoh portal regulasi OJK:{' '}
                <span className="font-mono text-gray-700 break-all">https://ojk.go.id/id/regulasi/*</span>. Pemindaian tetap
                mengikuti batas kedalaman dan jumlah halaman yang dipilih.
              </p>
            ) : (
              <p className="mt-1.5 text-xs text-gray-500 leading-relaxed">
                Masukkan tautan berbagi folder publik OneDrive atau SharePoint yang valid dan
                berawalan <span className="font-mono text-gray-700">https://</span>.
              </p>
            )}
            {urlError && (
              <p role="alert" className="mt-1.5 text-xs text-red-600 font-semibold flex items-start">
                <AlertCircle size={14} className="mr-1 shrink-0 mt-0.5" />
                <span>{urlError}</span>
              </p>
            )}
          </div>

          {/* Kedalaman Crawling & Klasifikasi Akses */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-900 mb-1">
                Kedalaman Crawling
              </label>
              <select
                value={crawlDepth}
                onChange={(e) => setCrawlDepth(Number(e.target.value))}
                className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-red-500/20 focus:border-red-500 bg-white"
              >
                <option value={1}>1 Level (Halaman Ini Saja)</option>
                <option value={2}>2 Level (Rekomendasi)</option>
                <option value={3}>3 Level (Pencarian Mendalam)</option>
                <option value={4}>4 Level (Sangat Dalam)</option>
                <option value={5}>5 Level (Maksimal)</option>
              </select>
              <p className="text-[11px] text-gray-500 mt-1">
                {crawlDepth === 1
                  ? 'Hanya memindai tautan PDF langsung pada halaman awal.'
                  : crawlDepth === 2
                  ? 'Menelusuri 1 tautan cabang di dalam situs (direkomendasikan).'
                  : 'Menelusuri sub-cabang bertingkat (proses lebih lama).'}
              </p>
            </div>

            <div>
              <label className="block text-sm font-medium text-gray-900 mb-1">
                Klasifikasi Akses Default
              </label>
              <select
                value={accessClassification}
                onChange={(e) => setAccessClassification(e.target.value as 'publik' | 'non_publik')}
                className="block w-full py-2.5 px-3 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-red-500/20 focus:border-red-500 bg-white"
              >
                <option value="publik">Publik (Terbuka)</option>
                <option value="non_publik">Non-Publik (Internal)</option>
              </select>
              <p className="text-[11px] text-gray-500 mt-1">
                Hak akses bawaan untuk dokumen hasil scraping.
              </p>
            </div>
          </div>

          {/* Status Aktif */}
          <div className="flex items-center justify-between pt-2 border-t border-gray-100">
            <div>
              <label className="text-sm font-medium text-gray-900 block">Status Sumber</label>
              <span className="text-xs text-gray-500">
                {isActive ? 'Aktif (tersedia untuk pemindaian)' : 'Nonaktif (disembunyikan dari pilihan)'}
              </span>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                type="checkbox"
                checked={isActive}
                onChange={(e) => setIsActive(e.target.checked)}
                className="sr-only peer"
              />
              <div className="w-11 h-6 bg-gray-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-gray-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-red-700"></div>
            </label>
          </div>

          {/* Footer Actions */}
          <div className="flex items-center justify-end space-x-3 pt-4 border-t border-gray-100">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 transition-colors disabled:opacity-50"
            >
              Batal
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="px-5 py-2 text-sm font-semibold text-white bg-red-700 hover:bg-red-800 rounded-lg shadow-sm transition-colors flex items-center disabled:opacity-50"
            >
              {isSubmitting && <Loader2 size={16} className="animate-spin mr-2" />}
              {mode === 'edit' ? 'Simpan Perubahan' : 'Tambah Sumber'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
