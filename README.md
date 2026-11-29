# EDLIZ Clinical Guide

A web application for health workers to **search**, **read** and **ask questions about** EDLIZ 2025 — the 9th Essential
Medicines List and Standard Treatment Guidelines for Zimbabwe (Ministry of Health and Child Care). AI answers are written
only from EDLIZ text and cite their pages. See [docs/SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) for the full design.

> **Permission.** EDLIZ may not be reproduced without written permission from MoHCC. Keep `PUBLIC_ACCESS=false`
> (sign-in required) and keep the GitHub repository **private** until permission has been obtained from MoHCC / NMTPAC
> (nmtpac2020@gmail.com).

## Features
- Full-text search across all chapters with highlighted snippets and printed page numbers
- Chapter browser and section reader (previous/next, larger text, print)
- Medicines A–Z: pages where each medicine is mentioned, and its Essential Medicines List / Specialist list entry as printed,
  with the level (C/B/A/S) and VEN codes explained
- **Ask AI**: grounded, cited answers (Google Gemini free tier by default, or Claude)
- Sign-in accounts, secure cookies, rate limits, strict browser security headers
- Works on phones, tablets and computers; dark mode

## Run it on this computer
```powershell
cd "C:\Users\GODFREY\Documents\New Project\edliz-guide"
.\.venv\Scripts\activate
pip install -r requirements-dev.txt          # first time only
copy .env.example .env                       # first time only, then edit .env (AI key)
python scripts\manage_users.py add yourname  # create your sign-in account
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000 and sign in. Run the tests with `pytest`.

## Get a free AI key (Gemini)
1. Go to https://aistudio.google.com/apikey and sign in with a Google account.
2. Create an API key and copy it.
3. Put it in `.env` as `GEMINI_API_KEY=...` (and later in Render, step 4 below).

To use Claude instead: create a key at https://platform.claude.com (paid per use), set `AI_PROVIDER=claude` and
`ANTHROPIC_API_KEY=...`.

## Put it online (Render, free)
1. **GitHub:** create a **private** repository (e.g. `edliz-guide`) and push this folder to it:
   ```powershell
   git remote add origin https://github.com/<your-account>/edliz-guide.git
   git push -u origin main
   ```
2. **Render:** sign up at https://render.com (free) with your GitHub account.
3. Click **New > Blueprint**, choose the `edliz-guide` repository. Render reads `render.yaml` and creates the service.
4. When asked for the secret values, paste:
   - `APP_USERS` — the line printed by `python scripts\manage_users.py add <name>`
   - `GEMINI_API_KEY` — your Gemini key (leave `ANTHROPIC_API_KEY` empty unless using Claude)
5. Click **Apply**. After the build (2–4 minutes) the site is live at `https://edliz-guide.onrender.com`
   (or the name Render shows).

Free plan note: the site sleeps after 15 minutes without visits; the first visit afterwards takes about a minute.

## Managing users
```powershell
python scripts\manage_users.py add  tmoyo      # asks for a password (10+ characters)
python scripts\manage_users.py remove tmoyo
python scripts\manage_users.py list
```
After a change, copy the printed `APP_USERS` line into Render (**Environment** tab) and save — Render restarts the app.

## Switching settings on Render (Environment tab)
| Setting | Meaning |
|---|---|
| `PUBLIC_ACCESS` | `false` = sign-in required (default). `true` = open to everyone (only with MoHCC permission) |
| `AI_PROVIDER` | `gemini` (free) or `claude` |
| `AI_HOURLY_LIMIT` | AI questions per user per hour (default 30) |
| `GEMINI_MODEL` / `CLAUDE_MODEL` | AI model names |

## Updating to a new EDLIZ edition
```powershell
python scripts\build_index.py "path\to\new EDLIZ.pdf"   # needs pdftotext (Poppler/Xpdf/MiKTeX)
pytest
git add data\edliz.db; git commit -m "Update EDLIZ index"; git push
```
If the new edition's chapters change, update the `TOC` list at the top of `scripts/build_index.py` first.

## Project layout
```
app/            FastAPI application (main.py), search, auth, AI providers, static front end
data/edliz.db   searchable EDLIZ index built from the PDF
scripts/        build_index.py (PDF -> index), manage_users.py (accounts)
tests/          end-to-end tests
docs/           SYSTEM_DESIGN.md
render.yaml     Render deployment blueprint
```
