"""PDF text extraction with automatic OCR fallback.

Strategy per document:
  1. Read the embedded text layer with PyMuPDF (fast, exact).
  2. Any page whose text layer is thinner than ``min_chars_per_page`` is
     treated as image-only, rendered at ``dpi`` and sent through Tesseract.
This keeps born-digital regulations cheap while still handling scanned ones.
"""
from __future__ import annotations

import logging
import re
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf

from hero.config import OcrSettings, PdfSettings
from hero.extract.kolom import RencanaKolom, garis_halaman, rencana_matriks, teks_matriks
from hero.extract.ocr import ocr_pixmap_bytes, tesseract_available
from hero.models import ExtractionResult, PageText

log = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"


def repair_pdf(path: Path) -> Path | None:
    """Rebuild a malformed PDF's cross-reference table with pikepdf/qpdf.

    Government-produced PDFs are sometimes technically broken (truncated
    xref, incorrect object offsets) in ways that PyMuPDF refuses to open but
    that a full re-serialisation fixes. Returns a path to a repaired temp
    copy, or ``None`` if pikepdf is unavailable or repair also fails.
    """
    try:
        import pikepdf
    except ImportError:
        log.debug("pikepdf not installed; skipping repair attempt")
        return None
    try:
        tmp = Path(tempfile.mkstemp(suffix=".pdf", prefix="hero_repair_")[1])
        with pikepdf.open(path) as pdf:
            pdf.save(tmp)
        return tmp
    except Exception as exc:  # noqa: BLE001 - repair is best-effort
        log.warning("pikepdf could not repair %s: %s", path.name, exc)
        return None


def _authenticate(doc: "pymupdf.Document", passwords: list[str]) -> str | None:
    """Try the blank password, then each configured candidate. Returns the
    password that worked, or ``None`` if the document stayed locked."""
    for pw in ("", *passwords):
        if doc.authenticate(pw):
            return pw
    return None


