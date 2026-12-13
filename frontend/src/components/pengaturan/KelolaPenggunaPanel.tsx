import { useState, useEffect, useCallback } from 'react';
import {
  RefreshCw,
  Filter,
  Lock,
  UserCheck,
  UserX,
  Shield,
  Briefcase,
  Calendar,
  UserPlus,
  Pencil,
  CheckCircle2,
  X,
} from 'lucide-react';
import {
  getUsers,
  updateUser,
  extractSafeErrorMessage,
  type UserResponse,
} from '../../lib/adminApi';
import { getMe } from '../../lib/authApi';
import type { components } from '../../lib/openapi';
import { ErrorState } from '../ErrorState';
import { LoadingState } from '../LoadingState';
import { EmptyState } from '../EmptyState';
import DialogKonfirmasi from '../kategori/DialogKonfirmasi';
import FormPenggunaModal from './FormPenggunaModal';
import { OPSI_PERAN, labelPeran } from './peranPengguna';

type PeranOption = components['schemas']['PeranPengguna'] | '';

const ROLE_BADGE: Record<string, string> = {
  analis: 'bg-blue-50 text-blue-700 border-blue-200',
  admin_kb: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  admin_sistem: 'bg-purple-50 text-purple-700 border-purple-200',
  pilot_user: 'bg-amber-50 text-amber-700 border-amber-200',
};

