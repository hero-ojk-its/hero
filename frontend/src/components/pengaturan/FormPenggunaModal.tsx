import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, Eye, EyeOff, Loader2, UserPlus, UserCog, X } from 'lucide-react';
import {
  createUser,
  updateUser,
  getKatalogIzin,
  extractSafeErrorMessage,
  type KatalogIzin,
  type UserResponse,
} from '../../lib/adminApi';
import HakAksesPengguna from './HakAksesPengguna';
import { izinKhususSama, type Izin, type IzinKhusus } from './izinPengguna';
import { OPSI_PERAN, type Peran } from './peranPengguna';

const POLA_USERNAME = /^[a-z0-9._-]+$/;
const MIN_SANDI = 12;

interface Props {
  /** null = tambah pengguna baru; berisi data = ubah pengguna */
  pengguna: UserResponse | null;
  /** Username akun yang sedang login (untuk mencegah menurunkan peran sendiri) */
  usernameSaya?: string | null;
  onTutup: () => void;
  onTersimpan: (hasil: UserResponse, mode: 'tambah' | 'ubah') => void;
}

export default function FormPenggunaModal({ pengguna, usernameSaya, onTutup, onTersimpan }: Props) {
  const modeUbah = pengguna !== null;
  const akunSendiri = modeUbah && !!usernameSaya && pengguna.username === usernameSaya;
  const kunciPeran = akunSendiri && pengguna?.role === 'admin_sistem';

  const [username, setUsername] = useState(pengguna?.username ?? '');
  const [namaLengkap, setNamaLengkap] = useState(pengguna?.nama_lengkap ?? '');
  const [unitKerja, setUnitKerja] = useState(pengguna?.unit_kerja ?? '');
  const [peran, setPeran] = useState<Peran>((pengguna?.role as Peran) ?? 'analis');
  const izinKhususAwal: IzinKhusus = pengguna?.izin_khusus ?? null;
  const [izinKhusus, setIzinKhusus] = useState<IzinKhusus>(izinKhususAwal);
  const [katalog, setKatalog] = useState<KatalogIzin | null>(null);
  const [galatKatalog, setGalatKatalog] = useState<string | null>(null);
  const [percobaanKatalog, setPercobaanKatalog] = useState(0);
  const [sandi, setSandi] = useState('');
  const [ulangSandi, setUlangSandi] = useState('');
  const [lihatSandi, setLihatSandi] = useState(false);
  const [sudahKirim, setSudahKirim] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState<string | null>(null);
  const refGalat = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !sibuk) onTutup();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onTutup, sibuk]);

  useEffect(() => {
    const controller = new AbortController();
    getKatalogIzin(controller.signal)
      .then(setKatalog)
      .catch((err: unknown) => {
        if (!controller.signal.aborted) setGalatKatalog(extractSafeErrorMessage(err).message);
      });
    return () => controller.abort();
  }, [percobaanKatalog]);

  // Form bisa tergulir ke bawah saat disimpan, jadi pesan galat di atas perlu dibawa ke layar
  useEffect(() => {
    if (galat) refGalat.current?.scrollIntoView({ block: 'nearest' });
  }, [galat]);

  // Ganti peran = ikut bawaan peran baru (sama dengan aturan backend); kembali ke peran semula memulihkan izinnya
  const pilihPeran = (baru: Peran) => {
    setPeran(baru);
    setIzinKhusus(baru === pengguna?.role ? izinKhususAwal : null);
  };

  const usernameBersih = username.trim();
  const galatField: Record<string, string | null> = {
    username: modeUbah
      ? null
      : usernameBersih.length < 3
      ? 'Username minimal 3 karakter.'
      : !POLA_USERNAME.test(usernameBersih)
      ? 'Gunakan huruf kecil, angka, titik, garis bawah, atau tanda hubung (tanpa spasi).'
      : null,
    sandi: modeUbah ? null : sandi.length < MIN_SANDI ? `Kata sandi minimal ${MIN_SANDI} karakter.` : null,
    ulangSandi: modeUbah ? null : ulangSandi !== sandi ? 'Konfirmasi kata sandi tidak sama.' : null,
  };
  const adaGalat = Object.values(galatField).some(Boolean);

  const kirim = async (e: FormEvent) => {
    e.preventDefault();
    setSudahKirim(true);
    if (adaGalat || sibuk) return;
    setSibuk(true);
    setGalat(null);
    try {
      const nilaiIzin = izinKhusus as Izin[] | null;
      if (modeUbah) {
        const gantiPeran = !kunciPeran && peran !== pengguna.role;
        const kirimIzin = katalog !== null && (gantiPeran || !izinKhususSama(izinKhusus, izinKhususAwal));
        const hasil = await updateUser(pengguna.id, {
          nama_lengkap: namaLengkap.trim(),
          unit_kerja: unitKerja.trim(),
          ...(gantiPeran ? { role: peran } : {}),
          ...(kirimIzin ? { izin_khusus: nilaiIzin } : {}),
        });
        onTersimpan(hasil, 'ubah');
      } else {
        const hasil = await createUser({
          username: usernameBersih,
          password: sandi,
          role: peran,
          nama_lengkap: namaLengkap.trim() || null,
          unit_kerja: unitKerja.trim() || null,
          ...(nilaiIzin !== null ? { izin_khusus: nilaiIzin } : {}),
        });
        onTersimpan(hasil, 'tambah');
      }
    } catch (err: unknown) {
      setGalat(extractSafeErrorMessage(err, 'Gagal menyimpan data pengguna.').message);
    } finally {
      setSibuk(false);
    }
  };

  const kelasInput =
    'block w-full px-3 py-2 text-sm rounded-lg border bg-white text-gray-900 placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-red-600/30 focus:border-red-600 disabled:bg-gray-50 disabled:text-gray-500';
  const tandaGalat = (nama: string) => (sudahKirim && galatField[nama] ? 'border-red-400' : 'border-gray-300');
  const pesanField = (nama: string) =>
    sudahKirim && galatField[nama] ? (
      <p className="mt-1 text-xs text-red-600">{galatField[nama]}</p>
    ) : null;

  return (
    <div className="fixed inset-0 z-50 !mt-0 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
      <form
        role="dialog"
        aria-modal="true"
        aria-labelledby="judul-form-pengguna"
        onSubmit={kirim}
        noValidate
        className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl bg-white shadow-xl border border-gray-200"
      >
        <div className="flex items-start justify-between gap-3 px-5 pt-5">
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-700">
              {modeUbah ? <UserCog size={18} aria-hidden="true" /> : <UserPlus size={18} aria-hidden="true" />}
            </span>
            <div>
              <h2 id="judul-form-pengguna" className="text-base font-bold text-gray-900">
                {modeUbah ? 'Ubah Pengguna' : 'Tambah Pengguna'}
              </h2>
              <p className="text-xs text-gray-500 mt-0.5">
                {modeUbah
                  ? `Perbarui data, peran, dan hak akses akun @${pengguna.username}.`
                  : 'Buat akun lokal untuk masuk ke HERO.'}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onTutup}
            disabled={sibuk}
            aria-label="Tutup"
            className="p-1 rounded-md text-gray-400 hover:text-gray-700 hover:bg-gray-100 disabled:opacity-50"
          >
            <X size={18} />
          </button>
        </div>

        <div className="px-5 pt-5 space-y-4">
          {galat && (
            <div ref={refGalat} role="alert" className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
              <AlertCircle size={16} className="mt-0.5 shrink-0 text-red-600" aria-hidden="true" />
              <span>{galat}</span>
            </div>
          )}

          <div>
            <label htmlFor="fp-username" className="block text-sm font-medium text-gray-700 mb-1">
              Username {!modeUbah && <span className="text-red-600">*</span>}
            </label>
            <input
              id="fp-username"
              value={username}
              onChange={(e) => {
                setUsername(e.target.value.toLowerCase());
                setGalat(null);
              }}
              disabled={modeUbah || sibuk}
              autoComplete="off"
              autoFocus={!modeUbah}
              maxLength={100}
              placeholder="mis. raditya.analis"
              className={`${kelasInput} ${tandaGalat('username')}`}
            />
            {pesanField('username') ??
              (!modeUbah && (
                <p className="mt-1 text-xs text-gray-500">Dipakai untuk masuk. Tidak bisa diubah setelah dibuat.</p>
              ))}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="fp-nama" className="block text-sm font-medium text-gray-700 mb-1">
                Nama lengkap
              </label>
              <input
                id="fp-nama"
                value={namaLengkap}
                onChange={(e) => setNamaLengkap(e.target.value)}
                disabled={sibuk}
                maxLength={150}
                placeholder="mis. Raditya Pratama"
                className={`${kelasInput} border-gray-300`}
              />
            </div>
            <div>
              <label htmlFor="fp-unit" className="block text-sm font-medium text-gray-700 mb-1">
                Unit kerja
              </label>
              <input
                id="fp-unit"
                value={unitKerja}
                onChange={(e) => setUnitKerja(e.target.value)}
                disabled={sibuk}
                maxLength={150}
                placeholder="mis. Departemen Pengaturan Perbankan"
                className={`${kelasInput} border-gray-300`}
              />
            </div>
          </div>

          <fieldset>
            <legend className="block text-sm font-medium text-gray-700 mb-1.5">
              Peran <span className="text-red-600">*</span>
            </legend>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {OPSI_PERAN.map((o) => (
                <label
                  key={o.value}
                  className={`flex items-start gap-2.5 rounded-lg border p-2.5 transition-colors ${
                    peran === o.value ? 'border-red-600 bg-red-50/60' : 'border-gray-200 hover:bg-gray-50'
                  } ${kunciPeran ? 'opacity-60 cursor-not-allowed' : 'cursor-pointer'}`}
                >
                  <input
                    type="radio"
                    name="fp-peran"
                    value={o.value}
                    checked={peran === o.value}
                    onChange={() => pilihPeran(o.value)}
                    disabled={kunciPeran || sibuk}
                    className="mt-0.5 accent-red-700"
                  />
                  <span>
                    <span className="block text-sm font-medium text-gray-900">{o.label}</span>
                    <span className="block text-xs text-gray-500">{o.keterangan}</span>
                  </span>
                </label>
              ))}
            </div>
            {kunciPeran && (
              <p className="mt-1.5 text-xs text-amber-700">
                Anda tidak dapat menurunkan peran akun Anda sendiri.
              </p>
            )}
          </fieldset>

          <fieldset disabled={sibuk}>
            <HakAksesPengguna
              katalog={katalog}
              galatKatalog={galatKatalog}
              onMuatUlang={() => {
                setGalatKatalog(null);
                setPercobaanKatalog((n) => n + 1);
              }}
              peran={peran}
              izinKhusus={izinKhusus}
              onUbah={(izin) => {
                setIzinKhusus(izin);
                setGalat(null);
              }}
              akunSendiri={akunSendiri}
              nonaktif={modeUbah && !pengguna.is_active}
            />
          </fieldset>

          {!modeUbah && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label htmlFor="fp-sandi" className="block text-sm font-medium text-gray-700 mb-1">
                  Kata sandi awal <span className="text-red-600">*</span>
                </label>
                <div className="relative">
                  <input
                    id="fp-sandi"
                    type={lihatSandi ? 'text' : 'password'}
                    value={sandi}
                    onChange={(e) => setSandi(e.target.value)}
                    disabled={sibuk}
                    autoComplete="new-password"
                    placeholder={`Minimal ${MIN_SANDI} karakter`}
                    className={`${kelasInput} pr-9 ${tandaGalat('sandi')}`}
                  />
                  <button
                    type="button"
                    onClick={() => setLihatSandi((v) => !v)}
                    aria-label={lihatSandi ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi'}
                    className="absolute inset-y-0 right-0 px-2.5 flex items-center text-gray-400 hover:text-gray-600"
                  >
                    {lihatSandi ? <EyeOff size={15} /> : <Eye size={15} />}
                  </button>
                </div>
                {pesanField('sandi')}
              </div>
              <div>
                <label htmlFor="fp-ulang" className="block text-sm font-medium text-gray-700 mb-1">
                  Ulangi kata sandi <span className="text-red-600">*</span>
                </label>
                <input
                  id="fp-ulang"
                  type={lihatSandi ? 'text' : 'password'}
                  value={ulangSandi}
                  onChange={(e) => setUlangSandi(e.target.value)}
                  disabled={sibuk}
                  autoComplete="new-password"
                  className={`${kelasInput} ${tandaGalat('ulangSandi')}`}
                />
                {pesanField('ulangSandi')}
              </div>
              <p className="sm:col-span-2 -mt-2 text-xs text-gray-500">
                Sampaikan kata sandi ini langsung ke pengguna yang bersangkutan.
              </p>
            </div>
          )}
        </div>

        <div className="mt-6 px-5 py-3 border-t border-gray-100 bg-gray-50/60 flex justify-end gap-2 rounded-b-xl">
          <button
            type="button"
            onClick={onTutup}
            disabled={sibuk}
            className="px-3.5 py-2 rounded-lg border border-gray-300 bg-white text-xs font-semibold text-gray-700 hover:bg-gray-50 disabled:opacity-50 cursor-pointer"
          >
            Batal
          </button>
          <button
            type="submit"
            disabled={sibuk}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-red-700 hover:bg-red-800 text-xs font-semibold text-white disabled:opacity-60 cursor-pointer"
          >
            {sibuk && <Loader2 size={12} className="animate-spin" aria-hidden="true" />}
            {sibuk ? 'Menyimpan…' : modeUbah ? 'Simpan Perubahan' : 'Tambah Pengguna'}
          </button>
        </div>
      </form>
    </div>
  );
}
