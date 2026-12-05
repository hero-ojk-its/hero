/**
 * Tampilan alamat sumber yang aman (temuan UAT #18).
 *
 * Tautan berbagi OneDrive/SharePoint berfungsi sebagai kunci akses: siapa pun yang memegang
 * tautan lengkap bisa membuka foldernya. Karena itu UI hanya menampilkan host dan sedikit
 * awalan jalur; alamat lengkap tetap tersimpan di backend dan dipakai saat pemindaian.
 */
const HOST_BERBAGI = /(^|\.)(onedrive\.live\.com|1drv\.ms|sharepoint\.com)$/i;

export function isTautanBerbagi(url: string | null | undefined): boolean {
  if (!url) return false;
  try {
    return HOST_BERBAGI.test(new URL(url.trim()).hostname);
  } catch {
    return false;
  }
}

/** Alamat untuk ditampilkan: tautan berbagi disamarkan, alamat lain apa adanya */
export function alamatSumberTampil(url: string | null | undefined): string {
  const teks = (url ?? '').trim();
  if (!teks || !isTautanBerbagi(teks)) return teks;
  const u = new URL(teks);
  const awalanJalur = u.pathname.split('/').filter(Boolean).slice(0, 1).join('/');
  return `${u.protocol}//${u.hostname}/${awalanJalur ? `${awalanJalur}/` : ''}… (tautan berbagi disembunyikan)`;
}
