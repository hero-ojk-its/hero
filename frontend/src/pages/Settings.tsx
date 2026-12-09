import { Users } from 'lucide-react';
import AppBreadcrumb from '../components/common/AppBreadcrumb';
import KelolaPenggunaPanel from '../components/pengaturan/KelolaPenggunaPanel';

/**
 * Halaman Pengaturan. Saat ini berisi satu bagian: User Management.
 * Baris tab dipertahankan agar bagian lain (mis. profil) mudah ditambahkan nanti.
 */
export default function Settings() {
  return (
    <div className="space-y-6">
      <AppBreadcrumb
        items={[{ label: 'Pengaturan', to: '/settings' }, { label: 'User Management', isCurrent: true }]}
      />
      <h1 className="text-2xl font-bold text-gray-900 tracking-tight">Pengaturan Sistem</h1>

      <div role="tablist" aria-label="Bagian pengaturan" className="flex gap-1 border-b border-gray-200">
        <button
          type="button"
          role="tab"
          aria-selected="true"
          className="-mb-px inline-flex items-center gap-2 border-b-2 border-red-700 px-4 py-2.5 text-sm font-medium text-red-700"
        >
          <Users size={16} aria-hidden="true" />
          User Management
        </button>
      </div>

      <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-100">
        <KelolaPenggunaPanel />
      </div>
    </div>
  );
}