def is_pdf(path: Path) -> bool:
    """Validate by magic bytes, not by extension (URD 3.2: validasi format)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(1024)
    except OSError:
        return False
    return PDF_MAGIC in head[:1024]


def probe_pdf(path: Path, pdf_settings: PdfSettings | None = None) -> dict:
    """Cheap inspection: page count, encryption, whether a text layer exists."""
    pdf_cfg = pdf_settings or PdfSettings()
    info = {
        "valid": False, "page_count": 0, "encrypted": False,
        "has_text_layer": False, "error": None, "pdf_metadata": {},
        "repaired": False, "password_required": False,
    }
    if not is_pdf(path):
        info["error"] = "not a PDF (magic bytes missing)"
        return info

    open_path = path
    try:
        doc = pymupdf.open(open_path)
    except Exception:  # noqa: BLE001
        repaired = repair_pdf(path) if pdf_cfg.attempt_repair else None
        if repaired is None:
            info["error"] = "cannot open PDF (corrupt or unsupported structure)"
            return info
        try:
            doc = pymupdf.open(repaired)
            info["repaired"] = True
            open_path = repaired
        except Exception as exc:  # noqa: BLE001
            info["error"] = f"{type(exc).__name__}: {exc}"
            return info

    try:
        with doc:
            info["encrypted"] = bool(doc.is_encrypted)
            if doc.is_encrypted:
                if _authenticate(doc, pdf_cfg.candidate_passwords) is None:
                    info["error"] = "encrypted / password protected"
                    info["password_required"] = True
                    info["valid"] = True
                    return info
            info["page_count"] = doc.page_count
            info["pdf_metadata"] = {
                k: v for k, v in (doc.metadata or {}).items() if v
            }
            # Sample the first few pages: a scan has essentially no text layer,
            # a born-digital regulation has hundreds of characters per page.
            probe_pages = min(doc.page_count, 5)
            chars = sum(
                len(doc[i].get_text("text").strip()) for i in range(probe_pages)
            )
            info["has_text_layer"] = chars > 20 * probe_pages
            info["valid"] = True
    except Exception as exc:  # noqa: BLE001 - report, never crash the pipeline
        info["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if open_path != path:
            open_path.unlink(missing_ok=True)
    return info


# --------------------------------------------------------------------------
# Text cleanup
# --------------------------------------------------------------------------
_LIGATURES = {
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi",
    "ﬄ": "ffl", "‘": "'", "’": "'", "“": '"',
    "”": '"', "–": "-", "—": "-", " ": " ",
}
# Pemenggalan di ujung baris disambung TANPA tanda hubung ("menyam-\npaikan" -> "menyampaikan"),
# kecuali bila tanda hubungnya memang bagian dari katanya: kata ulang ("undang-undang",
# "masing-masing", "sehari-hari") atau nama diri ("Undang-Undang"). Dulu semuanya disambung,
# sehingga dasar hukum tertulis "UndangUndang" (temuan QA #5).
_HYPHEN_BREAK = re.compile(r"(\w+)-[ \t]*\n[ \t]*(\w+)")


def _ulang_sebagian(kiri: str, kanan: str) -> bool:
    """Kata ulang berimbuhan: bagian kanan DIMULAI dengan akar yang juga menutup bagian kiri.

    "kehati-/hatian" -> akar "hati" menutup "kehati" dan membuka "hatian", jadi tanda hubungnya
    bagian dari katanya ("kehati-hatian", bukan "kehatihatian" — temuan QA 8 Des).
    Pemenggalan biasa tidak cocok: "menyam-/paikan" tidak punya akar bersama.
    """
    for n in range(len(kanan), 3, -1):
        if kiri.endswith(kanan[:n]):
            return True
    return False


def _sambung_penggalan(m: "re.Match[str]") -> str:
    kiri, kanan = m.group(1), m.group(2)
    kr, kn = kiri.lower(), kanan.lower()
    ulang = kr == kn or (len(kn) >= 4 and kr.endswith(kn)) or _ulang_sebagian(kr, kn)
    return f"{kiri}-{kanan}" if (kanan[:1].isupper() or ulang) else f"{kiri}{kanan}"
_MULTI_BLANK = re.compile(r"\n{3,}")
_TRAILING_WS = re.compile(r"[ \t]+\n")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")


def clean_text(text: str) -> str:
    """Normalise unicode, join hyphenated line breaks, squeeze whitespace."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    for src, dst in _LIGATURES.items():
        text = text.replace(src, dst)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _HYPHEN_BREAK.sub(_sambung_penggalan, text)
    text = _TRAILING_WS.sub("\n", text)
    text = _MULTI_SPACE.sub(" ", text)
    text = _MULTI_BLANK.sub("\n\n", text)
    return text.strip()


# A line that opens a new structural unit must never be merged into the one
# above it, or the Pasal/ayat parser loses its anchors.
_STRUCTURAL_START = re.compile(
    r"^\s*(?:"
    r"\(\d{1,2}\)"                    # ayat marker: (1)
    r"|\d{1,2}\.(?:\s|$)"             # numbered definition: 1.
    r"|[a-z]\.(?:\s|$)"                # lettered point: a.
    r"|BAB\s|BAGIAN\s|PARAGRAF\s|PASAL\s|Pasal\s|CHAPTER\s|Article\s|ARTICLE\s"
    r"|LAMPIRAN|PENJELASAN|MEMUTUSKAN|MENETAPKAN"
    r"|Menimbang|Mengingat|Ditetapkan|Diundangkan"
    r"|Yth\.|-\s*\d+\s*-"
    r")")
# A paragraph continues only if the previous line stopped mid-sentence.
_SENTENCE_END = re.compile(r"[.;:!?]['\")\]]?$")
# A standalone structural heading must not absorb the line that follows it.
_HEADING_LINE = re.compile(
    r"^(?:BAB\s+[IVXLCDM]+|CHAPTER\s+[IVXLCDM]+|BAGIAN\s+\w+|PARAGRAF\s+\w+"
    r"|PASAL\s+\d+[A-Za-z]?|ARTICLE\s+\d+[A-Za-z]?)\s*$",
    re.IGNORECASE)
