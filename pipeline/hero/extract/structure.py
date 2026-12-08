"""Parse the BAB / Bagian / Pasal / ayat hierarchy of a regulation.

URD 3.3: "Ekstraksi struktur dokumen (bab, pasal, ayat) berdasarkan pola
penomoran baku." The resulting Article list is the unit of comparison for
harmonisation (URD 3.4) and for the PoV response checklist (URD 3.5).
"""
from __future__ import annotations

import re

from hero.models import Article, DocumentStructure, PageText

ROMAN = r"[IVXLCDM]+"

RE_BAB = re.compile(rf"^\s*(?:BAB|CHAPTER)\s+({ROMAN})\b\s*(.*)$",
                    re.IGNORECASE)
# Urutan bertingkat — "Kedua Belas", "Kedua Puluh Satu" — adalah SATU nomor. Dulu
# hanya kata pertama yang diambil, sehingga "Belas" dikira judul dan judul aslinya
# ("Perpajakan") bocor ke ekor pasal sebelumnya (temuan UAT Fase 3-4 No 10).
_URUTAN = (r"\w+(?:\s+(?:BELAS|PULUH)(?:\s+(?:SATU|DUA|TIGA|EMPAT|LIMA|ENAM|TUJUH|DELAPAN"
           r"|SEMBILAN))?)?")
RE_BAGIAN = re.compile(rf"^\s*BAGIAN\s+({_URUTAN})\b\s*(.*)$", re.IGNORECASE)
RE_PARAGRAF = re.compile(rf"^\s*PARAGRAF\s+({_URUTAN})\b\s*(.*)$", re.IGNORECASE)
# "Pasal 12" / "Pasal 12A" / "Pasal 12 ayat (2)" — the heading form stands alone.
# "Article N" is the heading used in the English translations.
RE_PASAL = re.compile(r"^\s*(?:PASAL|ARTICLE)\s+(\d+[A-Za-z]?)\s*$",
                      re.IGNORECASE)
RE_PASAL_INLINE = re.compile(r"^\s*(?:PASAL|ARTICLE)\s+(\d+[A-Za-z]?)\b\s*(.*)$",
                             re.IGNORECASE)
# Keputusan (KEPDK, KEPMEN, …) tidak berpasal: isinya diktum KESATU, KEDUA, … yang
# berkedudukan setara pasal. Huruf besar saja (case-sensitive) — di batang tubuh
# peraturan berpasal kata itu tidak pernah berdiri di awal baris.
DIKTUM_ORDINAL = {n: i for i, n in enumerate(
    "SATU DUA TIGA EMPAT LIMA ENAM TUJUH DELAPAN SEMBILAN SEPULUH SEBELAS DUABELAS TIGABELAS "
    "EMPATBELAS LIMABELAS".split(), 1)}
RE_DIKTUM = re.compile(r"^\s*KE(" + "|".join(DIKTUM_ORDINAL) + r")\b\s*[:.\-]?\s*(.*)$")
# The marker may stand alone on its line, so the text part is optional.
RE_AYAT = re.compile(r"^\s*\((\d{1,2})\)\s*(.*)$")
# The closing formula ends the normative body. Matched case-insensitively
# because the signing block is set in mixed case.
# "I. KETENTUAN UMUM" — the section heading form used by Surat Edaran.
# Only I/V/X numerals: a lone "C." or "L." is an outline letter in a lampiran
# form, not section 100 or 50.
RE_SECTION = re.compile(
    r"^\s*(X{0,3}(?:IX|IV|V?I{0,3}))\.\s+([A-Z][A-Z0-9\s,./()\-]{3,80})\s*$")

RE_CLOSING = re.compile(
    r"^\s*(?:Ditetapkan\s+di|Diundangkan\s+di|Enacted\s+in|Promulgated\s+in|"
    r"Agar\s+setiap\s+orang\s+mengetahuinya)\b", re.IGNORECASE)
# The promulgation stamp is always all-caps. Case-SENSITIVE on purpose: the
# mixed-case "Lembaran Negara Republik Indonesia Nomor 5253)" that appears in
# every Mengingat citation must not be mistaken for the end of the body.
RE_PROMULGATION = re.compile(
    r"^\s*(?:TAMBAHAN\s+)?LEMBARAN\s+NEGARA\s+REPUBLIK\s+INDONESIA\b")
# Lampiran and Penjelasan both restate "Pasal N" as citations.
RE_LAMPIRAN = re.compile(r"^\s*(?:LAMPIRAN|PENJELASAN)\b")

