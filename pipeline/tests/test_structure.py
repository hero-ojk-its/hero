"""Pasal / ayat / section parsing."""
from hero.extract.structure import (
    _inline_pasal_heading, parse_structure, roman_to_int, structure_quality,
)
from hero.models import PageText


def pages(text: str) -> list[PageText]:
    return [PageText(number=1, text=text, source="text-layer")]


BODY = """BAB I
KETENTUAN UMUM

Pasal 1
Dalam Peraturan ini yang dimaksud dengan Pelapor adalah Pihak.

BAB II
KEWAJIBAN

Pasal 2
(1) Pelapor wajib menyampaikan Laporan Insidental.
(2) Laporan sebagaimana dimaksud pada ayat (1) disampaikan secara daring.
(3) Pelapor sebagaimana dimaksud pada ayat (1) dan ayat (2) meliputi bursa efek.

Pasal 3
Pelapor dilarang menyampaikan laporan yang tidak benar.

Ditetapkan di Jakarta

LAMPIRAN
Pasal 2
Cukup jelas.
"""


def test_body_articles_and_bab():
    struct = parse_structure(pages(BODY))
    assert [a.number for a in struct.articles] == ["1", "2", "3"]
    assert struct.articles[0].bab.startswith("BAB I")
    assert struct.articles[1].bab.startswith("BAB II")
    assert struct.has_structure


def test_attachment_articles_are_separated():
    struct = parse_structure(pages(BODY))
    # The "Pasal 2" under LAMPIRAN must not duplicate the body article.
    assert [a.number for a in struct.attachment_articles] == ["2"]
    assert structure_quality(struct)["duplicate_numbers"] == []


def test_ayat_sequence_ignores_cross_references():
    struct = parse_structure(pages(BODY))
    pasal2 = struct.articles[1]
    # Exactly three ayat: the "(1)"/"(2)" inside ayat (3) are references.
    assert [n for n, _ in pasal2.ayat] == ["1", "2", "3"]
    assert "bursa efek" in pasal2.ayat[2][1]


def test_seojk_roman_sections():
    text = """SURAT EDARAN OTORITAS JASA KEUANGAN

I. KETENTUAN UMUM
Dalam Surat Edaran ini yang dimaksud dengan Pelaku Usaha.

II. PUBLIKASI PENANGANAN PENGADUAN
Pelaku usaha wajib mempublikasikan prosedur.

III. KETENTUAN PENUTUP
Surat Edaran ini mulai berlaku pada tanggal ditetapkan.
"""
    struct = parse_structure(pages(text))
    assert [s["number"] for s in struct.sections] == ["I", "II", "III"]
    assert struct.has_structure


def test_out_of_sequence_section_stops_collection():
    # Lampiran forms restart their own numbering; they must not be collected.
    text = """I. LAPORAN PROFIL
isi.
II. LAPORAN KEUANGAN
isi.
I. PENDAPATAN
isi.
II. BEBAN
isi.
"""
    struct = parse_structure(pages(text))
    assert [s["number"] for s in struct.sections] == ["I", "II"]


def test_paragraf_judul_title_case_tidak_bocor_ke_ayat():
    """T5 (Fase 2): "Paragraf 2 Bidang Tugas ..." dicetak Title Case, bukan
    kapital semua seperti BAB — tanpa pengecekan tambahan, baris ini lolos
    dari deteksi judul dan nyangkut di akhir teks ayat sebelumnya."""
    text = """BAB I
KETENTUAN UMUM

Bagian Kesatu
Umum

Paragraf 1
Tugas Pengawasan

Pasal 1
(1) Otoritas melakukan pengawasan terhadap Bank.

Paragraf 2
Bidang Tugas Pengawasan Perbankan

Pasal 2
(1) Pengawasan dilakukan secara berkala.
"""
    struct = parse_structure(pages(text))
    assert [a.number for a in struct.articles] == ["1", "2"]
    assert "Paragraf" not in struct.articles[0].text
    assert "Bidang Tugas" not in struct.articles[0].ayat[0][1]
    assert struct.articles[1].paragraf == "Paragraf 2 Bidang Tugas Pengawasan Perbankan"


