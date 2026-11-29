"""EDLIZ Clinical Guide - web application (FastAPI)."""
import logging
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from . import ai
from .auth import RateLimiter, verify_password
from .config import settings
from .search import Index

log = logging.getLogger("edliz")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

STATIC = Path(__file__).resolve().parent / "static"
index = Index(settings.db_path)
login_limiter = RateLimiter(limit=10, window_seconds=15 * 60)
ask_limiter = RateLimiter(limit=settings.ai_hourly_limit, window_seconds=60 * 60)

app = FastAPI(title=settings.app_name, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="edliz_session",
    max_age=12 * 60 * 60,
    same_site="lax",
    https_only=settings.secure_cookies,
)
app.mount("/static", StaticFiles(directory=STATIC), name="static")

if settings.secret_key == "dev-only-change-me":
    log.warning("SECRET_KEY is not set - using a development key. Set SECRET_KEY in production.")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ---------------- authentication ----------------
def current_user(request: Request) -> str | None:
    if settings.public_access:
        return request.session.get("user") or "guest"
    return request.session.get("user")


def require_user(request: Request) -> str:
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in.")
    return user


@app.get("/login")
def login_page(request: Request):
    if current_user(request):
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC / "login.html")


@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)):
    client_ip = request.client.host if request.client else "unknown"
    if not login_limiter.allow(client_ip):
        return RedirectResponse("/login?error=locked", status_code=303)
    username = username.strip().lower()
    stored = settings.users.get(username)
    if not stored or not verify_password(password, stored):
        log.info("login failed user=%s ip=%s", username[:40], client_ip)
        return RedirectResponse("/login?error=invalid", status_code=303)
    request.session.clear()
    request.session["user"] = username
    log.info("login ok user=%s", username)
    return RedirectResponse("/", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ---------------- pages ----------------
@app.get("/")
def home(request: Request):
    if not current_user(request):
        return RedirectResponse("/login", status_code=303)
    return FileResponse(STATIC / "index.html")


@app.get("/healthz")
def health():
    return {"status": "ok"}


# ---------------- API ----------------
@app.get("/api/me")
def me(user: str = Depends(require_user)):
    return {"user": user, "public": settings.public_access, "ai_provider": settings.ai_provider,
            "ai_remaining": ask_limiter.remaining(user), "app_name": settings.app_name, **index.stats()}


@app.get("/api/chapters")
def chapters(user: str = Depends(require_user)):
    return index.chapters()


@app.get("/api/chapters/{chapter_id}")
def chapter(chapter_id: int, user: str = Depends(require_user)):
    data = index.chapter(chapter_id)
    if not data:
        raise HTTPException(404, "Chapter not found.")
    return data


@app.get("/api/sections/{section_id}")
def section(section_id: int, user: str = Depends(require_user)):
    data = index.section(section_id)
    if not data:
        raise HTTPException(404, "Section not found.")
    return data


@app.get("/api/pages/{page}")
def page(page: int, user: str = Depends(require_user)):
    data = index.page(page)
    if not data:
        raise HTTPException(404, "Page not found.")
    return data


@app.get("/api/search")
def search(q: str = "", chapter: int | None = None, user: str = Depends(require_user)):
    q = q.strip()[:200]
    if not q:
        return {"query": "", "results": []}
    return index.search(q, limit=25, chapter_id=chapter)


@app.get("/api/medicines")
def medicines(letter: str | None = None, q: str | None = None, user: str = Depends(require_user)):
    return index.medicines(letter=letter, q=(q or "")[:60] or None)


class AskBody(BaseModel):
    question: str = Field(min_length=3, max_length=600)


@app.post("/api/ask")
def ask(body: AskBody, user: str = Depends(require_user)):
    if not ask_limiter.allow(user):
        return JSONResponse(status_code=429, content={
            "detail": f"You have reached the limit of {settings.ai_hourly_limit} AI questions an hour. Search still works."})
    started = time.monotonic()
    passages = index.retrieve(body.question, k=8)
    sources = [{"n": i, "section_id": p["section_id"], "chapter": p["chapter"], "chapter_number": p["chapter_number"],
                "section": p["section"], "page_start": p["page_start"], "page_end": p["page_end"]}
               for i, p in enumerate(passages, 1)]
    if not passages:
        return {"answer": "No EDLIZ passages matched this question. Try different words (for example the condition "
                          "or medicine name), or browse the chapters.", "sources": [], "provider": None}
    try:
        result = ai.answer(body.question, passages)
    except ai.AIUnavailable as e:
        log.warning("ai unavailable user=%s reason=%s", user, e)
        return JSONResponse(status_code=503, content={"detail": str(e), "sources": sources})
    # Only metadata is logged - never the question text, which could contain patient details.
    log.info("ask user=%s provider=%s chars=%d passages=%d secs=%.1f refused=%s", user, result.provider,
             len(body.question), len(passages), time.monotonic() - started, result.refused)
    return {"answer": result.text, "sources": sources, "provider": result.provider, "model": result.model,
            "refused": result.refused}