# Bare page numbers: "- 4 -", "4", "- 12".
_PAGE_NUMBER_LINE = re.compile(r"^-{0,2}\s*\d{1,4}\s*-{0,2}$")
# Some layouts place the "-2-" footer in the text stream immediately before
# the first word of the next page, giving "-2Indonesia Nomor 106/OJK);".
_LEADING_PAGE_NUMBER = re.compile(r"^-\s?\d{1,4}\s?-?\s*(?=[A-Za-z(])")
# A list marker alone on its line ("a.", "1.", "(2)") always owns the text
# on the next line, whatever punctuation it ends with.
_BARE_MARKER = re.compile(r"^(?:\(\d{1,2}\)|\d{1,2}\.|[a-z]\.|[IVXLC]{1,6}\.)$")


def reflow_paragraphs(text: str) -> str:
    """Rejoin words that justified-text extraction split across lines.

    OJK "SALINAN" PDFs position each word independently, so PyMuPDF emits
    "Pelapor\nmenyusun\ndan\nmenyampaikan". Left alone, that wrecks sentence
    splitting, summaries and any diff between two documents.
    """
    out: list[str] = []
    for raw in (text or "").split("\n"):
        line = raw.strip()
        if not line:
            out.append("")
            continue
        if _PAGE_NUMBER_LINE.match(line):
            out.append(line)   # kept as its own line so the footer strip sees it
            continue
        if out and out[-1] and _BARE_MARKER.match(out[-1]):
            out[-1] = f"{out[-1]} {line}"
            continue
        if (out and out[-1] and not _STRUCTURAL_START.match(line)
                and " | " not in line and " | " not in out[-1]
                and not _SENTENCE_END.search(out[-1])
                and not _HEADING_LINE.match(out[-1])
                and not _PAGE_NUMBER_LINE.match(out[-1])
                and not _is_all_caps_heading(out[-1])
                and not _is_all_caps_heading(line)):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return "\n".join(out)


def _is_all_caps_heading(line: str) -> bool:
    letters = [c for c in line if c.isalpha()]
    if not letters or len(line) > 90:
        return False
    return sum(c.isupper() for c in letters) / len(letters) > 0.85


# Words that put a bare number in a citation or a quantity, before / after it.
_CITES_BEFORE = re.compile(r"(?:\bNomor|\bNOMOR|\bTahun|\bTAHUN|\bRp\.?|\bke-|\bsebanyak)\s*$")
_CITES_AFTER = re.compile(
    r"^(?:Tahun|TAHUN|tentang|TENTANG|hari|bulan|tahun|persen|%|kali|\(|/)")
# Rejoin "Nomor\n21\nTahun" once the number is kept.
_CITATION_BREAK = re.compile(r"\b(Nomor|NOMOR|Tahun|TAHUN)[ \t]*\n[ \t]*(\d{1,4})[ \t]*\n[ \t]*")


def _in_citation(lines: list[str], i: int) -> bool:
    prev = next((x.strip() for x in reversed(lines[:i]) if x.strip()), "")
    nxt = next((x.strip() for x in lines[i + 1:] if x.strip()), "")
    return bool(_CITES_BEFORE.search(prev) or _CITES_AFTER.match(nxt))


_LONE_MARKER = re.compile(r"^(?:\(?\d{1,3}[.)]?|[a-zA-Z][.)]|[-–•;:,.]|[IVX]{1,4}\.?)$")


def garbled_text_layer(raw: str, min_lines: int = 15, ratio: float = 0.25) -> bool:
    """A text layer that scatters words into single letters ("s\nd\nm\np\ni").

    Such pages have plenty of characters, so the "<120 chars → OCR" rule never
    fires, yet nothing on them is readable. Measured on the KB: 15 of 6,529
    pages (0.23%) cross this line, so OCR-ing them costs little.
    """
    lines = [x.strip() for x in (raw or "").split("\n") if x.strip()]
    if len(lines) < min_lines:
        return False
    short = sum(1 for x in lines if len(x) <= 2 and not _LONE_MARKER.match(x))
    return short / len(lines) > ratio