def test_prosa_berawal_bagian_tidak_disalah_baca_sebagai_judul():
    """Baris prosa yang (karena word-wrap PDF) kebetulan dimulai dengan
    "Bagian" tetap masuk teks ayat — bukan dianggap judul baru."""
    text = """BAB I
KETENTUAN UMUM

Pasal 1
(1) Pelapor wajib menyampaikan laporan sebagaimana diatur dalam
Bagian yang menjadi tanggung jawabnya, paling lambat 10 hari kerja.
"""
    struct = parse_structure(pages(text))
    assert "Bagian yang menjadi tanggung jawabnya" in struct.articles[0].text


def test_pasal_sebaris_diselamatkan_saat_tak_ada_judul_berdiri_sendiri():
    """Sebagian PDF merekatkan judul "Pasal N" ke badan pasalnya. Tanpa
    lintasan sebaris, dokumen seperti ini kehilangan seluruh strukturnya dan
    analisa jatuh ke "Teks dokumen (pasal tidak terbaca)"."""
    text = """BAB I KETENTUAN UMUM

Pasal 1 Dalam Peraturan ini yang dimaksud dengan Pelapor adalah Pihak.

Pasal 2 (1) Pelapor wajib menyampaikan laporan paling lambat 30 hari kerja.

Pasal 2A Pelapor juga wajib mengumumkan laporan tersebut.

Pasal 3 Peraturan ini mulai berlaku pada tanggal diundangkan.

Ditetapkan di Jakarta
"""
    struct = parse_structure(pages(text))
    assert struct.has_structure
    assert [a.number for a in struct.articles] == ["1", "2", "2A", "3"]
    assert struct.articles[0].text == "Dalam Peraturan ini yang dimaksud dengan Pelapor adalah Pihak."
    assert struct.articles[1].ayat[0][1].startswith("Pelapor wajib menyampaikan")


def test_rujukan_pasal_di_awal_baris_bukan_judul_pasal():
    """Lintasan sebaris tidak boleh mengarang struktur dari kalimat yang
    kebetulan dimulai dengan rujukan "Pasal N"."""
    text = """Ketentuan peralihan berlaku sejak diundangkan.

Pasal 5 ayat (2) huruf a dicabut dan dinyatakan tidak berlaku.

Pasal 7 dan Pasal 8 diubah sebagaimana mestinya.

Ditetapkan di Jakarta
"""
    struct = parse_structure(pages(text))
    assert not struct.has_structure
    assert struct.articles == []


def test_lintasan_sebaris_tidak_mengubah_dokumen_yang_sudah_terbaca():
    """Dokumen dengan judul pasal berdiri sendiri harus identik hasilnya,
    karena lintasan sebaris hanya dicoba bila lintasan ketat gagal total."""
    ketat = parse_structure(pages(BODY))
    assert [a.number for a in ketat.articles] == ["1", "2", "3"]
    assert ketat.articles[1].bab == "BAB II — Kewajiban"


def test_roman_to_int():
    assert roman_to_int("I") == 1
    assert roman_to_int("IV") == 4
    assert roman_to_int("VIII") == 8
    assert roman_to_int("XIV") == 14
    assert roman_to_int("Q") == 0


def test_empty_input():
    struct = parse_structure([])
    assert struct.articles == []
    assert not struct.has_structure