_MAX_HEADING_LEN = 120

# Singkatan yang tetap kapital di judul BAB/Bagian/Paragraf. Kata ber-angka ("KP2KS", "P2P")
# selalu dianggap singkatan — str.title() membuatnya "Kp2Ks" (temuan UAT Fase 1-2 No 22).
_SINGKATAN_JUDUL = {"OJK", "BPR", "BPRS", "IT", "TI", "APU", "PPT", "LJK", "BUS", "UUS", "PT",
                    "RI", "BI", "IKNB", "LPS", "BUMN", "UMKM", "ESG", "API", "DPR", "PUJK",
                    "LKM", "LKMS", "BUK", "SRO", "KSEI", "KPEI", "BEI", "LPP", "TPPU", "TPPT"}


def _judul(teks: str) -> str:
    """Seperti ``str.title()``, tetapi singkatan dan kata ber-angka tetap kapital."""
    def kata(m: re.Match[str]) -> str:
        w = m.group(0)
        if any(c.isdigit() for c in w) or w.upper() in _SINGKATAN_JUDUL:
            return w.upper()
        return w[:1].upper() + w[1:].lower()
    return re.sub(r"[^\W_]+", kata, teks)

# Kata yang menyusul nomor pasal dalam RUJUKAN, bukan dalam judul pasal:
# "… sebagaimana dimaksud dalam Pasal 5 ayat (2) huruf a".
_RUJUKAN_LANJUTAN = re.compile(
    r"^(?:ayat|huruf|angka|sampai|s\.d\.|dan|atau|serta|tersebut|ini)\b", re.IGNORECASE)


_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10}


def roman_to_int(numeral: str) -> int:
    """Convert I..XXXIX. Returns 0 for anything unparseable."""
    total, prev = 0, 0
    for char in reversed(numeral.upper()):
        value = _ROMAN_VALUES.get(char, 0)
        if not value:
            return 0
        total = total - value if value < prev else total + value
        prev = max(prev, value)
    return total


def _is_heading_like(line: str) -> bool:
    """Headings are short and mostly uppercase in Indonesian legal drafting."""
    stripped = line.strip()
    if not stripped or len(stripped) > _MAX_HEADING_LEN:
        return False
    letters = [c for c in stripped if c.isalpha()]
    if not letters:
        return False
    return sum(c.isupper() for c in letters) / len(letters) > 0.7


# Connectors that stay lower-case inside an otherwise Title-Case heading.
_HEADING_CONNECTORS = {"dan", "atau", "yang", "dari", "untuk", "pada", "di",
                       "ke", "oleh", "dengan", "serta", "dalam", "bagi",
                       "tentang", "antara", "atas"}


def _is_heading_titlecase(line: str) -> bool:
    """Second heading test, for "Bagian"/"Paragraf" lines ``_is_heading_like``
    misses (Fase 2 finding T5).

    BAB headings print in full caps ("BAB II KETENTUAN UMUM"); Bagian and
    Paragraf headings are routinely printed Title Case instead ("Paragraf 2
    Bidang Tugas Pengawasan Perbankan"). Without this, such a line fails the
    all-caps gate, is never recognised as a heading, and leaks into the
    ayat text right after it instead of being skipped.

    Guarded two ways against matching an ordinary sentence that merely
    starts a printed line with "Bagian"/"Paragraf" after a PDF line wrap:
    every non-connector word must start with a capital letter, and the line
    must not end the way a prose sentence does (".", ",", ";", ":").
    """
    stripped = line.strip()
    if not stripped or len(stripped) > _MAX_HEADING_LEN or stripped[-1] in ".,;:":
        return False
    words = [w for w in re.split(r"\s+", stripped) if any(c.isalpha() for c in w)]
    major = [w for w in words if w.lower() not in _HEADING_CONNECTORS]
    if not major:
        return False
    return all(w[0].isupper() for w in major if w[0].isalpha())


