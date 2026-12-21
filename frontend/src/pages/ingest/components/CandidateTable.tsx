import { 
  ExternalLink, 
  Search, 
  AlertCircle, 
  AlertTriangle,
  Info,
  X,
  ChevronLeft, 
  ChevronRight, 
  Loader2, 
  Filter
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { getScanCandidates } from '../../../lib/ingestApi';
import type { 
  CandidateResponse, 
  ScanSummaryCount, 
  RejectedSelection 
} from '../../../lib/ingestApi';
import { formatFileSize } from '../../../lib/api';
import { 
  getMatchStatusLabel, 
  getDocKindLabel,
  getStatusKeberlakuanLabel, 
  getStatusKeberlakuanBadgeClass, 
  getMatchStatusBadgeClass 
} from '../labels';

const NON_UTAMA_DOC_KINDS = new Set(['abstrak', 'faq', 'lampiran', 'non_regulasi']);

const kosong = (v: string | number | null | undefined) => v === null || v === undefined || v === '';

/**
 * Metadata yang ditampilkan untuk satu kandidat. Kandidat "Sudah Ada" yang kolomnya kosong
 * (misalnya dari sinkron folder, yang hanya membaca nama berkas) diisi dari dokumen KB
 * yang cocok (`match_document`) agar kolom tidak tampil "-" (temuan UAT 1.12).
 */
function metadataKandidat(cand: CandidateResponse) {
  const kb = cand.match_status === 'sudah_ada' ? cand.match_document : null;
  const ambil = (dariKandidat: string | null | undefined, dariKb: string | null | undefined) =>
    !kosong(dariKandidat)
      ? { nilai: dariKandidat as string, dariKb: false }
      : !kosong(dariKb)
        ? { nilai: dariKb as string, dariKb: true }
        : null;
  const tahun = (tgl?: string | null, thn?: number | null) => tgl || (thn ? String(thn) : null);
  const statusKandidat =
    cand.status_keberlakuan && cand.status_keberlakuan !== 'tidak_diketahui' ? cand.status_keberlakuan : null;
  return {
    nomor: ambil(cand.regulation_number, kb?.regulation_number),
    jenis: ambil(cand.regulation_type, kb?.regulation_type),
    bidang: ambil(cand.bidang, kb?.bidang),
    tanggal: ambil(tahun(cand.release_date, cand.regulation_year), tahun(kb?.release_date, kb?.regulation_year)),
    keberlakuan: ambil(statusKandidat, kb?.status_keberlakuan) ?? { nilai: cand.status_keberlakuan ?? null, dariKb: false },
    idKb: kb?.id ?? null,
  };
}

/**
 * Layak dicentang "Pilih Semua Baru": hanya status Baru dan dokumen utama, sama dengan
 * select_all_new di backend (temuan UAT 1.8). "Mungkin Ada" tetap bisa dicentang manual.
 */
function isEligibleForSelectAllNew(cand: CandidateResponse): boolean {
  const kind = cand.doc_kind || 'utama';
  return cand.match_status === 'baru' && !NON_UTAMA_DOC_KINDS.has(kind);
}

/**
 * Jumlah kandidat yang layak "Pilih Semua Baru" (utama, berstatus Baru) tetapi belum tercentang,
 * dihitung dari seluruh hasil scan (bukan hanya halaman aktif). Ringkasan scan tidak memuat angka
 * ini karena "Baru" ikut menghitung abstrak/FAQ/lampiran, jadi diambil dari daftar kandidat
 * yang belum tercentang lalu disaring dengan aturan yang sama dengan backend.
 */
async function hitungLayakBelumDipilih(scanId: number, signal: AbortSignal): Promise<number> {
  const BATAS = 200;
  let jumlah = 0;
  for (let skip = 0; ; skip += BATAS) {
    const res = await getScanCandidates(scanId, { match_status: 'baru', selected: false, skip, limit: BATAS }, signal);
    jumlah += res.items.filter(isEligibleForSelectAllNew).length;
    if (skip + BATAS >= res.total) break;
  }
  return jumlah;
}

interface CandidateTableProps {
  /** ID sesi scan, dipakai untuk menghitung status checkbox header di seluruh hasil scan */
  scanId?: number | null;
  candidates: CandidateResponse[];
  summary?: ScanSummaryCount | null;
  total: number;
  skip: number;
  limit: number;
  onPageChange: (newSkip: number) => void;
  activeMatchTab: string;
  onMatchTabChange: (tab: string) => void;
  docKindFilter: string;
  onDocKindFilterChange: (kind: string) => void;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onToggleCandidate: (candidate: CandidateResponse) => void;
  onSelectAllNew: () => void;
  onSelectNone: () => void;
  isLoading?: boolean;
  isUpdatingSelection?: boolean;
  rejectedSelections?: RejectedSelection[];
  selectionError?: string | null;
  onDismissSelectionError?: () => void;
  candidateError?: string | null;
  onRetryCandidates?: () => void;
}

export default function CandidateTable({
  scanId = null,
  candidates,
  summary,
  total,
  skip,
  limit,
  onPageChange,
  activeMatchTab,
  onMatchTabChange,
  docKindFilter,
  onDocKindFilterChange,
  searchQuery,
  onSearchChange,
  onToggleCandidate,
  onSelectAllNew,
  onSelectNone,
  isLoading = false,
  isUpdatingSelection = false,
  rejectedSelections = [],
  selectionError = null,
  onDismissSelectionError,
  candidateError = null,
  onRetryCandidates,
}: CandidateTableProps) {
  const currentPage = Math.floor(skip / limit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));

  const totalCount = summary?.total ?? total;
  const baruCount = summary?.baru ?? 0;
  const sudahAdaCount = summary?.sudah_ada ?? 0;
  const mungkinAdaCount = summary?.mungkin_ada ?? 0;
  const terpilihCount = summary?.terpilih ?? 0;

  // Kandidat yang memenuhi syarat Select All Baru (berstatus Baru & bukan non-utama)
  const selectableOnPage = candidates.filter(isEligibleForSelectAllNew);
  const allSelectedOnPage =
    selectableOnPage.length > 0 && selectableOnPage.every((c) => c.selected);
  // Checkbox header tiga keadaan (retest UAT Fase 1-2): penuh bila tidak ada lagi kandidat layak
  // (utama, berstatus Baru) yang belum tercentang di SELURUH hasil scan; abstrak/FAQ/lampiran dan
  // Mungkin Ada tidak ikut syarat penuh karena "Pilih Semua Baru" memang tidak mencentangnya
  const [sisaLayak, setSisaLayak] = useState<{ kunci: string; jumlah: number } | null>(null);
  const kunciHitung = `${scanId}|${totalCount}|${terpilihCount}|${baruCount}|${mungkinAdaCount}`;
  useEffect(() => {
    if (!scanId || !summary) return;
    const ctrl = new AbortController();
    hitungLayakBelumDipilih(scanId, ctrl.signal)
      .then((jumlah) => setSisaLayak({ kunci: kunciHitung, jumlah }))
      .catch(() => {
        /* gagal menghitung: kembali ke perhitungan per halaman */
      });
    return () => ctrl.abort();
    // kunciHitung sudah mewakili perubahan scan & ringkasan yang relevan
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kunciHitung]);
  const sisaLayakTerkini = sisaLayak && sisaLayak.kunci === kunciHitung ? sisaLayak.jumlah : null;

  const adaTerpilih = summary ? terpilihCount > 0 : candidates.some((c) => c.selected);
  const headerPenuh =
    adaTerpilih && (sisaLayakTerkini !== null ? sisaLayakTerkini === 0 : allSelectedOnPage);
  const headerSebagian = adaTerpilih && !headerPenuh;
  const canSelectAllNew = summary ? baruCount > 0 : selectableOnPage.length > 0;
  const noNewCandidatesAvailable =
    !isLoading && !candidateError && totalCount > 0 && baruCount === 0;
  const hasNonUtamaOnPage = candidates.some((c) => NON_UTAMA_DOC_KINDS.has(c.doc_kind || 'utama'));
  const emptyMessage =
    totalCount === 0
      ? 'Tidak ada berkas PDF atau kandidat URL yang ditemukan pada alamat sumber ini.'
      : activeMatchTab === 'baru'
      ? 'Tidak ada kandidat URL berstatus Baru pada pemindaian ini.'
      : 'Tidak ada kandidat regulasi yang cocok dengan filter atau kata kunci.';

  return (
    <div className="space-y-4">
      {/* Selection error banner if PATCH /selection fails */}
      {selectionError && (
        <div
          role="alert"
          className="p-3 bg-red-50 border border-red-200 rounded-xl flex items-start justify-between gap-2 text-xs text-red-700"
        >
          <div className="flex items-start gap-2">
            <AlertCircle size={16} className="text-red-600 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold block">Gagal menyimpan pilihan kandidat</span>
              <span>{selectionError}</span>
            </div>
          </div>
          {onDismissSelectionError && (
            <button
              type="button"
              onClick={onDismissSelectionError}
              aria-label="Tutup pesan galat pilihan"
              className="p-1 text-red-500 hover:text-red-700 rounded transition-colors cursor-pointer"
            >
              <X size={14} />
            </button>
          )}
        </div>
      )}

      {/* Rejected selection banner if any */}
      {rejectedSelections.length > 0 && (
        <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl flex items-start text-xs text-amber-800">
          <AlertTriangle size={16} className="text-amber-600 mr-2 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Beberapa dokumen tidak dapat dicentang:</span>
            <ul className="list-disc list-inside mt-1 space-y-0.5">
              {rejectedSelections.map((rej) => (
                <li key={rej.id}>
                  Kandidat #{rej.id}: {rej.reason === 'sudah_ada' ? 'Dokumen sudah ada di Knowledge Base' : rej.reason}
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {/* Empty / no new URL notice */}
      {noNewCandidatesAvailable && (
        <div className="p-3 bg-blue-50/70 border border-blue-200 rounded-xl flex items-start gap-2 text-xs text-blue-800">
          <Info size={16} className="text-blue-600 shrink-0 mt-0.5" />
          <span>
            {mungkinAdaCount > 0
              ? 'Tidak ada kandidat berstatus Baru pada pemindaian ini. Anda masih dapat meninjau kandidat berstatus Mungkin Ada (berpotensi cocok dengan KB) dan mencentangnya secara manual.'
              : 'Tidak ada kandidat URL berstatus Baru pada pemindaian ini; seluruh berkas yang ditemukan sudah tersedia di Knowledge Base.'}
          </span>
        </div>
      )}

      {/* Penjelasan aturan Select All jika ada lampiran/non-utama atau Mungkin Ada */}
      {!isLoading && !candidateError && (hasNonUtamaOnPage || mungkinAdaCount > 0) && (
        <div className="px-3 py-2 bg-gray-50 border border-gray-200 rounded-lg flex items-start gap-2 text-[11px] text-gray-600">
          <Info size={14} className="text-gray-400 shrink-0 mt-0.5" />
          <span>
            <strong>Pilih Semua Baru</strong> hanya mencentang dokumen regulasi utama yang belum ada di KB (berkas non-utama seperti lampiran/abstrak/FAQ serta status <em>Sudah Ada</em> dan <em>Mungkin Ada</em> dikecualikan secara otomatis; berkas non-utama dan <em>Mungkin Ada</em> tetap dapat dicentang manual).
          </span>
        </div>
      )}

      {/* Top Filter Tabs & Quick Action Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-2 border-b border-gray-200">
        {/* Filter Tabs by Match Status */}
        <div className="flex items-center space-x-1 sm:space-x-2 overflow-x-auto pb-1 sm:pb-0">
          <button
            type="button"
            onClick={() => onMatchTabChange('all')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all flex items-center ${
              activeMatchTab === 'all'
                ? 'bg-red-700 text-white shadow-xs'
                : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
            }`}
          >
            Semua
            <span
              className={`ml-1.5 px-1.5 py-0.2 rounded-full text-[10px] ${
                activeMatchTab === 'all' ? 'bg-red-800 text-white' : 'bg-white text-gray-600'
              }`}
            >
              {totalCount}
            </span>
          </button>

          <button
            type="button"
            onClick={() => onMatchTabChange('baru')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all flex items-center ${
              activeMatchTab === 'baru'
                ? 'bg-blue-600 text-white shadow-xs'
                : 'bg-blue-50 text-blue-700 hover:bg-blue-100'
            }`}
          >
            Baru
            <span
              className={`ml-1.5 px-1.5 py-0.2 rounded-full text-[10px] ${
                activeMatchTab === 'baru' ? 'bg-blue-700 text-white' : 'bg-white text-blue-700'
              }`}
            >
              {baruCount}
            </span>
          </button>

          <button
            type="button"
            onClick={() => onMatchTabChange('sudah_ada')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all flex items-center ${
              activeMatchTab === 'sudah_ada'
                ? 'bg-gray-700 text-white shadow-xs'
                : 'bg-gray-100 text-gray-700 hover:bg-gray-200'
            }`}
          >
            Sudah Ada
            <span
              className={`ml-1.5 px-1.5 py-0.2 rounded-full text-[10px] ${
                activeMatchTab === 'sudah_ada' ? 'bg-gray-800 text-white' : 'bg-white text-gray-600'
              }`}
            >
              {sudahAdaCount}
            </span>
          </button>

          <button
            type="button"
            onClick={() => onMatchTabChange('mungkin_ada')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-all flex items-center ${
              activeMatchTab === 'mungkin_ada'
                ? 'bg-amber-600 text-white shadow-xs'
                : 'bg-amber-50 text-amber-700 hover:bg-amber-100'
            }`}
          >
            Mungkin Ada
            <span
              className={`ml-1.5 px-1.5 py-0.2 rounded-full text-[10px] ${
                activeMatchTab === 'mungkin_ada' ? 'bg-amber-700 text-white' : 'bg-white text-amber-700'
              }`}
            >
              {mungkinAdaCount}
            </span>
          </button>
        </div>

        {/* Quick Selection Buttons & Terpilih Counter */}
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {isUpdatingSelection ? (
            <span className="inline-flex items-center text-xs font-medium text-red-700 mr-1">
              <Loader2 size={13} className="animate-spin mr-1.5" />
              Menyimpan pilihan...
            </span>
          ) : (
            <span className="text-xs font-medium text-gray-600 mr-1">
              Terpilih: <strong className="text-gray-900">{terpilihCount}</strong> berkas
            </span>
          )}
          <button
            type="button"
            disabled={isUpdatingSelection || !canSelectAllNew}
            onClick={onSelectAllNew}
            className="px-2.5 py-1 text-xs font-semibold text-blue-700 bg-blue-50 border border-blue-200 hover:bg-blue-100 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            Pilih Semua Baru
          </button>
          <button
            type="button"
            disabled={isUpdatingSelection || terpilihCount === 0}
            onClick={onSelectNone}
            className="px-2.5 py-1 text-xs font-semibold text-gray-600 bg-gray-100 border border-gray-200 hover:bg-gray-200 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
          >
            Hapus Centang
          </button>
        </div>
      </div>

      {/* Search & Doc Kind Filters */}
      <div className="flex flex-col sm:flex-row items-center gap-3">
        <div className="relative flex-1 w-full">
          <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none">
            <Search size={14} className="text-gray-400" />
          </div>
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Cari nama regulasi, nomor, atau topik..."
            className="block w-full pl-9 pr-3 py-2 border border-gray-300 rounded-lg text-xs focus:ring-2 focus:ring-red-500/20 focus:border-red-500 bg-white"
          />
        </div>

        <div className="flex items-center gap-2 w-full sm:w-auto min-w-0">
          <label className="text-xs font-medium text-gray-600 shrink-0 flex items-center">
            <Filter size={13} className="mr-1 text-gray-400" />
            Jenis:
          </label>
          <select
            value={docKindFilter}
            onChange={(e) => onDocKindFilterChange(e.target.value)}
            className="min-w-0 flex-1 sm:flex-none py-1.5 px-2.5 border border-gray-300 rounded-lg text-xs bg-white focus:ring-2 focus:ring-red-500/20 focus:border-red-500"
          >
            <option value="all">Semua Jenis Berkas</option>
            <option value="utama">Peraturan Utama</option>
            <option value="lampiran">Lampiran</option>
            <option value="perubahan">Peraturan Perubahan</option>
            <option value="pencabutan">Peraturan Pencabutan</option>
          </select>
        </div>
      </div>

      {/* Main Candidate List (Mobile Cards + Desktop Table) */}
      <div className="border border-gray-200 rounded-xl overflow-hidden bg-white shadow-2xs">
        {/* Shared loading / error / empty panel for mobile & non-table states */}
        {candidateError ? (
          <div className="py-10 px-4 text-center text-xs text-red-700 space-y-2">
            <AlertCircle size={24} className="text-red-500 mx-auto" />
            <p className="font-semibold">Gagal memuat daftar kandidat URL</p>
            <p className="text-red-600 max-w-md mx-auto">{candidateError}</p>
            {onRetryCandidates && (
              <button
                type="button"
                onClick={onRetryCandidates}
                className="mt-1 px-3 py-1.5 bg-red-700 hover:bg-red-800 text-white rounded-lg font-semibold text-xs transition-colors cursor-pointer"
              >
                Coba Lagi
              </button>
            )}
          </div>
        ) : (
          <>
            {/* Mobile Cards (< md) */}
            <div className="md:hidden divide-y divide-gray-100">
              {isLoading ? (
                <div className="py-10 text-center text-xs text-gray-500">
                  <Loader2 size={24} className="animate-spin text-red-600 mx-auto mb-2" />
                  Memuat daftar kandidat...
                </div>
              ) : candidates.length === 0 ? (
                <div className="py-10 px-4 text-center text-xs text-gray-500">
                  <AlertCircle size={24} className="text-gray-400 mx-auto mb-2" />
                  {emptyMessage}
                </div>
              ) : (
                candidates.map((cand) => {
                  const isSudahAda = cand.match_status === 'sudah_ada';
                  const meta = metadataKandidat(cand);
                  const title = cand.document_title || cand.filename;
                  const targetUrl = cand.url || cand.detail_url || '';

                  return (
                    <div
                      key={cand.id}
                      className={`p-3.5 space-y-2 text-xs transition-colors ${
                        cand.selected ? 'bg-red-50/20' : ''
                      } ${isSudahAda ? 'opacity-80 bg-gray-50/50' : ''}`}
                    >
                      <div className="flex items-start gap-2.5">
                        <input
                          type="checkbox"
                          aria-label={`Pilih ${title}`}
                          checked={cand.selected}
                          disabled={isSudahAda || isUpdatingSelection}
                          title={
                            isSudahAda
                              ? 'URL sudah ada di Knowledge Base dan tidak dapat dipilih'
                              : undefined
                          }
                          onChange={() => onToggleCandidate(cand)}
                          className="mt-0.5 rounded border-gray-300 text-red-600 focus:ring-red-500 h-4 w-4 shrink-0 cursor-pointer disabled:opacity-30 disabled:cursor-not-allowed"
                        />
                        <div className="min-w-0 flex-1 space-y-1">
                          <div className="flex flex-wrap items-start justify-between gap-1.5">
                            <span className="min-w-0 flex-1 font-semibold text-gray-900 break-words">
                              {title}
                            </span>
                            <span
                              className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border shrink-0 whitespace-nowrap ${getMatchStatusBadgeClass(
                                cand.match_status
                              )}`}
                            >
                              {getMatchStatusLabel(cand.match_status)}
                            </span>
                          </div>

                          {targetUrl && (
                            <a
                              href={targetUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              title={targetUrl}
                              className="inline-flex items-start gap-1 text-[11px] text-gray-600 hover:text-red-700 transition-colors font-mono break-all"
                            >
                              <span>{targetUrl}</span>
                              <ExternalLink size={10} className="mt-0.5 shrink-0" />
                            </a>
                          )}

                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-500">
                            {meta.nomor && <span>No: {meta.nomor.nilai}</span>}
                            {meta.jenis && <span>Jenis: {meta.jenis.nilai}</span>}
                            {meta.bidang && <span>Bidang: {meta.bidang.nilai}</span>}
                            {meta.tanggal && <span>Tanggal: {meta.tanggal.nilai}</span>}
                            {NON_UTAMA_DOC_KINDS.has(cand.doc_kind || 'utama') && (
                              <span className="px-1.5 py-0.2 bg-gray-100 text-gray-600 border border-gray-200 rounded text-[10px]">
                                {getDocKindLabel(cand.doc_kind)}
                              </span>
                            )}
                            <span>{formatFileSize(cand.size_bytes)}</span>
                          </div>

                          {isSudahAda && cand.match_document && (
                            <div className="text-[11px] text-gray-500 bg-gray-100/80 px-2 py-1 rounded border border-gray-200 break-words">
                              Sudah ada di KB:{' '}
                              <a
                                href={`#/knowledge/detail/${cand.match_document.id}`}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="font-medium text-red-700 hover:underline"
                              >
                                #{cand.match_document.id}{' '}
                                {cand.match_document.regulation_number || cand.match_document.title}
                              </a>
                            </div>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>

            {/* Desktop Table (>= md) */}
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-gray-50/80 border-b border-gray-200 text-gray-600 text-[11px] font-bold uppercase tracking-wider">
                    <th className="py-3 px-3.5 w-10 text-center">
                      <input
                        type="checkbox"
                        aria-label="Pilih semua kandidat baru"
                        title={summary ? `${terpilihCount} dari ${totalCount} kandidat terpilih` : undefined}
                        ref={(el) => {
                          if (el) el.indeterminate = headerSebagian;
                        }}
                        checked={headerPenuh}
                        disabled={isUpdatingSelection || !canSelectAllNew}
                        onChange={() => {
                          if (headerPenuh) {
                            onSelectNone();
                          } else {
                            onSelectAllNew();
                          }
                        }}
                        className="rounded border-gray-300 text-red-600 focus:ring-red-500 h-3.5 w-3.5 cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                      />
                    </th>
                    <th className="py-3 px-3 min-w-[280px] max-w-[380px]">Judul &amp; Alamat URL</th>
                    <th className="py-3 px-3 min-w-[120px]">Nomor</th>
                    <th className="py-3 px-3 w-20">Jenis</th>
                    <th className="py-3 px-3 w-28">Bidang</th>
                    <th className="py-3 px-3 w-24">Tanggal</th>
                    <th className="py-3 px-3 w-24">Keberlakuan</th>
                    <th className="py-3 px-3 w-20">Ukuran</th>
                    <th className="py-3 px-3 w-28">Status KB</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 text-xs">
                  {isLoading ? (
                    <tr>
                      <td colSpan={9} className="py-12 text-center text-gray-500">
                        <Loader2 size={24} className="animate-spin text-red-600 mx-auto mb-2" />
                        Memuat daftar kandidat...
                      </td>
                    </tr>
                  ) : candidates.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="py-10 text-center text-gray-500">
                        <AlertCircle size={24} className="text-gray-400 mx-auto mb-2" />
                        {emptyMessage}
                      </td>
                    </tr>
                  ) : (
                    candidates.map((cand) => {
                      const isSudahAda = cand.match_status === 'sudah_ada';
                      const meta = metadataKandidat(cand);
                      const judulKb = meta.idKb ? `Diambil dari dokumen KB #${meta.idKb}` : undefined;
                      const title = cand.document_title || cand.filename;
                      const targetUrl = cand.url || cand.detail_url || '';

                      return (
                        <tr
                          key={cand.id}
                          className={`hover:bg-gray-50/80 transition-colors ${
                            cand.selected ? 'bg-red-50/20' : ''
                          } ${isSudahAda ? 'opacity-80 bg-gray-50/40' : ''}`}
                        >
                          {/* Checkbox */}
                          <td className="py-3 px-3.5 text-center align-top">
                            <input
                              type="checkbox"
                              aria-label={`Pilih ${title}`}
                              checked={cand.selected}
                              disabled={isSudahAda || isUpdatingSelection}
                              title={
                                isSudahAda
                                  ? 'URL sudah ada di Knowledge Base dan tidak dapat dipilih'
                                  : undefined
                              }
                              onChange={() => onToggleCandidate(cand)}
                              className="rounded border-gray-300 text-red-600 focus:ring-red-500 h-3.5 w-3.5 cursor-pointer disabled:opacity-30 disabled:cursor-not-allowed mt-0.5"
                            />
                          </td>

                          {/* Judul & Alamat URL */}
                          <td className="py-3 px-3 max-w-[380px]">
                            <div className="font-semibold text-gray-900 line-clamp-2" title={title}>
                              {title}
                            </div>

                            {targetUrl && (
                              <a
                                href={targetUrl}
                                target="_blank"
                                rel="noopener noreferrer"
                                title={targetUrl}
                                className="mt-1 inline-flex items-start gap-1 text-[11px] text-gray-600 hover:text-red-700 transition-colors font-mono break-all"
                              >
                                <span className="line-clamp-2">{targetUrl}</span>
                                <ExternalLink size={10} className="mt-0.5 shrink-0" />
                              </a>
                            )}

                            <div className="flex flex-wrap items-center gap-2 mt-1">
                              {cand.filename && cand.filename !== targetUrl && (
                                <span
                                  className="text-[10px] text-gray-400 font-mono truncate max-w-[240px]"
                                  title={cand.filename}
                                >
                                  {cand.filename}
                                </span>
                              )}

                              {NON_UTAMA_DOC_KINDS.has(cand.doc_kind || 'utama') && (
                                <span className="inline-flex items-center text-[10px] text-gray-600 bg-gray-100 px-1.5 py-0.2 rounded border border-gray-200">
                                  {getDocKindLabel(cand.doc_kind)}
                                </span>
                              )}

                              {cand.match_warning && (
                                <span className="inline-flex items-center text-[10px] text-amber-700 bg-amber-50 px-1.5 py-0.2 rounded border border-amber-200">
                                  <AlertTriangle size={10} className="mr-0.5" />
                                  {cand.match_warning}
                                </span>
                              )}
                            </div>

                            {/* Dokumen pembanding jika sudah ada */}
                            {isSudahAda && cand.match_document && (
                              <div className="mt-1 text-[11px] text-gray-500 bg-gray-100/80 px-2 py-0.5 rounded border border-gray-200 inline-block">
                                Sudah ada di KB:{' '}
                                <a
                                  href={`#/knowledge/detail/${cand.match_document.id}`}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="font-medium text-red-700 hover:underline"
                                >
                                  #{cand.match_document.id}{' '}
                                  {cand.match_document.regulation_number || cand.match_document.title}
                                </a>
                              </div>
                            )}
                          </td>

                          {/* Nomor */}
                          <td className="py-3 px-3 text-gray-700 font-medium" title={meta.nomor?.dariKb ? judulKb : undefined}>
                            {meta.nomor?.nilai || '-'}
                          </td>

                          {/* Jenis */}
                          <td className="py-3 px-3" title={meta.jenis?.dariKb ? judulKb : undefined}>
                            <span className="font-semibold text-gray-800">
                              {meta.jenis?.nilai || '-'}
                            </span>
                          </td>

                          {/* Bidang */}
                          <td className="py-3 px-3 text-gray-600" title={meta.bidang?.dariKb ? judulKb : undefined}>
                            {meta.bidang?.nilai || '-'}
                          </td>

                          {/* Tanggal / Tahun */}
                          <td className="py-3 px-3 text-gray-600 whitespace-nowrap" title={meta.tanggal?.dariKb ? judulKb : undefined}>
                            {meta.tanggal?.nilai || '-'}
                          </td>

                          {/* Status Keberlakuan */}
                          <td className="py-3 px-3 whitespace-nowrap" title={meta.keberlakuan.dariKb ? judulKb : undefined}>
                            <span
                              className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border ${getStatusKeberlakuanBadgeClass(
                                meta.keberlakuan.nilai
                              )}`}
                            >
                              {getStatusKeberlakuanLabel(meta.keberlakuan.nilai)}
                            </span>
                          </td>

                          {/* Ukuran */}
                          <td className="py-3 px-3 text-gray-600 font-mono text-[11px] whitespace-nowrap">
                            {formatFileSize(cand.size_bytes)}
                          </td>

                          {/* Status KB */}
                          <td className="py-3 px-3 whitespace-nowrap">
                            <span
                              className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border ${getMatchStatusBadgeClass(
                                cand.match_status
                              )}`}
                            >
                              {getMatchStatusLabel(cand.match_status)}
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </>
        )}

        {/* Pagination Footer */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-4 py-3 bg-gray-50/70 border-t border-gray-200 text-xs text-gray-600">
          <div>
            Menampilkan <span className="font-semibold text-gray-900">{candidates.length > 0 ? skip + 1 : 0}</span> sampai{' '}
            <span className="font-semibold text-gray-900">
              {Math.min(skip + candidates.length, total)}
            </span>{' '}
            dari <span className="font-semibold text-gray-900">{total}</span> berkas
          </div>

          <div className="flex items-center space-x-2">
            <button
              type="button"
              disabled={currentPage <= 1 || isLoading}
              onClick={() => onPageChange(Math.max(0, skip - limit))}
              aria-label="Halaman sebelumnya"
              className="p-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-gray-700 disabled:opacity-40 transition-colors cursor-pointer"
            >
              <ChevronLeft size={14} />
            </button>
            <span className="font-medium text-gray-700">
              Halaman {currentPage} dari {totalPages}
            </span>
            <button
              type="button"
              disabled={currentPage >= totalPages || isLoading}
              onClick={() => onPageChange(skip + limit)}
              aria-label="Halaman berikutnya"
              className="p-1.5 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-gray-700 disabled:opacity-40 transition-colors cursor-pointer"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
