"""Build the searchable EDLIZ database (data/edliz.db) from the EDLIZ 2025 PDF.

Usage:  python scripts/build_index.py "path/to/EDLIZ_2025.pdf"
Needs the `pdftotext` command (Poppler / Xpdf / MiKTeX). Run it once whenever a new EDLIZ edition is published.
"""
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "edliz.db"

# Table of contents of EDLIZ 2025 (printed page numbers). Front matter before page 13 is not indexed as guidance.
TOC = [
    (None, "Introduction: Foreword, Selection of Medicines and Highlights", 12),
    ("1", "Antimicrobial Treatment and Prophylaxis Guidelines", 26),
    ("2", "Basic Infection Prevention and Control Measures", 33),
    ("3", "Paediatric Conditions", 41),
    ("4", "Immunisation", 93),
    ("5", "Obstetric and Gynaecological Conditions", 100),
    ("6", "Sexually Transmitted Infections", 127),
    ("7", "Chronic Hepatitis B and C in the General Population", 144),
    ("8", "HIV Related Disease", 155),
    ("9", "Antiretroviral Therapy", 182),
    ("10", "Paediatric HIV Infection", 207),
    ("11", "Use of ARVs for Prevention of Mother-to-Child Transmission of HIV (PMTCT)", 216),
    ("12", "Tuberculosis", 219),
    ("13", "Tropical Diseases", 235),
    ("14", "Malaria", 254),
    ("15", "Respiratory Conditions", 272),
    ("16", "Cardiovascular Disease", 291),
    ("17", "Gastrointestinal Conditions", 314),
    ("18", "Renal Tract Conditions", 329),
    ("19", "Rheumatological and Joint Conditions", 345),
    ("20", "Diabetes, Endocrinology and Metabolism", 352),
    ("21", "Neurological Conditions", 372),
    ("22", "Mental Health", 400),
    ("23", "Common Eye Conditions", 433),
    ("24", "Common Oral Conditions", 448),
    ("25", "Ear, Nose and Throat Disorders", 454),
    ("26", "Skin Conditions", 466),
    ("27", "Burns", 478),
    ("28", "Pain Management and Care of the Terminally Ill", 490),
    ("29", "Medicines and the Elderly", 502),
    ("30", "Haematology and Blood Products", 520),
    ("31", "Intravenous Fluid Replacement", 537),
    ("32", "Anaphylaxis", 545),
    ("33", "Poisoning", 549),
    ("34", "Medicines Used in Anaesthesia", 568),
    ("35", "Surgical Conditions", 591),
    ("36", "Systemic Therapy for Cancer", 601),
    ("37", "Reporting Adverse Drug Reactions (ADRs)", 610),
    (None, "Annex", 616),
    (None, "Medicine Interactions and Incompatibilities", 619),
    (None, "Essential Medicines List of Zimbabwe (Categorisation of Medicines)", 624),
    (None, "Index by Medicine Name", 664),
]
FIRST_GUIDANCE_PAGE = 12

ACRONYMS = {"HIV", "AIDS", "TB", "ART", "ARV", "ARVS", "PMTCT", "IPC", "ANC", "RDT", "IPTP", "DOTS", "STI", "STIS", "ADR", "ADRS",
            "MDR", "XDR", "DR", "COPD", "ACS", "DKA", "HHS", "ITN", "ITNS", "IRS", "CNS", "ENT", "IV", "IM", "PO", "SC", "UTI",
            "UTIS", "PEP", "PREP", "NCD", "NCDS", "SAM", "MAM", "PPH", "PID", "OI", "OIS", "EML", "VEN", "NSAIDS", "NSAID",
            "ECG", "CT", "MRI", "DVT", "PE", "AKI", "CKD", "HBV", "HCV", "WHO", "MOHCC", "NMTPAC", "AMR", "TPT", "CPT",
            "LTBI", "IRIS", "CMV", "KS", "PCP", "MMR", "BCG", "OPV", "IPV", "HPV", "PCV", "DTP", "ORS", "CPR", "ICU", "COVID",
            "HRZE", "HRZ", "HR", "RHZE", "DRTB", "HMTCS", "HMTC", "EMTCT", "PMTCT", "NMTPAC", "TPT", "VEN", "ABCS",
            "II", "III", "IV", "VI", "A", "B", "C"}
