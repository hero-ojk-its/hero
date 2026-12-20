import { useState, useEffect, useRef } from 'react';
import { Outlet, Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import {
  LayoutGrid,
  BookOpen,
  FilePlus,
  Search,
  Settings,
  LogOut,
  UserRound,
  ChevronDown,
  PanelLeftClose,
  PanelLeftOpen,
  History,
  Loader2,
} from 'lucide-react';
import { logout, getMe, getStoredToken } from '../lib/authApi';
import { ApiError, EVENT_SESI_HABIS } from '../lib/api';
import {
  IzinContext,
  bolehBukaPath,
  halamanAwal,
  type DaftarIzin,
} from '../lib/aksesHalaman';
import TidakAdaAkses from '../components/TidakAdaAkses';

const STORAGE_KEY = 'hero_sidebar_collapsed';

const LABEL_PERAN: Record<string, string> = {
  analis: 'Analis',
  admin_kb: 'Admin KB',
  admin_sistem: 'Admin Sistem',
  pilot_user: 'Pilot User',
};

function labelPeran(role: string): string {
  return LABEL_PERAN[role] ?? role.replace(/_/g, ' ');
}

function readCollapsed(): boolean {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored !== null) return stored === 'true';
  } catch {
    // ignore
  }
  // Default: auto-collapse on narrow screen
  return typeof window !== 'undefined' && window.innerWidth < 768;
}

