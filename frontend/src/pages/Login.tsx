import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import {
  Lock,
  User,
  AlertCircle,
  AlertTriangle,
  Loader2,
  ArrowRight,
  Info,
  Eye,
  EyeOff,
  Clock,
  BookOpen,
  Scale,
  FileText,
} from 'lucide-react';
import {
  login,
  getMe,
  extractAuthError,
  type AuthErrorInfo,
} from '../lib/authApi';

interface LoginState {
  from?: { pathname: string; search?: string };
  sesiHabis?: boolean;
}

export default function Login() {
  const navigate = useNavigate();
  const location = useLocation();

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<AuthErrorInfo | null>(null);
  const [retryCountdown, setRetryCountdown] = useState<number | null>(null);
  const [authEnabled, setAuthEnabled] = useState<boolean | null>(null);

  // Periksa apakah autentikasi diaktifkan di backend
  useEffect(() => {
    let isMounted = true;
    const controller = new AbortController();

    getMe(controller.signal)
      .then((profile) => {
        if (isMounted) {
          setAuthEnabled(profile.auth_enabled !== false);
        }
      })
      .catch(() => {
        // Jika endpoint /me mengembalikan error (misal 401 saat auth aktif), auth dianggap aktif
        if (isMounted) {
          setAuthEnabled(true);
        }
      });

    return () => {
      isMounted = false;
      controller.abort();
    };
  }, []);

  // Timer countdown untuk Retry-After jika informasi waktu tersedia dari backend
  useEffect(() => {
    if (retryCountdown === null || retryCountdown <= 0) return;

    const interval = setInterval(() => {
      setRetryCountdown((prev) => {
        if (prev === null || prev <= 1) {
          return null;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(interval);
  }, [retryCountdown]);

  const isLockedOut = retryCountdown !== null && retryCountdown > 0;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (isLoading || isLockedOut) return;

    if (!username.trim() || !password) {
      setError({
        title: 'Formulir Belum Lengkap',
        message: 'Silakan masukkan username dan kata sandi Anda.',
        status: 400,
        retryAfter: null,
        is429: false,
        is401: false,
        is403: false,
        is5xx: false,
        isNetworkError: false,
      });
      return;
    }

    setIsLoading(true);
    setError(null);

    try {
      await login({ username, password });

      // Berhasil masuk: arahkan ke halaman tujuan atau dashboard
      const asal = (location.state as LoginState | null)?.from;
      const from = asal?.pathname && asal.pathname !== '/login' ? `${asal.pathname}${asal.search ?? ''}` : '/';
      navigate(from, { replace: true });
    } catch (err: unknown) {
      const authErr = extractAuthError(err);
      setError(authErr);

      // Keamanan: Password dikosongkan setelah login gagal
      setPassword('');

      // Jika response menyediakan Retry-After valid, aktifkan timer tanpa mengarang angka
      if (authErr.is429 && typeof authErr.retryAfter === 'number' && authErr.retryAfter > 0) {
        setRetryCountdown(authErr.retryAfter);
      } else {
        setRetryCountdown(null);
      }
    } finally {
      // Pastikan loading state selalu berhenti setelah request selesai
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex bg-gray-50 font-sans">
      {/* Panel identitas (desktop) */}
      <aside className="hidden lg:flex lg:w-[44%] xl:w-[40%] relative overflow-hidden bg-gradient-to-br from-red-800 via-red-700 to-red-900 text-white flex-col justify-between p-12">
        <div
          aria-hidden="true"
          className="absolute -right-24 -top-24 h-80 w-80 rounded-full bg-white/5"
        />
        <div
          aria-hidden="true"
          className="absolute -left-16 bottom-10 h-56 w-56 rounded-full bg-white/5"
        />

        <div className="relative">
          <p className="text-3xl font-extrabold tracking-tight">
            HERO<span className="text-red-200">.</span>
          </p>
          <p className="mt-1 text-xs font-semibold tracking-wider uppercase text-red-100/80">
            Regulasi Otomatis OJK
          </p>
        </div>

        <div className="relative max-w-sm">
          <h1 className="text-3xl font-bold leading-tight">
            Harmonisasi Elektronik Regulasi Otomatis
          </h1>
          <p className="mt-3 text-sm text-red-100/90 leading-relaxed">
            Satu tempat untuk menelusuri regulasi, menganalisa rancangan, dan menyusun tanggapan.
          </p>

          <ul className="mt-8 space-y-4">
            {[
              { icon: BookOpen, judul: 'Knowledge Base', isi: 'Kumpulan regulasi beserta status keberlakuannya.' },
              { icon: Scale, judul: 'Analisa & Harmonisasi', isi: 'Temukan irisan dan potensi konflik antar regulasi.' },
              { icon: FileText, judul: 'Draft Tanggapan', isi: 'Susun tanggapan berbasis sudut pandang unit.' },
            ].map(({ icon: Icon, judul, isi }) => (
              <li key={judul} className="flex items-start gap-3">
                <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white/10 ring-1 ring-white/15">
                  <Icon size={18} aria-hidden="true" />
                </span>
                <span>
                  <span className="block text-sm font-semibold">{judul}</span>
                  <span className="block text-xs text-red-100/80">{isi}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>

        <p className="relative text-xs text-red-100/70">
          &copy; {new Date().getFullYear()} Otoritas Jasa Keuangan
        </p>
      </aside>

      {/* Formulir masuk */}
      <main className="flex-1 flex flex-col justify-center items-center px-5 py-10 sm:px-8">
        <div className="w-full max-w-sm">
          {/* Identitas ringkas (mobile) */}
          <div className="lg:hidden text-center mb-8">
            <p className="text-3xl font-extrabold text-gray-900 tracking-tight">
              HERO<span className="text-red-700">.</span>
            </p>
            <p className="text-xs text-gray-500 mt-1">Harmonisasi Elektronik Regulasi Otomatis</p>
          </div>

          <div className="mb-7">
            <h2 className="text-2xl font-bold text-gray-900 tracking-tight">Masuk ke HERO</h2>
            <p className="text-sm text-gray-500 mt-1">
              Gunakan akun yang sudah terdaftar.
            </p>
          </div>

          {/* Info sesi habis (diarahkan dari halaman lain) */}
          {!error && (location.state as LoginState | null)?.sesiHabis && (
            <div role="status" className="mb-5 flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-sm text-amber-900">
              <Clock size={16} className="shrink-0 mt-0.5 text-amber-600" aria-hidden="true" />
              <span>Sesi Anda telah berakhir. Silakan masuk kembali untuk melanjutkan.</span>
            </div>
          )}

          {/* Kotak Pesan Galat */}
          {error && (
            <div
              role="alert"
              className={`mb-5 p-4 rounded-xl border text-sm flex items-start space-x-3 animate-in fade-in duration-200 ${
                error.is429
                  ? 'bg-red-50 border-red-300 text-red-900'
                  : error.isNetworkError
                  ? 'bg-orange-50 border-orange-200 text-orange-900'
                  : error.is5xx
                  ? 'bg-rose-50 border-rose-200 text-rose-900'
                  : 'bg-red-50 border-red-200 text-red-800'
              }`}
            >
              <div className="shrink-0 mt-0.5">
                {error.is429 ? (
                  <AlertTriangle className="text-red-700" size={20} aria-hidden="true" />
                ) : (
                  <AlertCircle
                    className={error.isNetworkError ? 'text-orange-600' : 'text-red-600'}
                    size={20}
                    aria-hidden="true"
                  />
                )}
              </div>
              <div className="flex-1 min-w-0">
                <p className="font-semibold text-sm leading-tight">{error.title}</p>
                {/* Tampilkan pesan backend tanpa diganti pesan generik */}
                <p className="text-xs mt-1 text-gray-700 whitespace-pre-line leading-relaxed">
                  {error.message}
                </p>

                {/* Indikator waktu tunggu jika Retry-After tersedia */}
                {isLockedOut && (
                  <div className="mt-2.5 pt-2 border-t border-red-200/60 flex items-center space-x-1.5 text-xs font-medium text-red-800">
                    <Clock size={14} className="text-red-700 shrink-0" aria-hidden="true" />
                    <span>
                      Dapat mencoba kembali dalam:{' '}
                      <strong className="font-bold tabular-nums">
                        {retryCountdown >= 60
                          ? `${Math.floor(retryCountdown / 60)}m ${retryCountdown % 60}s`
                          : `${retryCountdown} detik`}
                      </strong>
                    </span>
                  </div>
                )}
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-5" noValidate>
            {/* Input Username */}
            <div>
              <label htmlFor="username" className="block text-sm font-medium text-gray-700 mb-1.5">
                Username
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-gray-400">
                  <User size={16} aria-hidden="true" />
                </div>
                <input
                  id="username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  required
                  autoFocus
                  disabled={isLoading}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Masukkan username"
                  className="block w-full pl-9 pr-3 py-2.5 text-sm rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-red-600/30 focus:border-red-600 bg-white text-gray-900 placeholder:text-gray-400 disabled:bg-gray-100 disabled:text-gray-500 transition-colors"
                />
              </div>
            </div>

            {/* Input Password */}
            <div>
              <label htmlFor="password" className="block text-sm font-medium text-gray-700 mb-1.5">
                Kata sandi
              </label>
              <div className="relative">
                <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-gray-400">
                  <Lock size={16} aria-hidden="true" />
                </div>
                <input
                  id="password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  disabled={isLoading}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Masukkan kata sandi"
                  className="block w-full pl-9 pr-10 py-2.5 text-sm rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-red-600/30 focus:border-red-600 bg-white text-gray-900 placeholder:text-gray-400 disabled:bg-gray-100 disabled:text-gray-500 transition-colors"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi'}
                  className="absolute inset-y-0 right-0 px-3 flex items-center text-gray-400 hover:text-gray-600 transition-colors rounded-r-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-600/30"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            {/* Tombol Masuk */}
            <button
              type="submit"
              disabled={isLoading || isLockedOut}
              aria-busy={isLoading}
              className="w-full py-2.5 px-4 rounded-lg bg-red-700 hover:bg-red-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-red-600 focus-visible:ring-offset-2 text-white font-semibold text-sm transition-colors flex items-center justify-center gap-2 disabled:bg-gray-300 disabled:text-gray-500 disabled:cursor-not-allowed shadow-sm cursor-pointer"
            >
              {isLoading ? (
                <>
                  <Loader2 size={16} className="animate-spin" aria-hidden="true" />
                  <span>Memverifikasi...</span>
                </>
              ) : isLockedOut ? (
                <>
                  <Clock size={16} aria-hidden="true" />
                  <span>Tunggu ({retryCountdown}s)</span>
                </>
              ) : (
                <>
                  <span>Masuk</span>
                  <ArrowRight size={16} aria-hidden="true" />
                </>
              )}
            </button>
          </form>

          <p className="mt-6 text-xs text-gray-500 leading-relaxed">
            Lupa kata sandi atau belum punya akun? Hubungi Admin Sistem unit Anda.
          </p>

          {/* Info jika login belum diaktifkan di server */}
          {authEnabled === false && (
            <div className="mt-6 flex items-start gap-2.5 rounded-lg border border-gray-200 bg-white p-3 text-xs text-gray-600">
              <Info size={15} className="shrink-0 mt-px text-gray-400" aria-hidden="true" />
              <div>
                <p>Login belum diaktifkan di server, jadi HERO bisa dipakai tanpa masuk.</p>
                <button
                  type="button"
                  onClick={() => navigate('/')}
                  className="mt-1 inline-flex items-center gap-1 font-semibold text-red-700 hover:text-red-800 cursor-pointer"
                >
                  Lanjut ke Dashboard
                  <ArrowRight size={12} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          <p className="lg:hidden text-center text-xs text-gray-400 mt-10">
            &copy; {new Date().getFullYear()} Otoritas Jasa Keuangan
          </p>
        </div>
      </main>
    </div>
  );
}