SMALL = {"and", "or", "of", "in", "on", "the", "a", "an", "for", "to", "with", "at", "by", "from", "vs", "per"}

BULLETS = str.maketrans({"": "•", "": "◆", "": "•","": "▪", "": "➢", "": "✓", "": "❖", "": "■", "": "→",
                         "▪": "▪", "": "-", " ": " "})
HEADING = re.compile(r"^[A-Z0-9][A-Z0-9 ,&()/'’:;\-–.+%]*$")
MINI_TOC = re.compile(r"^\s*[A-Z][A-Z0-9 ,&()/'’:;\-–.]+?\s+\d{1,3}\s*$|^\s*[A-Z][A-Za-z0-9 ,&()/'’:;\-–.]+?\s{3,}\d{1,3}\s*$")
CHAPTER_LINE = re.compile(r"^\s*(\d{1,2})\.\s*[A-Z][A-Za-z ,&()/'’\-–]+$")


def title_case(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip().rstrip(":").strip())
    words = []
    for i, w in enumerate(s.split(" ")):
        core = re.sub(r"[^A-Za-z]", "", w).upper()
        if core in ACRONYMS and len(core) > 1 or any(ch.isdigit() for ch in w):
            words.append(w.upper() if core not in {"ARVS", "ADRS", "STIS", "ITNS", "OIS", "UTIS", "NCDS"} else w[:-1].upper() + "s")
        elif i > 0 and w.lower() in SMALL:
            words.append(w.lower())
        else:
            words.append(w[:1].upper() + w[1:].lower())
    return " ".join(words)


def extract_pages(pdf: Path) -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "edliz.txt"
        subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(pdf), str(out)], check=True)
        raw = out.read_text(encoding="utf-8", errors="replace")
    return raw.split("\f")


def clean_page(text: str) -> tuple[int | None, list[str]]:
    lines = [ln.translate(BULLETS).rstrip() for ln in text.splitlines()]
    printed = None
    # printed page number = last line that is only digits
    for idx in range(len(lines) - 1, -1, -1):
        s = lines[idx].strip()
        if not s:
            continue
        if s.isdigit() and len(s) <= 3:
            printed = int(s)
            lines.pop(idx)
        break
    out = [ln for ln in lines if ln.strip() != "EDLIZ 2025"]
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return printed, out


def is_heading(line: str) -> bool:
    s = line.strip()
    if len(s) < 4 or len(s) > 70 or "   " in s or s.startswith(("•", "▪", "-", "➢", "✓")):
        return False
    if len(s.split()) > 9 or re.search(r"\s\d{1,3}$", s) or re.match(r"^\d+\.\s", s) or s.endswith((".", ",", ";")):
        return False  # capitalised sentences, numbered steps and contents lines are not headings
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 4 or sum(c.isupper() for c in letters) / len(letters) < 0.9:
        return False
    return bool(HEADING.match(s)) and not s.replace(".", "").replace(" ", "").isdigit()


CONTINUES = SMALL | {"is", "be", "are", "should", "stating", "unable", "must", "will"}


def is_caps(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) >= 0.9 * len(letters)


