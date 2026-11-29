# EDLIZ Clinical Guide — System Design

**Purpose.** Put EDLIZ 2025 (9th Essential Medicines List and Standard Treatment Guidelines for Zimbabwe, MoHCC) online so
that health workers can search it, read it by chapter, look up medicines, and ask clinical questions that an AI answers
**only from the EDLIZ text, with page references**.

**Status of access.** EDLIZ states that no part may be reproduced without written permission from the copyright holder
(Ministry of Health and Child Care). The system therefore runs **login-only** (`PUBLIC_ACCESS=false`) until permission to
publish is obtained from MoHCC / NMTPAC (nmtpac2020@gmail.com). Opening it to everyone is one setting.

---

## 1. Users and core use cases

| User | Needs | Feature |
|---|---|---|
| Nurse / clinical officer at a clinic (often on a phone) | Quick dose or regimen for a common condition | Search box, quick-topic chips, phone layout with bottom tabs |
| Doctor / pharmacist | Exact guideline wording, special groups, referral criteria | Section reader with page numbers, previous/next navigation |
| Pharmacist / stores | Is a medicine on the EML, at which level, how vital? | Medicines A–Z with the EML and Specialist-list rows as printed, plus level/VEN legend |
| Any health worker | A question in plain words ("first-line ART for adults?") | **Ask AI**: a cited summary drawn only from EDLIZ |
| Administrator | Control who can use it | Accounts created with a script; one setting to open it publicly later |

## 2. Architecture

```
 Browser (phone / tablet / PC)                    Render (free web service, Frankfurt)
 ┌──────────────────────────┐   HTTPS   ┌──────────────────────────────────────────────────────┐
 │ index.html / app.js       │ ────────▶ │ FastAPI app (uvicorn)                                 │
 │  Search · Ask AI ·        │ ◀──────── │  ├─ Auth: signed session cookie, scrypt passwords      │
 │  Chapters · Medicines     │   JSON    │  ├─ Search API ──▶ SQLite FTS5 index (data/edliz.db)   │
 └──────────────────────────┘            │  │                 sections · passages · pages ·      │
                                          │  │                 medicine index · EML rows          │
                                          │  └─ Ask API: retrieve top passages ─▶ AI provider      │
                                          └───────────────────────────────┬──────────────────────┘
                                                                          │ HTTPS (server-side key)
                                                     ┌────────────────────┴───────────────────┐
                                                     │ Google Gemini (free tier, default)       │
                                                     │ or Claude (Anthropic), one setting       │
                                                     └──────────────────────────────────────────┘
 Offline, once per edition:  EDLIZ PDF ──pdftotext──▶ scripts/build_index.py ──▶ data/edliz.db (committed)
```

**Why this shape**
- **One small service, no database server.** The guideline is read-only, so a single SQLite file (about 6 MB) with full-text
  search ships with the code. It fits Render's free plan (no paid disk or database) and starts in seconds.
- **No front-end framework or CDN.** Plain HTML/CSS/JS served by the app: fast on slow mobile networks, works behind
  strict Content-Security-Policy, nothing external to break.
- **AI is optional at runtime.** Search, reading and medicines work with no AI key and no cost. If the AI is down or the
  free quota is used up, the user still gets the matching EDLIZ sections.

## 3. Data pipeline (`scripts/build_index.py`)

1. `pdftotext -layout` extracts the 673-page PDF page by page, keeping table alignment (dosing tables, EML).
2. Each page's **printed page number** is read from its footer, so every reference in the app matches the printed book.
3. Pages are assigned to the 37 chapters (plus introduction, annex, interactions, EML and index) using the official
   table of contents.
4. Chapters are split into **sections** at capitalised headings. Capitalised *sentences* (emphasised instructions that
   wrap over lines) are kept as text, and chapter mini-contents lists are removed.
5. Sections are cut into overlapping **passages** (~1,400 characters) for retrieval, each tagged with chapter, section and
   page range, and indexed with SQLite FTS5 (Porter stemming, BM25 ranking; section titles weighted ×4).
6. The **index by medicine name** (225 entries) and both **medicine tables** (Essential Medicines List and the Specialist
   list, 760 rows) are parsed. Table rows are stored **exactly as printed with their column headers**, because blank
   cells would otherwise shift values into the wrong column.

Result: 42 chapters, ~320 sections, ~850 passages, 666 pages. Rebuild whenever a new EDLIZ edition is issued.

## 4. Search

- Query words are normalised, stop-words removed, and matched with prefix search (`amox` finds amoxicillin).
- All words must match first; if nothing is found, the search falls back to *any* word and says it is showing partial
  matches. Results are grouped by section with highlighted snippets and page numbers.

