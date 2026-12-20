import { Link } from 'react-router-dom';
import { ShieldAlert } from 'lucide-react';

interface Props {
  /** Halaman yang boleh dibuka akun ini; null bila tidak ada */
  tujuan: { path: string; label: string } | null;
}

export default function TidakAdaAkses({ tujuan }: Props) {
  return (
    <div className="mx-auto mt-10 max-w-lg rounded-xl border border-gray-200 bg-white p-8 text-center shadow-sm">
      <span className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-gray-100 text-gray-500">
        <ShieldAlert size={22} aria-hidden="true" />
      </span>
      <h1 className="text-lg font-bold text-gray-900">
        {tujuan ? 'Tidak ada akses ke halaman ini' : 'Akun Anda belum memiliki akses'}
      </h1>
      <p className="mt-2 text-sm text-gray-600">
        {tujuan
          ? 'Akun Anda tidak memiliki izin untuk membuka halaman ini. Hubungi Admin Sistem bila Anda memerlukannya.'
          : 'Belum ada menu yang dapat dibuka dengan akun ini. Hubungi Admin Sistem untuk mengatur hak akses Anda.'}
      </p>
      {tujuan && (
        <Link
          to={tujuan.path}
          className="mt-5 inline-flex items-center rounded-lg bg-red-700 px-4 py-2 text-xs font-semibold text-white hover:bg-red-800"
        >
          Buka {tujuan.label}
        </Link>
      )}
    </div>
  );
}