export default function DashboardLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState<boolean>(readCollapsed);
  const [currentUser, setCurrentUser] = useState<{ nama_lengkap?: string; role?: string } | null>(null);
  const [isProfileMenuOpen, setIsProfileMenuOpen] = useState<boolean>(false);
  // Penjaga halaman: isi halaman baru tampil setelah status login diketahui.
  const [aksesSiap, setAksesSiap] = useState<boolean>(false);
  // Izin efektif akun; null = tanpa batasan tampilan (login nonaktif / profil tidak terbaca)
  const [izin, setIzin] = useState<DaftarIzin>(null);
  const authAktifRef = useRef<boolean>(false);
  const locationRef = useRef(location);
  useEffect(() => {
    locationRef.current = location;
  }, [location]);

  // Tutup dropdown profil saat klik di luar
  useEffect(() => {
    if (!isProfileMenuOpen) return;
    const handleClickOutside = (e: MouseEvent) => {
      if (!(e.target as Element).closest('.profile-menu-container')) {
        setIsProfileMenuOpen(false);
      }
    };
    document.addEventListener('click', handleClickOutside);
    return () => document.removeEventListener('click', handleClickOutside);
  }, [isProfileMenuOpen]);

  // Cek status login. Bila login aktif di server dan pengguna belum masuk / sesi habis,
  // arahkan ke halaman login. Bila login nonaktif (AUTH_ENABLED=false) atau server tidak
  // terjangkau, aplikasi tetap terbuka (backend tetap menjadi penjaga utama).
  useEffect(() => {
    let isMounted = true;
    const controller = new AbortController();

    const arahkanKeLogin = (sesiHabis: boolean) => {
      logout();
      navigate('/login', {
        replace: true,
        state: { from: locationRef.current, sesiHabis },
      });
    };

    const adaToken = Boolean(getStoredToken());

    getMe(controller.signal)
      .then((profile) => {
        if (!isMounted) return;
        authAktifRef.current = profile.auth_enabled !== false;
        if (profile.auth_enabled && (profile.nama_lengkap || profile.username)) {
          setCurrentUser({
            nama_lengkap: profile.nama_lengkap || profile.username,
            role: profile.role,
          });
        }
        setIzin(profile.auth_enabled && Array.isArray(profile.izin) ? profile.izin : null);
        setAksesSiap(true);
      })
      .catch((err: unknown) => {
        if (!isMounted || controller.signal.aborted) return;
        if (err instanceof ApiError && err.status === 401) {
          authAktifRef.current = true;
          arahkanKeLogin(adaToken);
          return;
        }
        setAksesSiap(true);
      });

    const onSesiHabis = () => {
      if (authAktifRef.current) arahkanKeLogin(true);
    };
    window.addEventListener(EVENT_SESI_HABIS, onSesiHabis);

    return () => {
      isMounted = false;
      controller.abort();
      window.removeEventListener(EVENT_SESI_HABIS, onSesiHabis);
    };
  }, [navigate]);

  // Auto-collapse on narrow screen resize
  useEffect(() => {
    const onResize = () => {
      if (window.innerWidth < 768) {
        setCollapsed(true);
      }
    };
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // Persist preference
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, String(collapsed));
    } catch {
      // ignore
    }
  }, [collapsed]);

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const navItems = [
    { name: 'Dashboard', path: '/', icon: <LayoutGrid size={18} aria-hidden="true" /> },
    { name: 'Knowledge Base', path: '/knowledge', icon: <BookOpen size={18} aria-hidden="true" /> },
    { name: 'Ingest Dokumen', path: '/ingest', icon: <FilePlus size={18} aria-hidden="true" /> },
    { name: 'Analisa Regulasi', path: '/analisa', icon: <Search size={18} aria-hidden="true" /> },
    { name: 'Audit Log', path: '/audit-logs', icon: <History size={18} aria-hidden="true" /> },
  ].filter((item) => bolehBukaPath(izin, item.path));
  const bolehPengaturan = bolehBukaPath(izin, '/settings');

  // Halaman yang tidak boleh dibuka akun ini: Dashboard dialihkan ke halaman pertama yang boleh,
  // halaman lain diganti keterangan "Tidak ada akses" (backend tetap menolak permintaannya).
  const bolehHalamanIni = bolehBukaPath(izin, location.pathname);
  const awal = halamanAwal(izin);
  const isiHalaman = bolehHalamanIni ? (
    <Outlet />
  ) : location.pathname === '/' && awal ? (
    <Navigate to={awal.path} replace />
  ) : (
    <TidakAdaAkses tujuan={awal} />
  );

  const displayName = currentUser?.nama_lengkap || 'Pengguna';
  const displayRole = currentUser?.role ? labelPeran(currentUser.role) : 'Pengguna HERO';

  return (
    <div className="fixed inset-0 flex flex-col bg-[#F9FAFB] font-sans overflow-hidden">
      {/* Top Header */}
      <header className="h-16 bg-white border-b border-gray-200 flex items-center justify-between px-6 shrink-0 z-20">
        <div className="flex items-center w-auto shrink-0 pr-8">
          <h1 className="text-xl font-bold text-gray-900 tracking-tight">HERO<span className="text-red-700">.</span></h1>
          <span className="mx-3 text-gray-300 font-light">|</span>
          <span className="text-[11px] font-semibold text-gray-500 tracking-wider">REGULASI OTOMATIS OJK</span>
        </div>

        <div className="flex-1"></div>

        <div className="flex items-center shrink-0">
          {/* Menu Profil Pengguna Interaktif */}
          <div className="relative profile-menu-container">
            <button
              type="button"
              onClick={() => setIsProfileMenuOpen(prev => !prev)}
              aria-expanded={isProfileMenuOpen}
              aria-haspopup="true"
              className="flex items-center space-x-3 text-left p-1.5 rounded-lg hover:bg-gray-50 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-600 cursor-pointer"
              title="Menu Profil Akun"
            >
              <div className="flex flex-col text-right">
                <span className="text-sm font-bold text-gray-900 leading-tight">{displayName}</span>
                <span className="text-[11px] text-gray-500 font-medium leading-tight">{displayRole}</span>
              </div>
              <div className="h-9 w-9 rounded-full bg-red-700/10 text-red-700 border border-red-200 flex items-center justify-center shrink-0">
                <UserRound size={18} />
              </div>
              <ChevronDown size={14} className={`text-gray-400 transition-transform duration-200 ${isProfileMenuOpen ? 'rotate-180' : ''}`} />
            </button>

            {/* Dropdown Menu Profil */}
            {isProfileMenuOpen && (
              <div className="absolute right-0 mt-2 w-56 bg-white rounded-xl shadow-lg border border-gray-200 py-2 z-50 animate-in fade-in duration-150">
                <div className="px-4 py-2 border-b border-gray-100">
                  <p className="text-xs font-semibold text-gray-900 truncate">{displayName}</p>
                  <p className="text-[11px] text-gray-500 truncate">{displayRole}</p>
                </div>

                {bolehPengaturan && (
                <div className="py-1">
                  <Link
                    to="/settings"
                    onClick={() => setIsProfileMenuOpen(false)}
                    className="flex items-center px-4 py-2 text-xs text-gray-700 hover:bg-gray-50 hover:text-gray-900 transition-colors"
                  >
                    <Settings size={15} className="mr-2.5 text-gray-400" />
                    Pengaturan
                  </Link>
                </div>
                )}

                <div className="border-t border-gray-100 pt-1">
                  <button
                    type="button"
                    onClick={() => {
                      setIsProfileMenuOpen(false);
                      handleLogout();
                    }}
                    className="w-full flex items-center px-4 py-2 text-xs text-red-700 hover:bg-red-50 transition-colors cursor-pointer"
                  >
                    <LogOut size={15} className="mr-2.5 text-red-600" />
                    Keluar
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Body */}
      <div className="flex flex-1 overflow-hidden relative">
        {/* Sidebar */}
        <aside
          className={[
            'bg-white border-r border-gray-200 flex flex-col shrink-0 z-10 overflow-hidden',
            'transition-[width] duration-200 ease-in-out',
            'motion-reduce:transition-none',
            collapsed ? 'w-16' : 'w-56',
          ].join(' ')}
          aria-label="Navigasi utama"
        >
          {/* Toggle button */}
          <div className={`flex ${collapsed ? 'justify-center' : 'justify-end'} px-2 pt-3 pb-1 shrink-0`}>
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? 'Buka sidebar' : 'Ciutkan sidebar'}
              aria-expanded={!collapsed}
              className="p-1.5 rounded-md text-gray-400 hover:text-gray-700 hover:bg-gray-100 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-600"
            >
              {collapsed
                ? <PanelLeftOpen size={18} aria-hidden="true" />
                : <PanelLeftClose size={18} aria-hidden="true" />
              }
            </button>
          </div>

          {/* Main nav */}
          <div className="py-1 flex-1 overflow-y-auto">
            <nav className="space-y-1 px-2" aria-label="Menu utama">
              {navItems.map((item) => {
                const isActive = location.pathname === item.path || (item.path !== '/' && location.pathname.startsWith(item.path));
                const isAnalisa = item.path === '/analisa';
                return (
                  <Link
                    key={item.name}
                    to={item.path}
                    state={isAnalisa ? { fromSidebar: true } : undefined}
                    title={item.name}
                    aria-label={item.name}
                    className={`relative flex items-center rounded-md transition-all overflow-hidden ${
                      collapsed ? 'justify-center px-0 py-2.5' : 'gap-3 px-3 py-2.5'
                    } ${
                      isActive
                        ? 'bg-red-50 text-red-700 font-semibold'
                        : 'text-gray-600 hover:bg-gray-50 hover:text-gray-900 font-medium'
                    }`}
                  >
                    {isActive && (
                      <div className="absolute left-0 top-0 bottom-0 w-1 bg-red-700 rounded-r-sm" />
                    )}
                    <span className={`shrink-0 ${isActive ? 'text-red-700' : 'text-gray-500'}`}>
                      {item.icon}
                    </span>
                    {!collapsed && (
                      <span className="text-sm whitespace-nowrap">{item.name}</span>
                    )}
                  </Link>
                );
              })
              }
            </nav>
          </div>

        </aside>

        {/* Page Content */}
        <main className="flex-1 overflow-auto min-w-0 p-8">
          {aksesSiap ? (
            <IzinContext.Provider value={izin}>{isiHalaman}</IzinContext.Provider>
          ) : (
            <div className="flex h-full items-center justify-center text-sm text-gray-500" role="status">
              <Loader2 size={18} className="mr-2 animate-spin text-gray-400" aria-hidden="true" />
              Memeriksa sesi...
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