def split_sections(lines: list[tuple[int, str]]) -> list[tuple[str, list]]:
    """Split a chapter's (page, line) list into sections at capitalised headings.

    Capitalised *sentences* (emphasised instructions that wrap over several lines) are kept as text: a line counts as a
    heading only if it looks like a title, does not end mid-sentence, and the line before it was not an unfinished
    capitalised sentence. If a 'heading' turns out to be the first line of such a sentence, it is put back into the text."""
    sections: list[tuple[str, list]] = []
    title, body = "Overview", []
    raw_heading = ""              # the original text of the heading just opened
    last = "text"                 # kind of the previous non-blank line: heading | caps | text
    last_line = ""
    for page, ln in lines:
        s = ln.strip()
        if not s:
            body.append((page, ln))
            continue
        ends_mid = s.split()[-1].lower() in CONTINUES
        continuation = last == "caps" or (last in {"heading", "caps"} and last_line.split()[-1].lower() in CONTINUES)
        has_text = any(t.strip() for _, t in body)
        if is_heading(s) and not ends_mid and not continuation:
            if has_text:
                sections.append((title, body))
                title, body = title_case(s), []
            elif title == "Overview" or last != "heading":
                title, body = title_case(s), []
            elif len(title) + len(s) <= 90:  # heading wrapped over two lines, or heading + sub-heading
                title = title + (" " if len(title) > 40 else " – ") + title_case(s)
            else:  # a list of capitalised lines (e.g. category names): keep as text
                body.append((page, ln))
                last, last_line = "text", s
                continue
            raw_heading, last = s, "heading"
        elif is_caps(s) and last == "heading" and not has_text:
            # the 'heading' above was really the start of a capitalised sentence: undo it
            body = [(page, raw_heading), (page, ln)]
            if sections:
                title, prev_body = sections.pop()
                body = prev_body + body
            else:
                title = "Overview"
            last = "caps"
        else:
            body.append((page, ln))
            last = "caps" if is_caps(s) and ends_mid else ("caps" if is_caps(s) and not is_heading(s) else "text")
        last_line = s
    if any(t.strip() for _, t in body):
        sections.append((title, body))
    return sections


def dedent(lines: list[str]) -> str:
    body = [ln for ln in lines]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    indents = [len(ln) - len(ln.lstrip()) for ln in body if ln.strip()]
    cut = min(indents) if indents else 0
    text = "\n".join(ln[cut:] if len(ln) >= cut else ln.strip() for ln in body)
    return re.sub(r"\n{3,}", "\n\n", text)


def chapter_for(page: int) -> int | None:
    found = None
    for i, (_, _, start) in enumerate(TOC):
        if page >= start:
            found = i
    return found if page >= FIRST_GUIDANCE_PAGE else None


def chunk_lines(lines: list[tuple[int, str]], size: int = 1400, overlap: int = 250):
    """Split (page, line) pairs into overlapping passages of about `size` characters, breaking at blank lines."""
    chunks, cur, cur_len = [], [], 0
    for item in lines:
        cur.append(item)
        cur_len += len(item[1]) + 1
        if cur_len >= size and not item[1].strip():
            chunks.append(cur)
            keep, k = [], 0
            for it in reversed(cur):
                keep.insert(0, it)
                k += len(it[1]) + 1
                if k >= overlap:
                    break
            cur, cur_len = keep, k
    if any(t.strip() for _, t in cur) and (not chunks or cur != chunks[-1][-len(cur):]):
        chunks.append(cur)
    return chunks


def parse_medicine_index(lines: list[str]) -> list[tuple[str, str]]:
    entries, name, pages = [], None, ""
    for raw in lines:
        s = raw.strip()
        if not s or re.fullmatch(r"[A-Z]", s) or s.upper().startswith("INDEX BY MEDICINE"):
            continue
        if "→" in s:
            if name:
                entries.append((name, pages))
            name, pages = [p.strip() for p in s.split("→", 1)]
        elif name and re.fullmatch(r"[\d,\s]+", s):
            pages += " " + s
    if name:
        entries.append((name, pages))
    cleaned = []
    for n, p in entries:
        nums = sorted({int(x) for x in re.findall(r"\d+", p)})
        cleaned.append((re.sub(r"\s+", " ", n), ", ".join(map(str, nums))))
    return cleaned