export default function KelolaPenggunaPanel() {
  const [users, setUsers] = useState<UserResponse[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<unknown | null>(null);
  const [roleFilter, setRoleFilter] = useState<PeranOption>('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [usernameSaya, setUsernameSaya] = useState<string | null>(null);

  // Form tambah/ubah: undefined = tertutup, null = tambah, objek = ubah
  const [formPengguna, setFormPengguna] = useState<UserResponse | null | undefined>(undefined);
  // Dialog aktif/nonaktifkan
  const [targetStatus, setTargetStatus] = useState<UserResponse | null>(null);
  const [sibukStatus, setSibukStatus] = useState(false);
  const [galatStatus, setGalatStatus] = useState<string | null>(null);
  const [pesanSukses, setPesanSukses] = useState<string | null>(null);

  const fetchUsers = useCallback(async (signal?: AbortSignal) => {
    queueMicrotask(() => {
      if (!signal?.aborted) {
        setLoading(true);
        setError(null);
      }
    });
    try {
      const data = await getUsers(
        {
          role: roleFilter ? roleFilter : null,
          is_active: statusFilter === 'active' ? true : statusFilter === 'inactive' ? false : null,
        },
        signal
      );
      setUsers(Array.isArray(data) ? data : []);
    } catch (err: unknown) {
      if (signal?.aborted) return;
      setError(err);
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, [roleFilter, statusFilter]);

  useEffect(() => {
    const controller = new AbortController();
    fetchUsers(controller.signal);
    return () => controller.abort();
  }, [fetchUsers]);

  // Akun yang sedang login (untuk menandai "Anda" dan mencegah menonaktifkan diri sendiri)
  useEffect(() => {
    const controller = new AbortController();
    getMe(controller.signal)
      .then((p) => {
        if (p.auth_enabled && p.username) setUsernameSaya(p.username);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  // Pesan sukses hilang sendiri
  useEffect(() => {
    if (!pesanSukses) return;
    const t = setTimeout(() => setPesanSukses(null), 5000);
    return () => clearTimeout(t);
  }, [pesanSukses]);

  const safeError = error ? extractSafeErrorMessage(error) : null;
  const terkunciLogin = safeError?.is403 ?? false;

  const ubahStatus = async () => {
    if (!targetStatus) return;
    setSibukStatus(true);
    setGalatStatus(null);
    try {
      const hasil = await updateUser(targetStatus.id, { is_active: !targetStatus.is_active });
      setTargetStatus(null);
      setPesanSukses(
        `Akun @${hasil.username} berhasil ${hasil.is_active ? 'diaktifkan' : 'dinonaktifkan'}.`
      );
      fetchUsers();
    } catch (err: unknown) {
      setGalatStatus(extractSafeErrorMessage(err, 'Gagal mengubah status akun.').message);
    } finally {
      setSibukStatus(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-gray-900 tracking-tight">User Management</h1>
          <p className="text-sm text-gray-500 mt-1">
            Kelola akun lokal, peran, hak akses, dan status aktif pengguna HERO.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => fetchUsers()}
            disabled={loading}
            className="inline-flex items-center px-3.5 py-2 text-xs font-semibold rounded-lg bg-white border border-gray-300 text-gray-700 hover:bg-gray-50 transition-colors shadow-sm disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw size={14} className={`mr-1.5 ${loading ? 'animate-spin' : ''}`} />
            Segarkan
          </button>
          {!terkunciLogin && (
            <button
              type="button"
              onClick={() => setFormPengguna(null)}
              className="inline-flex items-center px-3.5 py-2 text-xs font-semibold rounded-lg bg-red-700 text-white hover:bg-red-800 transition-colors shadow-sm cursor-pointer"
            >
              <UserPlus size={14} className="mr-1.5" />
              Tambah Pengguna
            </button>
          )}
        </div>
      </div>

      {pesanSukses && (
        <div
          role="status"
          className="flex items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-800"
        >
          <span className="flex items-center gap-2">
            <CheckCircle2 size={16} className="text-emerald-600 shrink-0" aria-hidden="true" />
            {pesanSukses}
          </span>
          <button
            type="button"
            onClick={() => setPesanSukses(null)}
            aria-label="Tutup pesan"
            className="text-emerald-600 hover:text-emerald-800"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* Filter Bar */}
      {!terkunciLogin && (
      <div className="bg-gray-50 p-3.5 rounded-xl border border-gray-200 flex flex-wrap items-center gap-4">
        <div className="flex items-center space-x-2 text-xs font-semibold text-gray-700">
          <Filter size={15} className="text-gray-400" />
          <span>Filter:</span>
        </div>

        <div className="flex items-center space-x-2">
          <label htmlFor="role-filter" className="text-xs text-gray-500">
            Peran:
          </label>
          <select
            id="role-filter"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value as PeranOption)}
            className="py-1.5 px-2.5 border border-gray-300 rounded-lg text-xs text-gray-800 bg-white focus:ring-red-600 focus:border-red-600"
          >
            <option value="">Semua Peran</option>
            {OPSI_PERAN.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
        </div>

        <div className="flex items-center space-x-2">
          <label htmlFor="status-filter" className="text-xs text-gray-500">
            Status:
          </label>
          <select
            id="status-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
            className="py-1.5 px-2.5 border border-gray-300 rounded-lg text-xs text-gray-800 bg-white focus:ring-red-600 focus:border-red-600"
          >
            <option value="all">Semua Status</option>
            <option value="active">Hanya Aktif</option>
            <option value="inactive">Nonaktif</option>
          </select>
        </div>
      </div>
      )}

      {/* Content Area */}
      {loading ? (
        <LoadingState message="Memuat daftar pengguna..." />
      ) : safeError ? (
        terkunciLogin ? (
          <div className="p-5 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-3 text-amber-900">
            <Lock className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" aria-hidden="true" />
            <div className="text-sm space-y-1">
              <p className="font-semibold">
                {safeError.code === 'butuh_login'
                  ? 'User Management aktif setelah login dinyalakan'
                  : safeError.title}
              </p>
              <p className="text-amber-800">
                {safeError.code === 'butuh_login'
                  ? 'Login pengguna belum diaktifkan di server, jadi daftar akun belum bisa dibuka. Hubungi tim backend untuk mengaktifkan login.'
                  : safeError.message}
              </p>
            </div>
          </div>
        ) : (
          <ErrorState
            title={safeError.title}
            message={safeError.message}
            onRetry={() => fetchUsers()}
            retryText="Coba Ambil Ulang"
          />
        )
      ) : users.length === 0 ? (
        <EmptyState
          title="Tidak ada akun pengguna"
          message="Belum ada pengguna yang sesuai dengan filter yang dipilih."
          onAction={() => {
            setRoleFilter('');
            setStatusFilter('all');
          }}
          actionLabel="Hapus Filter"
        />
      ) : (
        <div className="bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-gray-700 divide-y divide-gray-200">
              <thead className="bg-gray-50 text-[11px] font-bold text-gray-500 uppercase tracking-wider">
                <tr>
                  <th scope="col" className="px-4 py-3">Nama Lengkap & Username</th>
                  <th scope="col" className="px-4 py-3">Unit Kerja</th>
                  <th scope="col" className="px-4 py-3">Peran Akses</th>
                  <th scope="col" className="px-4 py-3">Status</th>
                  <th scope="col" className="px-4 py-3">Terdaftar Pada</th>
                  <th scope="col" className="px-4 py-3 text-right">Aksi</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 bg-white">
                {users.map((user) => {
                  const badge = ROLE_BADGE[user.role] ?? 'bg-gray-100 text-gray-800 border-gray-200';
                  const akunSendiri = !!usernameSaya && user.username === usernameSaya;
                  const createdStr = user.created_at
                    ? new Date(user.created_at).toLocaleDateString('id-ID', {
                        year: 'numeric',
                        month: 'short',
                        day: 'numeric',
                      })
                    : '-';

                  return (
                    <tr key={user.id} className="hover:bg-gray-50/80 transition-colors">
                      <td className="px-4 py-3 whitespace-nowrap">
                        <div className="font-semibold text-gray-900">
                          {user.nama_lengkap || user.username}
                          {akunSendiri && (
                            <span className="ml-1.5 rounded bg-gray-100 px-1.5 py-0.5 text-[10px] font-semibold text-gray-600">
                              Anda
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-gray-500 font-mono">@{user.username}</div>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-gray-600">
                        <span className="inline-flex items-center gap-1.5">
                          <Briefcase size={13} className="text-gray-400 shrink-0" />
                          {user.unit_kerja || '-'}
                        </span>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        <span className={`inline-flex items-center px-2 py-0.5 rounded text-[10px] font-semibold border ${badge}`}>
                          <Shield size={10} className="mr-1" />
                          {labelPeran(user.role)}
                        </span>
                        {Array.isArray(user.izin_khusus) && (
                          <span
                            title={`Hak akses diatur khusus: ${user.izin_khusus.length} izin`}
                            className="ml-1.5 inline-flex items-center rounded border border-gray-300 bg-white px-2 py-0.5 text-[10px] font-semibold text-gray-700"
                          >
                            Izin khusus
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {user.is_active ? (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200">
                            <UserCheck size={11} className="mr-1" />
                            Aktif
                          </span>
                        ) : (
                          <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-red-50 text-red-700 border border-red-200">
                            <UserX size={11} className="mr-1" />
                            Nonaktif
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-gray-500">
                        <span className="inline-flex items-center gap-1.5">
                          <Calendar size={13} className="text-gray-400 shrink-0" />
                          {createdStr}
                        </span>
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setFormPengguna(user)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-gray-300 bg-white text-[11px] font-semibold text-gray-700 hover:bg-gray-50 cursor-pointer"
                          >
                            <Pencil size={12} aria-hidden="true" />
                            Ubah
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setGalatStatus(null);
                              setTargetStatus(user);
                            }}
                            disabled={akunSendiri && user.is_active}
                            title={akunSendiri && user.is_active ? 'Anda tidak dapat menonaktifkan akun sendiri' : undefined}
                            className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border text-[11px] font-semibold disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer ${
                              user.is_active
                                ? 'border-red-200 bg-white text-red-700 hover:bg-red-50'
                                : 'border-emerald-200 bg-white text-emerald-700 hover:bg-emerald-50'
                            }`}
                          >
                            {user.is_active ? <UserX size={12} aria-hidden="true" /> : <UserCheck size={12} aria-hidden="true" />}
                            {user.is_active ? 'Nonaktifkan' : 'Aktifkan'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {formPengguna !== undefined && (
        <FormPenggunaModal
          pengguna={formPengguna}
          usernameSaya={usernameSaya}
          onTutup={() => setFormPengguna(undefined)}
          onTersimpan={(hasil, mode) => {
            setFormPengguna(undefined);
            setPesanSukses(
              mode === 'tambah'
                ? `Pengguna @${hasil.username} berhasil ditambahkan.`
                : `Perubahan akun @${hasil.username} berhasil disimpan.`
            );
            fetchUsers();
          }}
        />
      )}

      {targetStatus && (
        <DialogKonfirmasi
          judul={targetStatus.is_active ? 'Nonaktifkan akun?' : 'Aktifkan kembali akun?'}
          labelLanjut={targetStatus.is_active ? 'Nonaktifkan' : 'Aktifkan'}
          nada={targetStatus.is_active ? 'bahaya' : 'normal'}
          sibuk={sibukStatus}
          tanpaLanjut={Boolean(galatStatus)}
          onBatal={() => setTargetStatus(null)}
          onLanjut={ubahStatus}
        >
          <p>
            {targetStatus.is_active ? (
              <>
                <strong>{targetStatus.nama_lengkap || targetStatus.username}</strong> (@{targetStatus.username})
                tidak akan bisa masuk ke HERO sampai akunnya diaktifkan kembali. Data dan riwayatnya tetap tersimpan.
              </>
            ) : (
              <>
                <strong>{targetStatus.nama_lengkap || targetStatus.username}</strong> (@{targetStatus.username})
                akan bisa masuk ke HERO lagi dengan kata sandi lamanya.
              </>
            )}
          </p>
          {galatStatus && (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 p-2.5 text-red-800">
              {galatStatus}
            </p>
          )}
        </DialogKonfirmasi>
      )}
    </div>
  );
}