def test_nomor_pasal_kembar_dari_dua_kolom_tetap_terbaca():
    """Matriks tanggapan mencetak nomor pasal di kolom batang tubuh DAN
    penjelasan; bila keduanya terbaca menyambung, nomornya muncul dua kali."""
    assert _inline_pasal_heading(
        "Pasal 40 Pasal 40 BPR atau BPR Syariah wajib menyelenggarakan TI.", 40
    ) == ("40", "BPR atau BPR Syariah wajib menyelenggarakan TI.")
    pages = [PageText(number=1, source="text-layer", text=(
        "Pasal 1 Pasal 1 BPR atau BPR Syariah wajib menyelenggarakan teknologi informasi.\n"
        "Pasal 2 Pasal 2 BPR atau BPR Syariah wajib menyampaikan laporan kepada Otoritas Jasa Keuangan.\n"
    ))]
    struct = parse_structure(pages, pasal_sebaris=True)
    assert [a.number for a in struct.articles] == ["1", "2"]
    assert struct.articles[0].text.startswith("BPR atau BPR Syariah wajib")
    assert "Pasal 1" not in struct.articles[0].text


def test_judul_bab_yang_tercetak_dua_baris_tidak_terpotong():
    pages = [PageText(number=1, source="text-layer", text=(
        "BAB IX\n"
        "PENGENDALIAN DAN AUDIT INTERN BPR\n"
        "DAN BPR SYARIAH\n"
        "Pasal 1\n"
        "BPR wajib menyelenggarakan audit intern.\n"
    ))]
    struct = parse_structure(pages)
    assert struct.babs[0]["title"] == "Pengendalian Dan Audit Intern BPR Dan BPR Syariah"
    assert struct.articles[0].number == "1"
    assert "AUDIT INTERN" not in struct.articles[0].text


def _pasal(teks):
    return {a.number: a for a in parse_structure(pages(teks)).articles}


def test_bagian_berurutan_belas_tidak_bocor_ke_pasal_sebelumnya():
    # UAT Fase 3-4 No 10: "Bagian Kedua Belas" dulu terbaca Bagian "Kedua" berjudul
    # "Belas", sehingga judul aslinya masuk ekor pasal sebelumnya.
    a = _pasal("Pasal 25\nEmiten wajib mengungkapkan benturan kepentingan.\n\n"
               "Bagian Kedua Belas\nPerpajakan\n\nPasal 26\nEmiten wajib membayar pajak.\n")
    assert a["25"].text == "Emiten wajib mengungkapkan benturan kepentingan."
    assert a["26"].bagian == "Bagian Kedua Belas Perpajakan"


def test_judul_bagian_tanpa_kata_bagian_dibuang_dari_ekor_pasal():
    # Matriks tanggapan: judul Bagian tercetak tanpa kata "Bagian" (Pasal 34 Agustus_03_in).
    a = _pasal("Pasal 34\nDireksi wajib menyusun kebijakan.\nPenanganan Benturan Kepentingan\n\n"
               "Pasal 35\nDireksi wajib mengungkapkan benturan kepentingan.\n")
    assert a["34"].text == "Direksi wajib menyusun kebijakan."


def test_ekor_pasal_dipertahankan_bila_bukan_judul():
    # Setelah titik dua, baris berikutnya adalah isi (pasal perubahan), bukan judul.
    a = _pasal("Pasal 1\nKetentuan Pasal 5 diubah, sehingga berbunyi sebagai berikut:\nCuti Besar\n\n"
               "Pasal 2\nPeraturan ini mulai berlaku.\n")
    assert a["1"].text.endswith("Cuti Besar")
    # Kalimat yang terpotong ganti baris juga tidak dibuang.
    a = _pasal("Pasal 1\nLaporan disampaikan kepada\nDewan Komisaris\n\nPasal 2\nCukup.\n")
    assert a["1"].text.endswith("Dewan Komisaris")
def test_judul_bab_mempertahankan_singkatan():
    # UAT Fase 1-2 No 22: "KP2KS" dulu terbaca "Kp2Ks" karena str.title().
    s = parse_structure(pages("BAB III\nKOMITE KP2KS DAN DIREKSI BPR\n\nPasal 5\nIsi pasal.\n"))
    assert s.babs[0]["title"] == "Komite KP2KS Dan Direksi BPR"
    assert s.articles[0].bab == "BAB III — Komite KP2KS Dan Direksi BPR"