## 5. Ask AI — grounded answers (retrieval-augmented generation)

```
question ─▶ FTS5 retrieval (8 best passages, all-words first, then any-word)
         ─▶ prompt = fixed system rules + numbered extracts [S1]..[S8] with chapter/section/pages + question
         ─▶ AI provider ─▶ answer with [S#] citations ─▶ UI turns [S#] into links to the cited sections
```

**Clinical safety rules (system prompt)**
- Answer **only** from the supplied EDLIZ extracts; no outside clinical facts, medicines or doses.
- Cite every clinical statement `[S#]`; copy doses, routes, durations, age/weight bands and level codes exactly.
- Never calculate a patient-specific dose; show the EDLIZ rule and tell the prescriber to calculate and check.
- If the extracts do not cover the question, say so and point to the likely chapter — never guess.
- Decline non-clinical questions; never ask for patient identifiers.
- The interface always shows the source list, a "check against the guideline" note, and the site footer disclaimer.

**Providers** (`AI_PROVIDER`)
| Setting | Service | Cost | Notes |
|---|---|---|---|
| `gemini` (default) | Google Gemini, model `gemini-flash-latest` | Free within daily limits | Free-tier prompts may be used by Google to improve products — users are told not to enter patient identifiers. |
| `claude` | Anthropic Claude, model `claude-opus-5-5` (`CLAUDE_MODEL`) | Paid per question | Not used for training. Server-side refusal fallback enabled; system prompt cached. |

Temperature is low (Gemini 0.1) and answers are concise. A per-user hourly limit (`AI_HOURLY_LIMIT`, default 30) protects
the free quota or budget.

## 6. Security and privacy

| Area | Control |
|---|---|
| Access | Login required (unless `PUBLIC_ACCESS=true`); accounts created offline with `scripts/manage_users.py` |
| Passwords | scrypt (salted) hashes only; plain passwords never stored or logged |
| Sessions | Signed cookie (`SECRET_KEY` generated by Render), HttpOnly, SameSite=Lax, Secure on HTTPS, 12-hour expiry |
| Brute force | 10 sign-in attempts per IP per 15 minutes |
| Browser | Content-Security-Policy `default-src 'self'`, no inline scripts, X-Frame-Options DENY, nosniff, no-store on API |
| Output safety | All guideline text and AI output is HTML-escaped before display; only `<mark>` from search is allowed back |
| Secrets | API keys only in Render environment variables; `.env` and `users.local.json` are git-ignored |
| Patient data | No patient records are stored. Questions are **not logged** — only user, length, timing and provider |
| Copyright | Unofficial edition, attributed to MoHCC/NMTPAC; login-only until written permission; repository must be private |

## 7. User experience

- **Responsive:** sidebar navigation on desktop, bottom tab bar on phones, large touch targets (≥ 44 px), safe-area aware.
- **Accessible:** semantic HTML, skip link, labelled controls, visible focus, live regions for loading/errors, respects
  reduced-motion; dark mode follows the device.
- **Fast paths:** quick-topic chips, example AI questions, "Ask the AI this question" from search results, "Ask AI about
  this section" from the reader, larger-text toggle for reading on the ward, print-friendly reader.

## 8. Deployment and operations (free)

- **Render free web service** from a **private** GitHub repository, defined in `render.yaml` (build, start, health check,
  environment). Each push to `main` redeploys automatically.
- Free plan behaviour: the service **sleeps after 15 minutes without visits**; the first visit afterwards takes about a
  minute. Upgrading to Render's paid Starter plan removes this without code changes.
- **Logs:** Render dashboard (sign-ins, AI usage metadata, errors). **Health check:** `/healthz`.
- **Updating content:** run `build_index.py` on the new PDF, run the tests, commit `data/edliz.db`, push.

## 9. Testing

`pytest` runs end-to-end tests with a fake AI provider: login required and wrong passwords rejected, search finds the
right chapter and pages, sections and medicines load, the AI receives numbered EDLIZ extracts, the hourly limit applies,
and security headers are present.

## 10. Roadmap (when needed)

1. Obtain MoHCC/NMTPAC written permission → set `PUBLIC_ACCESS=true`.
2. Offline use on phones (installable web app caching the index) for clinics with poor connectivity.
3. Semantic (embedding) search alongside keyword search to catch synonyms ("fits" → convulsions).
4. Answer feedback ("helpful / wrong") stored in a small database, reviewed by a clinical lead.
5. Shona and Ndebele interface text.
