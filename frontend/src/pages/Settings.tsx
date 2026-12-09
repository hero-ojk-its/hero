import AppBreadcrumb from '../components/common/AppBreadcrumb';
import KelolaPenggunaPanel from '../components/pengaturan/KelolaPenggunaPanel';

/**
 * Halaman Pengaturan: langsung menampilkan User Management.
 */
export default function Settings() {
  return (
    <div className="space-y-6">
      <AppBreadcrumb items={[{ label: 'User Management', isCurrent: true }]} />
      <KelolaPenggunaPanel />
    </div>
  );
}