def strip_repeated_lines(pages: list[PageText], threshold: float = 0.6) -> None:
    """Remove running headers/footers and page numbers, in place.

    Page numbers and "Otoritas Jasa Keuangan" banners otherwise pollute every
    summary and every harmonisation diff. Structural headings are never
    candidates: digits are normalised to '#' when lines are compared, so
    "Pasal 2", "Pasal 3" and "Pasal 5" would otherwise look like one repeated
    line and a short regulation would lose its headings entirely.
    """
    boilerplate: set[str] = set()
    # Repetition only means "running header" when there are enough pages.
    if len(pages) >= 6:
        counts: dict[str, int] = {}
        for page in pages:
            lines = page.text.split("\n")
            for line in lines[:3] + lines[-3:]:
                stripped = line.strip()
                if _HEADING_LINE.match(stripped) or _STRUCTURAL_START.match(stripped):
                    continue
                key = re.sub(r"\d+", "#", stripped)
                if 3 < len(key) < 90:
                    counts[key] = counts.get(key, 0) + 1
        cutoff = max(4, int(len(pages) * threshold))
        boilerplate = {k for k, v in counts.items() if v >= cutoff}

    for page in pages:
        kept = []
        lines = page.text.split("\n")
        for i, line in enumerate(lines):
            stripped = line.strip()
            # Page numbers migrate into the body when a footer sits mid-column —
            # but in "Undang-Undang Nomor\n21\nTahun\n2011" the bare lines are the
            # citation itself. Dropping them erased the numbers of legal
            # references (and of a document's own identity) in 10% of the KB.
            if _PAGE_NUMBER_LINE.match(stripped) and not _in_citation(lines, i):
                continue
            if boilerplate and re.sub(r"\d+", "#", stripped) in boilerplate:
                continue
            kept.append(line)
        text = _MULTI_BLANK.sub("\n\n", "\n".join(kept)).strip()
        page.text = _CITATION_BREAK.sub(r"\1 \2 ", text)
        page.text = _LEADING_PAGE_NUMBER.sub("", page.text)
        page.char_count = len(page.text)


# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Urutan baca halaman. ``get_text("text")`` mengikuti urutan PENGGAMBARAN di berkas, bukan
# urutan visual. Untuk prosa keduanya sama; untuk tabel dan bagan hasil ekspor (satu bentuk
# per sel, digambar acak) hasilnya bercampur: "Ketua Tim Penanggung Jawab / Evaluasi …".
# Halaman hanya disusun ulang bila urutan bloknya terbukti acak, supaya prosa dan halaman
# dua kolom (terjemahan Inggris OJK/BI) tidak ikut berubah.
# ---------------------------------------------------------------------------
_LONCAT_PT = 3.0            # blok berikutnya lebih tinggi dari yang sebelumnya = loncatan ke atas
_MIN_BLOK = 6
_MIN_LONCATAN = 3
_RASIO_LONCATAN = 0.15      # halaman dua kolom hanya punya ±1 loncatan
_JARAK_SEL = 1.2            # celah horizontal > 1,2 × tinggi kata = pindah sel


def urutan_acak(boxes: list[tuple]) -> bool:
    """Apakah kotak-kotak (dalam urutan berkas) sering melompat ke atas halaman?"""
    if len(boxes) < _MIN_BLOK:
        return False
    naik = sum(1 for a, b in zip(boxes, boxes[1:]) if b[1] < a[1] - _LONCAT_PT)
    return naik >= _MIN_LONCATAN and naik / (len(boxes) - 1) >= _RASIO_LONCATAN


def susun_baris(words: list[tuple]) -> str:
    """Kata (x0, y0, x1, y1, teks, …) → teks baris demi baris, atas→bawah, kiri→kanan.

    Dibaca per KATA, bukan per blok: PyMuPDF menggabungkan teks berdekatan ke satu blok dengan
    urutan internal berkas ("Tahapan No" untuk sel "No" lalu "Tahapan"). Satu baris = kata yang
    rentang vertikalnya tumpang-tindih ≥ separuh tinggi kata terpendek di baris itu; celah lebar
    antarkata di satu baris menandai pindah sel (" | ")."""
    baris: list[list[tuple]] = []
    y0 = y1 = tmin = 0.0
    for w in sorted(words, key=lambda w: (w[1], w[0])):
        tinggi = max(w[3] - w[1], 1.0)
        if baris and min(y1, w[3]) - max(y0, w[1]) >= 0.5 * min(tinggi, tmin):
            baris[-1].append(w)
            y0, y1, tmin = min(y0, w[1]), max(y1, w[3]), min(tmin, tinggi)
        else:
            baris.append([w])
            y0, y1, tmin = w[1], w[3], tinggi
    out = []
    for r in baris:
        r.sort(key=lambda w: w[0])
        teks = r[0][4]
        for a, b in zip(r, r[1:]):
            teks += (" | " if b[0] - a[2] > _JARAK_SEL * max(a[3] - a[1], 1.0) else " ") + b[4]
        out.append(teks)
    return "\n".join(out)


