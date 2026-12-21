/**
 * Label merah rujukan ("Pasal 5") di bawah kalimat ringkasan (UAT 2.4).
 * Klik memindahkan pembaca ke pasal itu di panel Naskah. Tanpa rujukan, tidak menampilkan apa pun.
 */
export default function RujukanPasal({
  rujukan,
  onJump,
}: {
  rujukan: string[] | undefined;
  onJump: (pasal: string) => void;
}) {
  // "Teks dokumen (pasal tidak terbaca)" bukan pasal yang bisa dituju.
  const daftar = [...new Set(rujukan ?? [])].filter((r) => r.trim() && !/pasal\s+tidak\s+terbaca/i.test(r));
  if (daftar.length === 0) return null;
  return (
    <span className="flex flex-wrap gap-1.5 mt-1.5">
      {daftar.map((r) => (
        <button
          key={r}
          type="button"
          onClick={() => onJump(r)}
          title={`Buka ${r} di Naskah`}
          className="inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold text-red-700 hover:text-red-900 bg-red-50 hover:bg-red-100 border border-red-200 transition-colors cursor-pointer"
        >
          {r}
        </button>
      ))}
    </span>
  );
}