def _buang_judul_di_ekor(buf: list[str]) -> None:
    """Judul bagian yang tertinggal di ekor pasal, sebelum pasal berikutnya.

    Pada matriks tanggapan, judul Bagian kerap tercetak tanpa kata "Bagian"
    di kolom batang tubuh ("Penanganan Benturan Kepentingan"), sehingga ikut
    menjadi kalimat terakhir pasal sebelumnya (temuan UAT Fase 3-4 No 10,
    Pasal 34). Dibuang hanya bila: baris terakhir berbentuk judul (huruf
    kapital/Title Case, tanpa tanda baca kalimat), minimal dua kata, dan baris
    sebelumnya MENUTUP kalimat — jadi kalimat yang terpotong ganti baris tidak
    ikut terbuang.
    """
    isi = [i for i, x in enumerate(buf) if x.strip()]
    if len(isi) < 2:
        return
    akhir = buf[isi[-1]].strip()
    sebelum = buf[isi[-2]].strip()
    if len(akhir.split()) < 2 or akhir[-1] in ".,;:" or not sebelum or sebelum[-1] not in ".;":
        return
    if RE_PASAL_INLINE.match(akhir) or re.match(r"^\(?\d", akhir):
        return
    if _is_heading_like(akhir) or _is_heading_titlecase(akhir):
        del buf[isi[-1]:]


def _split_ayat(body: str) -> list[tuple[str, str]]:
    """Split a pasal into its ayat.

    Ayat are always numbered sequentially from (1), so only a marker matching
    the next expected number opens a new ayat. That is what separates a real
    "(2)" heading from the "(2)" of a cross-reference such as
    "sebagaimana dimaksud pada ayat (1) dan ayat (2)".
    """
    ayat: list[tuple[str, str]] = []
    current_num: str | None = None
    buf: list[str] = []
    expected = 1
    for line in body.split("\n"):
        m = RE_AYAT.match(line)
        if m and int(m.group(1)) == expected:
            if current_num is not None:
                ayat.append((current_num, "\n".join(buf).strip()))
            current_num, buf = m.group(1), [m.group(2)]
            expected += 1
        elif current_num is not None:
            buf.append(line)
    if current_num is not None:
        ayat.append((current_num, "\n".join(buf).strip()))
    return [(n, t) for n, t in ayat if t]


def _buang_nomor_kembar(number: str, rest: str) -> str:
    """Buang "Pasal N" kedua yang berurutan: "Pasal 41 Pasal 41 BPR wajib …".

    Dokumen matriks tanggapan mencetak nomor pasal di kolom batang tubuh DAN
    di kolom penjelasan. Bila kedua kolom terbaca menyambung, nomornya muncul
    dua kali dan sisa barisnya menjadi "Pasal 41 BPR wajib …" — bukan pembuka
    ketentuan, sehingga pasalnya tetap tak terbaca (temuan QA 15 Nov).
    """
    kembar = re.match(rf"(?:PASAL|ARTICLE)\s+{re.escape(number)}\b\s*(.*)$",
                      rest, re.IGNORECASE)
    return kembar.group(1).strip() if kembar else rest


def _inline_pasal_heading(stripped: str, expected: int) -> tuple[str, str] | None:
    """Apakah ``stripped`` judul "Pasal N" yang direkatkan ke badan pasalnya?

    Only told apart from a citation by context, so three signals must agree:
    the number continues the run of articles (like diktum and section
    numbering elsewhere here), the body does not read as the rest of a
    citation, and it opens the way a provision does — a capital or "(1)".

    Mengembalikan (nomor, badan pasal) atau ``None``.
    """
    m = RE_PASAL_INLINE.match(stripped)
    if m is None:
        return None
    number = m.group(1)
    rest = _buang_nomor_kembar(number, m.group(2).strip())
    if not rest or _RUJUKAN_LANJUTAN.match(rest) or not (rest[0].isupper() or rest[0] == "("):
        return None
    digits = int(re.sub(r"\D", "", number) or 0)
    suffix = number[len(str(digits)):].strip()
    # "Pasal 12A" is inserted after Pasal 12, so it does not advance the run.
    if digits != expected and not (suffix and digits == expected - 1):
        return None
    return number, rest