def page_text(page, rencana: "RencanaKolom | None" = None) -> str:
    """Teks halaman dalam urutan baca bila urutan berkasnya terbukti acak; selain itu apa adanya.

    ``rencana`` berisi kolom tabel dokumen bila berkasnya berbentuk matriks
    tanggapan; halaman lalu dibaca kolom demi kolom, bukan baris demi baris.
    """
    if rencana is not None:
        teks = teks_matriks(page, rencana)
        # Kosong pada halaman yang memang bertabel berarti batang tubuhnya kosong di situ;
        # hanya halaman tanpa tabel (sampul, lampiran) yang dibaca apa adanya.
        if teks.strip() or len(garis_halaman(page)[0]) > 2:
            return teks
    blocks = [b for b in page.get_text("blocks") if b[6] == 0 and b[4].strip()]
    if not urutan_acak(blocks):
        return page.get_text("text")
    return susun_baris(page.get_text("words"))


def extract_pdf(
    path: Path,
    ocr_settings: OcrSettings | None = None,
    pdf_settings: PdfSettings | None = None,
    force_ocr: bool = False,
    max_workers: int = 4,
) -> ExtractionResult:
    """Extract text from ``path``, OCR-ing any page that lacks a text layer."""
    ocr_cfg = ocr_settings or OcrSettings()
    pdf_cfg = pdf_settings or PdfSettings()
    started = time.perf_counter()
    result = ExtractionResult(path=path)

    if not is_pdf(path):
        result.error = "not a PDF (magic bytes missing)"
        return result

    open_path = path
    try:
        doc = pymupdf.open(open_path)
    except Exception:  # noqa: BLE001
        repaired = repair_pdf(path) if pdf_cfg.attempt_repair else None
        if repaired is None:
            result.error = "cannot open PDF (corrupt or unsupported structure)"
            return result
        try:
            doc = pymupdf.open(repaired)
            open_path, result.repaired = repaired, True
        except Exception as exc:  # noqa: BLE001
            result.error = f"cannot open PDF even after repair: {exc}"
            repaired.unlink(missing_ok=True)
            return result

    try:
        with doc:
            if doc.is_encrypted:
                if _authenticate(doc, pdf_cfg.candidate_passwords) is None:
                    result.encrypted = True
                    result.error = "encrypted / password protected"
                    return result

            result.page_count = doc.page_count
            pages: list[PageText] = []
            ocr_todo: list[int] = []
            garbled: set[int] = set()
            # Satu kali per dokumen: kolomnya sama di seluruh halaman.
            rencana = None if force_ocr else rencana_matriks(doc)
            if rencana is not None:
                result.matriks_kolom = rencana.judul
                log.info("%s: matriks tanggapan, kolom %s", path.name,
                         list(zip(rencana.judul, rencana.peran)))

            for i in range(doc.page_count):
                try:
                    raw = "" if force_ocr else page_text(doc[i], rencana)
                except Exception as exc:  # noqa: BLE001 - one bad page ≠ a bad doc
                    log.warning("%s: page %d text layer unreadable (%s); "
                               "falling back to OCR", path.name, i + 1, exc)
                    raw = ""
                text = reflow_paragraphs(clean_text(raw))
                page = PageText(number=i + 1, text=text, source="text-layer")
                # Halaman matriks yang hanya berisi sambungan kolom Penjelasan memang kosong setelah
                # kolomnya dibuang; itu bukan halaman pindaian. Meng-OCR-nya memasukkan kembali
                # semua kolom ke tengah pasal (UAT 2.5/2.7, #2039 hlm 6 & 16).
                berlapis_teks = rencana is not None and not force_ocr and \
                    len(doc[i].get_text().strip()) >= ocr_cfg.min_chars_per_page
                if force_ocr or (page.char_count < ocr_cfg.min_chars_per_page and not berlapis_teks):
                    ocr_todo.append(i)
                elif garbled_text_layer(raw):
                    garbled.add(i)
                    ocr_todo.append(i)
                pages.append(page)

            if ocr_todo and ocr_cfg.enabled:
                if not tesseract_available():
                    log.warning(
                        "%d page(s) in %s need OCR but Tesseract is unavailable",
                        len(ocr_todo), path.name,
                    )
                else:
                    # max_pages <= 0 = semua halaman dibaca (tanpa anggaran).
                    limit = ocr_cfg.max_pages if ocr_cfg.max_pages and ocr_cfg.max_pages > 0 else None
                    budget = ocr_todo if limit is None else ocr_todo[:limit]
                    if len(ocr_todo) > len(budget):
                        log.warning(
                            "%s: OCR budget %d pages, %d needed — truncating",
                            path.name, ocr_cfg.max_pages, len(ocr_todo),
                        )
                    # Render per jendela, bukan seluruh dokumen sekaligus: 345
                    # halaman pada 300 dpi sebagai PNG ±1 GB di memori, lebih
                    # dari RAM VPS. pymupdf tidak aman lintas utas, jadi render
                    # tetap di utas ini; hanya OCR (proses tesseract) yang paralel.
                    window = max(1, max_workers * 2)

                    def _ocr(item):
                        return ocr_pixmap_bytes(
                            item[1], ocr_cfg.languages,
                            preprocess=ocr_cfg.preprocess,
                            deskew=ocr_cfg.deskew,
                            adaptive_retry=ocr_cfg.adaptive_retry,
                        )

                    rendered, outputs = [], []
                    with ThreadPoolExecutor(max_workers=max_workers) as pool:
                        for start in range(0, len(budget), window):
                            chunk = [
                                (i, doc[i].get_pixmap(dpi=ocr_cfg.dpi).tobytes("png"))
                                for i in budget[start:start + window]
                            ]
                            outputs.extend(pool.map(_ocr, chunk))
                            rendered.extend((i, None) for i, _ in chunk)
                    for (i, _), out in zip(rendered, outputs):
                        text = reflow_paragraphs(clean_text(out["text"]))
                        # Keep whichever layer actually produced content; for a
                        # garbled layer, a confident OCR that is not much shorter.
                        better = len(text) > pages[i].char_count or (
                            i in garbled and out["confidence"] >= 60
                            and len(text) >= 0.5 * pages[i].char_count)
                        if better:
                            pages[i] = PageText(
                                number=i + 1, text=text, source="ocr",
                                ocr_confidence=out["confidence"],
                                rotation_applied=out["rotation_applied"],
                                preprocessed=out["preprocessed"],
                                ocr_attempts=out["attempts"],
                            )
                            result.ocr_pages += 1
    finally:
        if open_path != path:
            open_path.unlink(missing_ok=True)

    strip_repeated_lines(pages)
    result.pages = pages
    result.is_scanned = bool(
        result.page_count and result.ocr_pages / result.page_count > 0.5
    )
    result.duration_seconds = round(time.perf_counter() - started, 2)
    if result.char_count == 0 and not result.error:
        result.error = "no extractable text (empty or unreadable document)"
    return result


def extract_tables(path: Path, max_pages: int = 20) -> list[dict]:
    """Pull tabular data out with pdfplumber (attachment/lampiran tables)."""
    import pdfplumber

    tables: list[dict] = []
    try:
        with pdfplumber.open(path) as pdf:
            for pno, page in enumerate(pdf.pages[:max_pages], start=1):
                for tno, tbl in enumerate(page.extract_tables() or [], start=1):
                    rows = [
                        [(c or "").strip() for c in row]
                        for row in tbl if any(c for c in row)
                    ]
                    if len(rows) >= 2:
                        tables.append(
                            {"page": pno, "index": tno,
                             "rows": rows, "n_rows": len(rows),
                             "n_cols": max(len(r) for r in rows)}
                        )
    except Exception as exc:  # noqa: BLE001
        log.warning("table extraction failed for %s: %s", path.name, exc)
    return tables
