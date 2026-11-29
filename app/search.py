"""Full-text search over the EDLIZ index (SQLite FTS5, BM25 ranking)."""
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "give", "how", "i", "in",
    "is", "it", "of", "on", "or", "should", "that", "the", "this", "to", "was", "what", "when", "which", "who",
    "why", "with", "you", "we", "patient", "patients", "treat", "treatment", "manage", "management", "edliz",
    "please", "tell", "me", "about", "my", "there", "if", "has", "have", "doses", "dose",
}
# 'treatment', 'dose' are kept out of AND queries only; see _terms(keep_clinical=True)
CLINICAL = {"treatment", "treat", "management", "manage", "dose", "doses"}
TOKEN = re.compile(r"[A-Za-z0-9]+")


class Index:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"EDLIZ index not found at {self.db_path}. Run scripts/build_index.py first.")

    @contextmanager
    def _db(self):
        con = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        try:
            yield con
        finally:
            con.close()

    # ---------- query building ----------
    @staticmethod
    def _terms(q: str, keep_clinical: bool = False) -> list[str]:
        words = [w.lower() for w in TOKEN.findall(q)]
        out = []
        for w in words:
            if w in STOPWORDS and not (keep_clinical and w in CLINICAL):
                continue
            if len(w) == 1 and not w.isdigit():
                continue
            out.append(w)
        return out[:12]

    @staticmethod
    def _fts(terms: list[str], op: str) -> str:
        parts = []
        for t in terms:
            parts.append(f'"{t}"*' if len(t) >= 3 and not t.isdigit() else f'"{t}"')
        return f" {op} ".join(parts)

    # ---------- search ----------
    def search(self, q: str, limit: int = 20, chapter_id: int | None = None) -> dict:
        terms = self._terms(q)
        if not terms:
            return {"query": q, "results": [], "mode": "none"}
        with self._db() as con:
            for mode in ("AND", "OR"):
                rows = self._run(con, self._fts(terms, mode), limit * 4, chapter_id)
                if rows:
                    break
            seen, results = set(), []
            for r in rows:
                if r["section_id"] in seen:
                    continue
                seen.add(r["section_id"])
                results.append({
                    "section_id": r["section_id"],
                    "chunk_id": r["chunk_id"],
                    "chapter": r["chapter_title"],
                    "chapter_number": r["chapter_number"],
                    "section": r["section_title"],
                    "page_start": r["page_start"],
                    "page_end": r["page_end"],
                    "snippet": r["snip"],
                })
                if len(results) >= limit:
                    break
        return {"query": q, "results": results, "mode": mode if rows else "none", "terms": terms}

    def _run(self, con, match: str, limit: int, chapter_id: int | None):
        sql = """
            SELECT c.id AS chunk_id, c.section_id, c.page_start, c.page_end,
                   s.title AS section_title, ch.title AS chapter_title, ch.number AS chapter_number,
                   snippet(chunks_fts, 0, '<mark>', '</mark>', ' … ', 28) AS snip,
                   bm25(chunks_fts, 1.0, 4.0, 2.0) AS score
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN sections s ON s.id = c.section_id
            JOIN chapters ch ON ch.id = c.chapter_id
            WHERE chunks_fts MATCH ?
        """
        args: list = [match]
        if chapter_id:
            sql += " AND c.chapter_id = ?"
            args.append(chapter_id)
        sql += " ORDER BY score LIMIT ?"
        args.append(limit)
        try:
            return con.execute(sql, args).fetchall()
        except sqlite3.OperationalError:
            return []

    def retrieve(self, q: str, k: int = 8) -> list[dict]:
        """Best passages for the AI: ranked chunks with full text and their location."""
        terms = self._terms(q) or self._terms(q, keep_clinical=True)
        if not terms:
            return []
        sql = """
            SELECT c.id, c.text, c.page_start, c.page_end, s.title AS section_title,
                   ch.title AS chapter_title, ch.number AS chapter_number, c.section_id,
                   bm25(chunks_fts, 1.0, 4.0, 2.0) AS score
            FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN sections s ON s.id = c.section_id JOIN chapters ch ON ch.id = c.chapter_id
            WHERE chunks_fts MATCH ? ORDER BY score LIMIT ?
        """
        rows: list = []
        with self._db() as con:
            # passages containing every term first, then passages containing any term
            for mode in ("AND", "OR"):
                if len(rows) >= k:
                    break
                try:
                    found = con.execute(sql, [self._fts(terms, mode), k]).fetchall()
                except sqlite3.OperationalError:
                    found = []
                ids = {r["id"] for r in rows}
                rows += [r for r in found if r["id"] not in ids]
        return [
            {
                "chunk_id": r["id"], "section_id": r["section_id"], "text": r["text"],
                "chapter": r["chapter_title"], "chapter_number": r["chapter_number"],
                "section": r["section_title"], "page_start": r["page_start"], "page_end": r["page_end"],
            }
            for r in rows[:k]
        ]

    # ---------- browsing ----------
    def chapters(self) -> list[dict]:
        with self._db() as con:
            rows = con.execute(
                """SELECT ch.id, ch.number, ch.title, ch.page_start, ch.page_end,
                          (SELECT COUNT(*) FROM sections s WHERE s.chapter_id = ch.id) AS sections
                   FROM chapters ch ORDER BY ch.ord"""
            ).fetchall()
        return [dict(r) for r in rows]

    def chapter(self, chapter_id: int) -> dict | None:
        with self._db() as con:
            ch = con.execute("SELECT id, number, title, page_start, page_end FROM chapters WHERE id = ?", [chapter_id]).fetchone()
            if not ch:
                return None
            secs = con.execute(
                "SELECT id, title, page_start, page_end FROM sections WHERE chapter_id = ? ORDER BY ord", [chapter_id]
            ).fetchall()
        return {**dict(ch), "sections": [dict(s) for s in secs]}

    def section(self, section_id: int) -> dict | None:
        with self._db() as con:
            s = con.execute(
                """SELECT s.id, s.title, s.text, s.page_start, s.page_end, s.chapter_id,
                          ch.title AS chapter, ch.number AS chapter_number
                   FROM sections s JOIN chapters ch ON ch.id = s.chapter_id WHERE s.id = ?""",
                [section_id],
            ).fetchone()
            if not s:
                return None
            nav = con.execute(
                """SELECT (SELECT id FROM sections WHERE chapter_id = ? AND ord < (SELECT ord FROM sections WHERE id = ?)
                           ORDER BY ord DESC LIMIT 1) AS prev,
                          (SELECT id FROM sections WHERE chapter_id = ? AND ord > (SELECT ord FROM sections WHERE id = ?)
                           ORDER BY ord ASC LIMIT 1) AS next""",
                [s["chapter_id"], section_id, s["chapter_id"], section_id],
            ).fetchone()
        return {**dict(s), "prev": nav["prev"], "next": nav["next"]}

    def page(self, page: int) -> dict | None:
        with self._db() as con:
            r = con.execute(
                "SELECT p.page, p.text, p.chapter_id, ch.title AS chapter FROM pages p "
                "LEFT JOIN chapters ch ON ch.id = p.chapter_id WHERE p.page = ?",
                [page],
            ).fetchone()
        return dict(r) if r else None

    def medicines(self, letter: str | None = None, q: str | None = None) -> list[dict]:
        """Medicines from the EDLIZ index (pages where each is mentioned) merged with their rows in the
        Essential Medicines List and the Specialist list, shown as printed."""
        if q:
            where, arg = "name LIKE ?", f"%{q.strip()}%"
        else:
            where, arg = "upper(substr(name, 1, 1)) = ?", (letter or "A").upper()[:1]
        with self._db() as con:
            index_rows = con.execute(f"SELECT name, pages FROM medicines WHERE {where}", [arg]).fetchall()
            eml_rows = con.execute(
                f"SELECT list, category, name, header, row, page FROM eml WHERE {where} ORDER BY page, id", [arg]
            ).fetchall()
        merged: dict[str, dict] = {}
        for r in index_rows:
            merged.setdefault(r["name"].lower(), {"name": r["name"], "pages": r["pages"], "eml": []})
        for r in eml_rows:
            item = merged.setdefault(r["name"].lower(), {"name": r["name"], "pages": "", "eml": []})
            item["eml"].append({k: r[k] for k in ("list", "category", "header", "row", "page")})
        return sorted(merged.values(), key=lambda m: m["name"].lower())[:400]

    def stats(self) -> dict:
        with self._db() as con:
            return {
                "chapters": con.execute("SELECT COUNT(*) FROM chapters").fetchone()[0],
                "sections": con.execute("SELECT COUNT(*) FROM sections").fetchone()[0],
                "pages": con.execute("SELECT COUNT(*) FROM pages").fetchone()[0],
                "medicines": con.execute("SELECT COUNT(*) FROM medicines").fetchone()[0],
                "eml_rows": con.execute("SELECT COUNT(*) FROM eml").fetchone()[0],
            }