EML_CAT = re.compile(r"^\s*(\d{1,2})\.\s+([A-Z][^\d]+)$")                      # main list: "20. AntiTuberculosis Medicines"
SPEC_CAT = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2})?)\s+([A-Za-z].*)$")           # specialist list: "4.1   Antibacterial Medicines"
EML_SKIP = re.compile(r"^(medicine name|medicine\s{2,}|sage|form|use|level|strength|essential medicines list|categorisation|"
                      r"specialist essential|in zimbabwe)", re.I)
MAIN_LIST = ("Essential Medicines List", "Strength · Form · Level · VEN")
SPECIALIST_LIST = ("Specialist Essential Medicine List", "Form · Strength · Level · VEN")


def _align(header: str, row: str) -> tuple[str, str]:
    """Remove the indentation common to a header line and a row so they line up when shown in a fixed-width font."""
    cut = min(len(header) - len(header.lstrip()), len(row) - len(row.lstrip()))
    return header[cut:].rstrip(), row[cut:].rstrip()


def parse_eml(lines_with_pages: list[tuple[int, str]]) -> list[tuple]:
    """Rows of the medicine tables (main Essential Medicines List and the Specialist list, printed twice with different
    columns). Each row is kept exactly as printed, with the column-header line printed above it on the same table, so
    nothing is re-labelled: blank cells (e.g. no strength) cannot shift a value into the wrong column."""
    rows, category, current = [], None, MAIN_LIST
    header = "Medicine name                  Strength            Form       Level      VEN"
    for page, raw in lines_with_pages:
        s = raw.strip()
        if not s:
            continue
        if s.upper().startswith("SPECIALIST ESSENTIAL MEDICINE"):
            current, category = SPECIALIST_LIST, None
            continue
        if re.match(r"(?i)medicine(\s+name)?\s{2,}(strength|dosage)", s):
            header = raw  # the column headings of the table that follows
            continue
        if EML_SKIP.match(s):
            continue
        cols = [c.strip() for c in re.split(r"\s{2,}", s) if c.strip()]
        if current is MAIN_LIST:
            m = EML_CAT.match(s)
            if m and "  " not in s:
                category = title_case(m.group(2))
                continue
        else:
            m = SPEC_CAT.match(s)
            if m and not re.search(r"\b[SABC]\s+[VEN]$", s):
                category = title_case(re.sub(r"\s+", " ", m.group(2)))
                continue
        if category and len(cols) >= 2 and cols[0][:1].isalpha() and re.search(r"\b[VEN]\s*$", s):
            h, r = _align(header, raw)
            rows.append((current[0], category, cols[0], h, r, page))
    return rows