def parse_structure(pages: list[PageText], *, pasal_sebaris: bool = False) -> DocumentStructure:
    """Walk the document line by line, tracking the current heading context.

    ``pasal_sebaris`` accepts "Pasal N" headings that share a line with their
    body. It is off by default and turned on only by the retry below, when the
    strict pass found no structure at all.
    """
    struct = DocumentStructure()
    if not pages:
        return struct

    cur_bab: str | None = None
    cur_bagian: str | None = None
    cur_paragraf: str | None = None
    pending_bab: str | None = None   # BAB number awaiting its title line
    judul_bab = ""                   # judul BAB yang terkumpul lintas baris
    # Same wrapped-title problem as BAB, for Bagian/Paragraf (Fase 2 finding
    # T5): "Paragraf 2" prints on its own line, its title on the next. Each
    # holds the heading text seen so far while it waits for that next line.
    pending_bagian: str | None = None
    pending_paragraf: str | None = None
    in_attachment = False
    saw_pasal = False       # dokumen berpasal tidak pernah memakai diktum
    diktum_count = 0
    pasal_sebaris_count = 0   # pasal yang sudah dibuka oleh lintasan sebaris
    sections_done = False   # body sections finished, lampiran forms follow

    current: Article | None = None
    buf: list[str] = []

    def close_current() -> None:
        nonlocal current, buf
        if current is not None:
            _buang_judul_di_ekor(buf)
            body = "\n".join(buf).strip()
            current.text = body
            current.ayat = _split_ayat(body)
            if body:
                if current.in_attachment:
                    struct.attachment_articles.append(current)
                else:
                    struct.articles.append(current)
        current, buf = None, []

    def start_article(number: str, page: int) -> None:
        nonlocal current
        close_current()
        current = Article(
            number=number.upper(), text="", bab=cur_bab,
            bagian=cur_bagian, paragraf=cur_paragraf, page=page,
            in_attachment=in_attachment,
        )

    def _take_pending_title(pending: str, stripped: str) -> tuple[str, bool]:
        """Does ``stripped`` continue a pending Bagian/Paragraf heading?

        Only when it reads like a heading itself and isn't the start of
        something else (a new Pasal, BAB, Bagian or Paragraf) — otherwise
        the pending heading simply had no separate title.
        """
        if stripped and (_is_heading_like(stripped) or _is_heading_titlecase(stripped)) \
                and not RE_PASAL_INLINE.match(stripped) \
                and not RE_BAB.match(stripped) and not RE_BAGIAN.match(stripped) \
                and not RE_PARAGRAF.match(stripped):
            return f"{pending} {_judul(stripped)}".strip(), True
        return pending, False

    for page in pages:
        for raw in page.text.split("\n"):
            line = raw.rstrip()
            stripped = line.strip()

            if pending_bab is not None:
                # The line right after "BAB II" is normally its title — dan
                # judul panjang tercetak dalam beberapa baris kapital
                # ("PENGENDALIAN DAN AUDIT INTERN BPR" / "DAN BPR SYARIAH"),
                # yang dulu terpotong di baris pertama saja.
                if stripped and _is_heading_like(stripped) \
                        and not RE_PASAL_INLINE.match(stripped) \
                        and not RE_BAB.match(stripped) and not RE_BAGIAN.match(stripped) \
                        and not RE_PARAGRAF.match(stripped) and not RE_DIKTUM.match(stripped):
                    judul_bab = f"{judul_bab} {stripped}".strip()
                    struct.babs[-1]["title"] = _judul(judul_bab)
                    cur_bab = f"BAB {pending_bab} — {_judul(judul_bab)}"
                    continue
                pending_bab, judul_bab = None, ""
                if struct.babs and cur_bab is None:
                    cur_bab = f"BAB {struct.babs[-1]['number']}"

            if pending_bagian is not None:
                cur_bagian, taken = _take_pending_title(pending_bagian, stripped)
                pending_bagian = None
                if taken:
                    continue

            if pending_paragraf is not None:
                cur_paragraf, taken = _take_pending_title(pending_paragraf, stripped)
                pending_paragraf = None
                if taken:
                    continue

            m = RE_BAB.match(stripped)
            if m and len(stripped) < _MAX_HEADING_LEN:
                close_current()
                number, inline_title = m.group(1).upper(), m.group(2).strip()
                struct.babs.append({
                    "number": number,
                    "title": _judul(inline_title) or None,
                    "page": page.number,
                })
                cur_bab = f"BAB {number}"
                judul_bab = inline_title
                if inline_title:
                    cur_bab += f" — {_judul(inline_title)}"
                pending_bab = number
                cur_bagian = cur_paragraf = None
                pending_bagian = pending_paragraf = None
                continue

            m = RE_BAGIAN.match(stripped)
            if m and (_is_heading_like(stripped) or _is_heading_titlecase(stripped)):
                cur_bagian = _judul(stripped)
                cur_paragraf = pending_paragraf = None
                if not m.group(2).strip():   # title, if any, is on the next line
                    pending_bagian = cur_bagian
                continue

            m = RE_PARAGRAF.match(stripped)
            if m and (_is_heading_like(stripped) or _is_heading_titlecase(stripped)):
                cur_paragraf = _judul(stripped)
                if not m.group(2).strip():
                    pending_paragraf = cur_paragraf
                continue

            m = RE_PASAL.match(stripped)
            nomor_pasal = m.group(1) if m else None
            inline_body = ""
            if m is None and pasal_sebaris and not in_attachment:
                sebaris = _inline_pasal_heading(stripped, pasal_sebaris_count + 1)
                if sebaris is not None:
                    nomor_pasal, inline_body = sebaris
                    # Nomor pokok, bukan jumlah pasal: "Pasal 2A" menyisip di
                    # antara 2 dan 3, jadi ia tidak memajukan urutan.
                    pasal_sebaris_count = int(re.sub(r"\D", "", nomor_pasal) or 0)
            if nomor_pasal:
                saw_pasal = True
                start_article(nomor_pasal, page.number)
                if inline_body:
                    buf.append(inline_body)
                continue

            # Diktum harus berurutan (KESATU, KEDUA, …) seperti ayat: kata yang sama di
            # tengah kalimat atau di lampiran tidak membuka unit baru.
            m = RE_DIKTUM.match(stripped)
            if m and not saw_pasal and not in_attachment \
                    and DIKTUM_ORDINAL[m.group(1)] == diktum_count + 1:
                diktum_count += 1
                start_article(f"KE{m.group(1)}", page.number)
                if m.group(2):
                    buf.append(m.group(2))
                continue

            # Section headings are recorded but do not interrupt article
            # collection: a regulation with pasal never uses them in its body.
            m = RE_SECTION.match(stripped)
            if m and m.group(1) and not in_attachment and not sections_done:
                value = roman_to_int(m.group(1))
                # Body sections run I, II, III… without gaps. A numeral that
                # breaks the run means the lampiran forms have started, and
                # those restart their own numbering on every table.
                if value != len(struct.sections) + 1:
                    sections_done = True
                    continue
                struct.sections.append({
                    "number": m.group(1),
                    "title": _judul(m.group(2).strip()),
                    "page": page.number,
                })
                if current is None:
                    cur_bagian = f"{m.group(1)}. {_judul(m.group(2).strip())}"
                continue

            # Everything past the closing formula is lampiran/penjelasan
            # material, where "Pasal N" is a citation rather than a heading.
            if (RE_CLOSING.match(stripped) or RE_PROMULGATION.match(stripped)
                    ) and (struct.articles or struct.sections
                           or current is not None):
                close_current()
                in_attachment = True
                cur_bab = cur_bagian = cur_paragraf = None
                continue

            if RE_LAMPIRAN.match(stripped) and _is_heading_like(stripped) and (
                    struct.articles or struct.sections or current is not None):
                close_current()
                in_attachment = True
                cur_bab = cur_bagian = cur_paragraf = None
                continue

            if current is not None:
                buf.append(line)

    close_current()
    struct.has_structure = bool(struct.articles or struct.sections)
    if not struct.has_structure and not pasal_sebaris:
        # Tak satu pun "Pasal N" berdiri sendiri: ekstraktor merekatkan setiap
        # judul ke badan pasalnya. Coba sekali lagi menerima bentuk sebaris —
        # lebih baik daripada analisa jatuh ke kalimat tanpa rujukan pasal.
        retry = parse_structure(pages, pasal_sebaris=True)
        if retry.articles:
            return retry
    return struct


def article_index(struct: DocumentStructure) -> dict[str, Article]:
    """Map 'Pasal 5' -> Article, keeping the first occurrence of each."""
    idx: dict[str, Article] = {}
    for art in struct.articles:
        idx.setdefault(art.number, art)
    return idx


def structure_quality(struct: DocumentStructure) -> dict[str, object]:
    """Sanity signals for the parse, so a bad extraction is visible."""
    numbers = [a.number for a in struct.articles]
    plain = [int(re.sub(r"\D", "", n) or 0) for n in numbers]
    ascending = all(a <= b for a, b in zip(plain, plain[1:]))
    return {
        "article_count": len(struct.articles),
        "section_count": len(struct.sections),
        "attachment_article_count": len(struct.attachment_articles),
        "numbering_ascending": ascending,
        "duplicate_numbers": sorted(
            {n for n in numbers if numbers.count(n) > 1}),
        "starts_at_pasal_1": bool(plain) and plain[0] == 1,
    }