def build(pdf: Path) -> None:
    raw_pages = extract_pages(pdf)
    pages = []  # (printed, lines)
    last = 0
    for text in raw_pages:
        printed, lines = clean_page(text)
        if not lines:
            continue
        if printed is None:
            if not last:
                continue  # unnumbered cover pages
            printed = last + 1  # an unnumbered page inside the book
        last = printed
        pages.append((printed, lines))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    con = sqlite3.connect(OUT)
    con.executescript("""
        CREATE TABLE chapters (id INTEGER PRIMARY KEY, ord INTEGER, number TEXT, title TEXT, page_start INTEGER, page_end INTEGER);
        CREATE TABLE sections (id INTEGER PRIMARY KEY, chapter_id INTEGER, ord INTEGER, title TEXT, page_start INTEGER, page_end INTEGER, text TEXT);
        CREATE TABLE chunks (id INTEGER PRIMARY KEY, section_id INTEGER, chapter_id INTEGER, page_start INTEGER, page_end INTEGER, text TEXT);
        CREATE TABLE pages (page INTEGER PRIMARY KEY, chapter_id INTEGER, text TEXT);
        CREATE TABLE medicines (id INTEGER PRIMARY KEY, name TEXT, pages TEXT);
        CREATE TABLE eml (id INTEGER PRIMARY KEY, list TEXT, category TEXT, name TEXT, header TEXT, row TEXT, page INTEGER);
        CREATE INDEX idx_eml_name ON eml(name COLLATE NOCASE);
        CREATE VIRTUAL TABLE chunks_fts USING fts5(text, section_title, chapter_title, tokenize='porter unicode61 remove_diacritics 2');
        CREATE INDEX idx_sections_chapter ON sections(chapter_id, ord);
        CREATE INDEX idx_chunks_section ON chunks(section_id);
    """)

    # chapters
    last_page = pages[-1][0]
    for i, (num, title, start) in enumerate(TOC):
        end = (TOC[i + 1][2] - 1) if i + 1 < len(TOC) else last_page
        con.execute("INSERT INTO chapters (id, ord, number, title, page_start, page_end) VALUES (?,?,?,?,?,?)",
                    (i + 1, i, num, title, start, end))

    # pages
    for printed, lines in pages:
        ch = chapter_for(printed)
        con.execute("INSERT OR REPLACE INTO pages (page, chapter_id, text) VALUES (?,?,?)",
                    (printed, ch + 1 if ch is not None else None, dedent(lines)))

    # sections per chapter
    by_chapter: dict[int, list[tuple[int, str]]] = {}
    for printed, lines in pages:
        ch = chapter_for(printed)
        if ch is None:
            continue
        num, _, start = TOC[ch]
        end = TOC[ch + 1][2] if ch + 1 < len(TOC) else 9999
        for ln in lines:
            m = CHAPTER_LINE.match(ln)
            if m and m.group(1) == num:
                continue  # the chapter's own title line
            if MINI_TOC.match(ln) and start <= int(ln.split()[-1]) <= end:
                continue  # the chapter's mini contents list (heading ... page)
            by_chapter.setdefault(ch, []).append((printed, ln))

    section_id = chunk_id = 0
    index_lines, eml_lines = [], []
    for ch, lines in sorted(by_chapter.items()):
        title = TOC[ch][1]
        if title.startswith("Index by Medicine"):
            index_lines = [ln for _, ln in lines]
        if title.startswith("Essential Medicines List"):
            eml_lines = lines
        sections = split_sections(lines)

        # merge very short sections into the following one
        merged = []
        for t, body in sections:
            size = sum(len(x.strip()) for _, x in body)
            if merged and merged[-1][2] < 120:
                pt, pb, _ = merged.pop()
                merged.append((pt, pb + [(body[0][0], "")] + [(body[0][0], t.upper())] + body, size + 120))
            else:
                merged.append((t, body, size))

        for ordn, (t, body, _) in enumerate(merged):
            section_id += 1
            text = dedent([x for _, x in body])
            p0, p1 = body[0][0], body[-1][0]
            con.execute("INSERT INTO sections (id, chapter_id, ord, title, page_start, page_end, text) VALUES (?,?,?,?,?,?,?)",
                        (section_id, ch + 1, ordn, t, p0, p1, text))
            for piece in chunk_lines(body):
                chunk_id += 1
                ctext = dedent([x for _, x in piece])
                con.execute("INSERT INTO chunks (id, section_id, chapter_id, page_start, page_end, text) VALUES (?,?,?,?,?,?)",
                            (chunk_id, section_id, ch + 1, piece[0][0], piece[-1][0], ctext))
                con.execute("INSERT INTO chunks_fts (rowid, text, section_title, chapter_title) VALUES (?,?,?,?)",
                            (chunk_id, re.sub(r"\s+", " ", ctext), t, title))

    for name, pg in parse_medicine_index(index_lines):
        con.execute("INSERT INTO medicines (name, pages) VALUES (?,?)", (name, pg))
    for row in parse_eml(eml_lines):
        con.execute("INSERT INTO eml (list, category, name, header, row, page) VALUES (?,?,?,?,?,?)", row)

    con.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('optimize')")
    con.commit()
    stats = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("chapters", "sections", "chunks", "pages", "medicines", "eml")}
    con.execute("VACUUM")
    con.close()
    print("built", OUT, stats)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(Path(sys.argv[1]))
