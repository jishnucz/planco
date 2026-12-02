"""HTTP API for PlanCo."""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import logging
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import mimetypes
import re

LOGIN_TRIES, LOGIN_WINDOW_S = 5, 15 * 60  # wrong passwords allowed per account in the window
LOGIN_IP_TRIES = 30  # wrong passwords allowed per connection in the window: one password tried on many accounts
MAX_REQUEST_BYTES = 72 * 1024 * 1024  # the largest real request: 5 site photos of 10 MB, as base64


class _BodyCap:
    """Stop reading a request once it passes MAX_REQUEST_BYTES. Render's proxy forwards uploads without Content-Length,
    so the size is counted as the bytes arrive."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        seen = 0

        async def counted():
            nonlocal seen
            msg = await receive()
            seen += len(msg.get("body", b""))
            if seen > MAX_REQUEST_BYTES:
                raise HTTPException(413, "This upload is too large.")  # FastAPI passes HTTPException from body reading through
            return msg
        await self.app(scope, counted, send)


def _forget_quiet(store: dict[str, list[float]], window: float, now: float) -> None:
    """Drop keys with no recent times, so a flood of made-up emails cannot fill the server's memory."""
    if len(store) > 20_000:
        for k in [k for k, v in store.items() if not v or now - v[-1] >= window]:
            del store[k]
mimetypes.add_type("font/woff2", ".woff2")  # the interface fonts in frontend/public/fonts (Windows may not know the type)
mimetypes.add_type("application/manifest+json", ".webmanifest")  # "Add to home screen" on phones
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy import String, cast, delete, func, select

from app import config
from app.ai.assistant import run_assistant
from app.ai.llm import using as ai_using
from app.ai.providers import get_provider
from app import userkeys
from app.auth import hash_password, new_token, token_digest, verify_password
from app.demo import demo_model
from app.designs import design as gallery_design, gallery, warm_up as warm_gallery
from app.export.dxf_export import ExportUnavailable, dwg_available, export_dwg, export_dxf, verify_dxf
from app.export.package import build_package, submission_route
from app.export.pdf_export import export_pdf
from app.ai.render import image_available
from app.ai.vision import DrawingReading, VisionUnavailable, apply_reading, read_drawing, review_reading, vision_available
from app.cad_import import MAX_BYTES as MAX_IMPORT_BYTES, ImportErrorUser, edit_copy, inspect_dxf, underlay_geometry
from app.compare import compare_models
from app.concept import build_prompt
from app.geometry.derive import derive_model, strip_private
from app.quantities import compute_quantities, quantities_csv
from app.geometry.generator import generate_with_fallback
from app.geometry.operations import Operation, apply_operations
from app.geometry.services import place_services
from app.geometry.suggest import suggestions, terrace_access, ventilation_table
from app.geometry.survey import SurveyError, polygon_from_measurements, quadrilateral_from_measurements, rectangle_check
from app.geometry.units import parse_length
from app.geometry.validate import validate_model
from app.model.schema import SCHEMA_VERSION, BuildingModel, ImportedReference, Point, ReviewItem
from app.review import build_checklist
from app.rules.completeness import check_completeness
from app.jurisdictions import drawing_title, get_pack, list_packs, local_bodies
from app.rules.engine import evaluate_rules, load_ruleset
from app.storage.db import Artifact, AuditLog, ChatMessage, Database, Feedback, PasswordReset, PlanComment, Project, Revision, SiteIssue, StoredFileMissing, Token, User, Version

log = logging.getLogger("kbp")
OPS = TypeAdapter(list[Operation])
DEMO_EMAIL = "demo@example.com"  # a test-only account (KBP_SEED_DEMO=1 for the browser tests); the product has no demo login


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="", max_length=200)


class NewProject(BaseModel):
    name: str = Field(default="Untitled project", max_length=300)
    design: Optional[str] = Field(default=None, max_length=60)  # start from a gallery design
    jurisdiction: str = Field(default="IN-KL", max_length=20)
    demo: bool = False
    model: Optional[BuildingModel] = None


class SaveModel(BaseModel):
    model: BuildingModel
    base_revision: int
    action: str = Field(default="model.update", max_length=60)


class OpsBody(BaseModel):
    ops: list[dict]
    base_revision: int
    strict: bool = False
    source: str = Field(default="editor", max_length=20)


class GenerateBody(BaseModel):
    count: int = Field(default=3, ge=1, le=5)
    seed: int = 1
    model: Optional[BuildingModel] = None  # unsaved inputs to generate from


class AssistantBody(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class VersionBody(BaseModel):
    label: str = Field(default="", max_length=300)
    kind: Literal["manual", "approved"] = "manual"  # approved: the drawing to build from


class RoomsFromRefBody(BaseModel):
    base_revision: int
    apply: bool = False  # False: preview only


class ServicesBody(BaseModel):
    kinds: list[str] = Field(default_factory=list, max_length=4)
    base_revision: int


class AISettingsBody(BaseModel):
    provider: str = Field(pattern="^(gemini|groq|nvidia|huggingface|anthropic|openai_compatible)$")
    api_key: str = Field(default="", max_length=400)  # empty removes the key
    base_url: str = Field(default="", max_length=300)
    model: str = Field(default="", max_length=120)
    fallback: Optional[bool] = None  # True: when the main service is busy, try the other services with a saved key


AI_KEY_VARS = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY", "nvidia": "NVIDIA_API_KEY", "huggingface": "HF_TOKEN", "anthropic": "ANTHROPIC_API_KEY",
               "openai_compatible": "KBP_LLM_API_KEY"}


def _write_env(updates: dict[str, Optional[str]]) -> None:
    """Set (or remove, when None) KEY=value lines in backend/.env and in this process."""
    import os
    path = config.BASE_DIR / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], set()
    for ln in lines:
        key = ln.split("=", 1)[0].strip().lstrip("#").strip() if "=" in ln else None
        if key in updates and not ln.lstrip().startswith("#"):
            done.add(key)
            if updates[key] is not None:
                out.append(f"{key}={updates[key]}")
            continue
        out.append(ln)
    out += [f"{k}={v}" for k, v in updates.items() if k not in done and v is not None]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    for k, v in updates.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


class ProfileBody(BaseModel):
    name: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=40)
    role: str = Field(default="owner", pattern="^(owner|contractor|engineer|licensee|draftsman|other)$")
    licence_no: str = Field(default="", max_length=80)  # engineer / building licensee registration number
    office_address: str = Field(default="", max_length=500)
    company: str = Field(default="", max_length=200)


class CommentBody(BaseModel):
    name: str = Field("", max_length=80)
    text: str = Field(min_length=1, max_length=1000)


class ForgotBody(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class ResetBody(BaseModel):
    token: str = Field(min_length=20, max_length=100)
    password: str = Field(min_length=8, max_length=200)


class ContactBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=200)
    message: str = Field(min_length=1, max_length=2000)
    website: str = Field(default="", max_length=200)  # hidden on the form: people leave it empty, spam robots fill it


class FeedbackBody(BaseModel):
    text: str = Field(min_length=3, max_length=2000)
    page: str = Field(default="", max_length=100)


class AIKeyBody(BaseModel):
    provider: str = Field(max_length=20)
    api_key: str = Field(min_length=10, max_length=300)


class DeleteAccountBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class PasswordBody(BaseModel):
    current: str = Field(min_length=1, max_length=200)
    new: str = Field(min_length=8, max_length=200)


class AiPictureBody(BaseModel):
    image_base64: str = Field(max_length=12_000_000)
    style: str = Field(default="day", pattern="^(day|evening|monsoon)$")


class ExportBody(BaseModel):
    kind: str = Field(pattern="^(dxf|dwg|pdf|csv|package|ifc|estimate|svg|forms|predcr)$")
    paper: str = Field(default="A3", pattern="^A[1-4]$")
    units: Optional[str] = Field(default=None, pattern="^(m|mm)$")  # CAD drawing units; default from the jurisdiction pack
    cad_version: str = Field(default="R2000", pattern="^R(2000|2004|2007|2010|2013|2018)$")  # R2000 opens in AutoCAD 2000 and later
    completion: bool = False  # the drawings titled as the completion plan (K-SMART completion step)


class ReviewBody(BaseModel):
    item_id: str = Field(max_length=40)
    status: str = Field(pattern="^(open|resolved|not_applicable)$")
    note: str = Field(default="", max_length=2000)
    base_revision: int


class PolygonSurveyBody(BaseModel):
    sides: list[float] = Field(min_length=3, max_length=10)
    diagonals: list[float] = Field(default_factory=list, max_length=7)
    inward: list[int] = Field(default_factory=list, max_length=8)
    checks: dict[str, float] = Field(default_factory=dict)


class RectangleCheckBody(BaseModel):
    width: float = Field(gt=0)
    length: float = Field(gt=0)
    diagonal: float = Field(gt=0)


class SurveyBody(BaseModel):
    ab: float = Field(gt=0)
    bc: float = Field(gt=0)
    cd: float = Field(gt=0)
    da: float = Field(gt=0)
    ac: float = Field(gt=0)
    bd: Optional[float] = Field(default=None, gt=0)


class ConceptBody(BaseModel):
    style: str = Field(default="modern_kerala", max_length=40)
    materials: str = Field(default="", max_length=300)
    view: str = Field(default="exterior", pattern="^(exterior|interior)$")


class ImportBody(BaseModel):
    filename: str = Field(max_length=255)
    content_base64: str
    units_to_mm: Optional[float] = Field(default=None, gt=0)


class RefEditBody(BaseModel):
    edits: list[dict] = Field(min_length=1, max_length=50)


class RefUpdateBody(BaseModel):
    base_revision: int
    visible: Optional[bool] = None
    offset: Optional[Point] = None
    remove: bool = False


class ReadDrawingBody(BaseModel):
    filename: str = Field(max_length=255)
    content_base64: str


class IssueBody(BaseModel):
    title: str = Field(max_length=300)
    location: str = Field(default="", max_length=200)
    details: str = Field(default="", max_length=4000)
    assigned_to: str = Field(default="", max_length=200)
    photos: list[dict] = Field(default_factory=list)  # [{"filename", "content_base64"}]


class IssueUpdateBody(BaseModel):
    status: Optional[str] = None
    note: Optional[str] = Field(default=None, max_length=500)
    title: Optional[str] = Field(default=None, max_length=300)
    location: Optional[str] = Field(default=None, max_length=200)
    details: Optional[str] = Field(default=None, max_length=4000)
    assigned_to: Optional[str] = Field(default=None, max_length=200)
    add_photos: list[dict] = Field(default_factory=list)


class ApplyReadingBody(BaseModel):
    reading: DrawingReading
    build_rooms: bool = False
    base_revision: int
    place_openings: bool = True  # doors and windows are not read from drawings: the user chooses whether the app places them
    source_id: Optional[str] = None  # the stored upload this reading came from


class HistoryBody(BaseModel):
    base_revision: int


class DuplicateBody(BaseModel):
    name: str = Field(min_length=1, max_length=300)


class ParseBody(BaseModel):
    text: str = Field(max_length=50)
    units: str = "m"



# the app's own files only; inline style attributes (React), pictures made in the browser (data:, blob:), the Google map frame,
# and uploaded PDF drawings shown in an <object>
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
       "connect-src 'self' data: blob:; worker-src 'self' blob:; object-src 'self' blob:; "
       "frame-src https://maps.google.com https://www.google.com; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def _ip(request: Request) -> str:
    """The visitor's address, for the sign-up, comment and reset limits. Not the start of X-Forwarded-For: a visitor can
    write anything there. Cloudflare (in front of Render, and the showroom's tunnel) sets CF-Connecting-IP itself; else the
    address the last proxy added; else the connection's own."""
    cf = request.headers.get("cf-connecting-ip", "").strip()
    if cf:
        return cf
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    return hops[-1] if hops else (request.client.host if request.client else "?")


def create_app(db: Optional[Database] = None) -> FastAPI:
    # a public copy does not publish the API's own documentation (it maps every route for an attacker)
    app = FastAPI(title="PlanCo", version="0.1.0", **({"docs_url": None, "redoc_url": None, "openapi_url": None} if config.PUBLIC_COPY else {}))

    app.add_middleware(_BodyCap)  # first added = innermost: its 413 reaches FastAPI unwrapped

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        """Browser protections on every answer: no framing by other sites, no type guessing, scripts only from this site."""
        if int(request.headers.get("content-length") or 0) > MAX_REQUEST_BYTES:  # refused before reading; _BodyCap counts the rest
            return JSONResponse({"detail": "This upload is too large."}, status_code=413)
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Content-Security-Policy", CSP)
        if request.headers.get("x-forwarded-proto") == "https" or request.url.scheme == "https":
            h.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp
    app.state.db = db or Database()
    app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

    def get_db() -> Database:
        return app.state.db

    @app.exception_handler(StoredFileMissing)
    async def stored_file_missing(request: Request, exc: StoredFileMissing) -> JSONResponse:
        return JSONResponse(status_code=410, content={"detail": "This file is no longer on the server (a free test server forgets uploaded "
                                                               "files when it restarts). Please upload it again."})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        """Any crash: a plain message for the screen (never a bare "Internal Server Error"), the details in the server window."""
        ref = hashlib.sha1(f"{dt.datetime.now().isoformat()}{id(exc)}".encode()).hexdigest()[:8]
        logging.getLogger("planco").error("unexpected error %s on %s %s", ref, request.method, request.url.path, exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": f"Something went wrong on the server (reference {ref}). Nothing was changed: please try "
                                                               "again. If it keeps happening, restart the app and note this reference."})

    # ------------------------------------------------------------------ auth
    def current_user(authorization: Optional[str] = Header(default=None), database: Database = Depends(get_db)) -> User:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "Not signed in.")
        digest = token_digest(authorization.split(" ", 1)[1].strip())
        with database.Session() as s:
            tok = s.get(Token, digest)
            if tok is None or tok.expires_at.replace(tzinfo=dt.timezone.utc) < dt.datetime.now(dt.timezone.utc):
                raise HTTPException(401, "Session expired. Sign in again.")
            user = s.get(User, tok.user_id)
            if user is None:
                raise HTTPException(401, "Unknown user.")
            return user


    def _issue(s, user: User) -> dict:
        token, digest, expires = new_token()
        s.add(Token(token_hash=digest, user_id=user.id, expires_at=expires))
        s.commit()
        return {"token": token, "user": {"id": user.id, "email": user.email, "name": user.name}, "expires_at": expires.isoformat()}

    @app.post("/api/auth/register")
    def register(body: Credentials, request: Request, database: Database = Depends(get_db)):
        email = body.email.strip().lower()
        if _limited("register-ip:" + _ip(request), 10):  # no bulk sign-ups on a public link
            raise HTTPException(429, "Too many new accounts from this address. Try again in an hour.")
        if "@" not in email:
            raise HTTPException(422, "Enter a valid email address.")
        with database.Session() as s:
            if s.scalar(select(User).where(User.email == email)):
                raise HTTPException(409, "An account with this email already exists.")
            user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
            s.add(user)
            s.flush()
            return _issue(s, user)

    wrong: dict[str, list[float]] = {}  # email -> times of recent wrong passwords; in memory, so a restart clears it

    @app.post("/api/auth/login")
    def login(body: Credentials, request: Request, database: Database = Depends(get_db)):
        email, ip = body.email.strip().lower(), "ip:" + _ip(request)
        now = time.monotonic()
        _forget_quiet(wrong, LOGIN_WINDOW_S, now)
        recent = [t for t in wrong.get(email, []) if now - t < LOGIN_WINDOW_S]
        from_ip = [t for t in wrong.get(ip, []) if now - t < LOGIN_WINDOW_S]
        if len(recent) >= LOGIN_TRIES:  # slows password guessing; the account owner waits a few minutes
            raise HTTPException(429, f"Too many wrong passwords for this account. Wait {LOGIN_WINDOW_S // 60} minutes, then try again.")
        if len(from_ip) >= LOGIN_IP_TRIES:
            raise HTTPException(429, f"Too many wrong passwords from this connection. Wait {LOGIN_WINDOW_S // 60} minutes, then try again.")
        with database.Session() as s:
            user = s.scalar(select(User).where(User.email == email))
            if user is None or not verify_password(body.password, user.password_hash):
                wrong[email], wrong[ip] = recent + [now], from_ip + [now]
                raise HTTPException(401, "Incorrect email or password.")
            wrong.pop(email, None)
            return _issue(s, user)

    @app.post("/api/auth/logout")
    def logout(authorization: Optional[str] = Header(default=None), database: Database = Depends(get_db)):
        if authorization and authorization.lower().startswith("bearer "):
            with database.Session() as s:
                tok = s.get(Token, token_digest(authorization.split(" ", 1)[1].strip()))
                if tok:
                    s.delete(tok)
                    s.commit()
        return {"ok": True}

    @app.post("/api/auth/logout-all")
    def logout_all(user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Sign out on every device, this one included."""
        _not_demo(user)
        with database.Session() as s:
            s.execute(delete(Token).where(Token.user_id == user.id))
            s.commit()
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(user: User = Depends(current_user)):
        return {"id": user.id, "email": user.email, "name": user.name, "demo": user.email == DEMO_EMAIL}

    def _not_demo(user: User) -> None:
        # everyone shares the demo account: changing its password or details would break "Try the demo" for the next visitor
        if user.email == DEMO_EMAIL:
            raise HTTPException(403, "The shared demo account cannot be changed. Create your own account to keep your details.")

    def _profile_out(user: User) -> dict:
        return {"email": user.email, "name": user.name, "demo": user.email == DEMO_EMAIL, **ProfileBody(**{k: v for k, v in (user.profile or {}).items()
                                                                         if k in ProfileBody.model_fields and k != "name"}).model_dump(exclude={"name"})}

    @app.get("/api/profile")
    def get_profile(user: User = Depends(current_user)):
        return _profile_out(user)

    @app.put("/api/profile")
    def put_profile(body: ProfileBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        _not_demo(user)
        if not body.name.strip():
            raise HTTPException(422, "Enter your name.")
        with database.Session() as s:
            u = s.get(User, user.id)
            u.name = body.name.strip()
            u.profile = body.model_dump(exclude={"name"})
            s.commit()
            return _profile_out(u)

    @app.post("/api/auth/password")
    def change_password(body: PasswordBody, authorization: Optional[str] = Header(default=None), user: User = Depends(current_user),
                        database: Database = Depends(get_db)):
        _not_demo(user)
        if not verify_password(body.current, user.password_hash):
            raise HTTPException(403, "The current password is not correct.")
        keep = token_digest(authorization.split(" ", 1)[1].strip())  # current_user has already checked the header
        with database.Session() as s:
            u = s.get(User, user.id)
            u.password_hash = hash_password(body.new)
            # other devices signed in with the old password are signed out; this one stays signed in
            s.execute(delete(Token).where(Token.user_id == user.id, Token.token_hash != keep))
            s.commit()
        return {"ok": True}

    # ------------------------------------------------- forgotten passwords
    asked: dict[str, list[float]] = {}  # email or address -> times a reset link was asked for (in memory)

    def _limited(key: str, per_hour: int) -> bool:
        now = time.monotonic()
        _forget_quiet(asked, 3600, now)
        recent = [t for t in asked.get(key, []) if now - t < 3600]
        asked[key] = recent + [now]
        return len(recent) >= per_hour

    @app.post("/api/auth/forgot")
    def forgot_password(body: ForgotBody, request: Request, database: Database = Depends(get_db)):
        """E-mail a one-hour link to set a new password. The answer is the same whether or not the account exists."""
        from app import mail
        email = body.email.strip().lower()
        done = {"ok": True, "message": "If an account exists for this email, a link to set a new password has been sent. It works for one hour."}
        if _limited("ip:" + _ip(request), 10) or _limited("email:" + email, 3):
            return done
        with database.Session() as s:
            user = s.scalar(select(User).where(User.email == email))
            if user is None or user.email == DEMO_EMAIL:
                return done
            token, digest, _ = new_token()
            s.add(PasswordReset(token_hash=digest, user_id=user.id, expires_at=dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)))
            s.commit()
        link = f"{config.PUBLIC_URL or str(request.base_url).rstrip('/')}/#/reset/{token}"
        text = (f"Hello {user.name or ''},\n\nSomeone (hopefully you) asked to set a new password for your PlanCo account.\n"
                f"Open this link within one hour to choose a new password:\n\n{link}\n\n"
                "If you did not ask for this, you can ignore this email: your password stays the same.\n\nPlanCo")
        try:
            sent = mail.send_mail(email, "Set a new PlanCo password", text)
        except Exception:  # noqa: BLE001 - a mail outage must not reveal whether the account exists
            log.exception("password reset email to %s failed", email)
            sent = False
        if not sent:  # no mail service: the administrator can pass the link on (it is in the server log only)
            log.warning("Password reset link for %s (no email sent): %s", email, link)
        return done

    @app.post("/api/auth/reset")
    def reset_password(body: ResetBody, database: Database = Depends(get_db)):
        with database.Session() as s:
            r = s.get(PasswordReset, token_digest(body.token))
            expired = r is None or r.used or r.expires_at.replace(tzinfo=dt.timezone.utc) < dt.datetime.now(dt.timezone.utc)
            if expired:
                raise HTTPException(400, "This link has expired or was already used. Ask for a new one on the sign-in page.")
            user = s.get(User, r.user_id)
            user.password_hash = hash_password(body.password)
            r.used = 1
            s.execute(delete(Token).where(Token.user_id == user.id))  # signed out everywhere: sign in with the new password
            s.commit()
        return {"ok": True}

    # ------------------------------------------------------- your data
    @app.get("/api/account/export")
    def export_account(user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Everything stored about the signed-in user, as one JSON file (profile and every plan)."""
        with database.Session() as s:
            projects = s.scalars(select(Project).where(Project.owner_id == user.id).order_by(Project.created_at)).all()
            data = {"exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "account": {"email": user.email, "name": user.name, "profile": user.profile or {}, "created_at": user.created_at.isoformat(),
                                "ai_keys_saved": sorted(userkeys.summary(user.ai_keys)["saved"])},  # which services, never the keys
                    "projects": [{"id": p.id, "name": p.name, "created_at": p.created_at.isoformat(), "updated_at": p.updated_at.isoformat(),
                                  "shared": bool(p.share_token), "model": p.model,
                                  "comments": [{"author": c.author, "text": c.text, "created_at": c.created_at.isoformat()}
                                               for c in s.scalars(select(PlanComment).where(PlanComment.project_id == p.id))]}
                                 for p in projects],
                    "feedback": [{"text": f.text, "page": f.page, "created_at": f.created_at.isoformat()}
                                 for f in s.scalars(select(Feedback).where(Feedback.user_id == user.id).order_by(Feedback.id))]}
        return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="planco-my-data.json"'})

    def _tell_owner(kind: str, name: str, email: str, text: str, page: str) -> None:
        """E-mail a message to the app's owner, in the background. The address is only in the server's settings
        (KBP_FEEDBACK_TO), never in the code or the pages; the sender's address goes in Reply-To."""
        import os
        import threading
        from app import mail
        to = os.environ.get("KBP_FEEDBACK_TO", "").strip()
        if not to or not mail.configured():
            return  # still kept in the database (python -m app.admin feedback)
        def go():
            try:
                mail.send_mail(to, f"PlanCo {kind}: {name[:60]}", f"{kind} from {name} <{email}>\nPage: {page or '-'}\n\n{text}\n", reply_to=email)
            except Exception as exc:  # noqa: BLE001 - the message is kept; the mail is a convenience
                log.warning("could not e-mail the %s: %s", kind, type(exc).__name__)
        threading.Thread(target=go, daemon=True).start()

    EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

    @app.post("/api/contact")
    def contact(body: ContactBody, request: Request, database: Database = Depends(get_db)):
        """The contact form on the public pages: anyone can write to the people who make PlanCo."""
        if body.website.strip():
            return {"ok": True}  # a robot filled the hidden field: answer as usual, keep nothing
        name, email, text = body.name.strip(), body.email.strip().lower(), body.message.strip()
        if not name or any(ch in name for ch in "\r\n\t") or not EMAIL.fullmatch(email):
            raise HTTPException(422, "Enter your name and a valid e-mail address, so we can reply.")
        if len(text) < 10:
            raise HTTPException(422, "Write a little more, so we can help.")
        if _limited("contact-ip:" + _ip(request), 5) or _limited("contact-all", 200):
            raise HTTPException(429, "Too many messages. Try again in an hour.")
        with database.Session() as s:
            s.add(Feedback(user_id=None, name=name, email=email, text=text, page="contact"))
            s.commit()
        _tell_owner("message", name, email, text, "contact form")
        return {"ok": True}

    @app.post("/api/feedback")
    def send_feedback(body: FeedbackBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """A message to the app's owner: what is missing, what went wrong, what would help."""
        text = body.text.strip()
        if len(text) < 3:
            raise HTTPException(422, "Write a few words first.")
        if _limited("feedback:" + user.id, 10):
            raise HTTPException(429, "Thank you, that is plenty for one hour. Try again later.")
        with database.Session() as s:
            s.add(Feedback(user_id=user.id, text=text, page=body.page.strip()))
            s.commit()
        _tell_owner("feedback", user.name or "(no name)", user.email, text, body.page.strip())
        return {"ok": True}

    @app.post("/api/account/delete")
    def delete_account(body: DeleteAccountBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Delete the account with every plan, file, share link and session. Cannot be undone."""
        _not_demo(user)
        if not verify_password(body.password, user.password_hash):
            raise HTTPException(403, "The password is not correct.")
        folders = []
        with database.Session() as s:
            for p in s.scalars(select(Project).where(Project.owner_id == user.id)).all():
                if not _drop_project(s, p):
                    folders.append(p.id)
                s.execute(delete(AuditLog).where(AuditLog.project_id == p.id))
            s.execute(delete(Token).where(Token.user_id == user.id))
            s.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
            s.execute(delete(Feedback).where(Feedback.user_id == user.id))
            s.delete(s.get(User, user.id))
            s.commit()
        for pid in folders:
            shutil.rmtree(database.store.root / "projects" / pid, ignore_errors=True)
            database.store.forget(f"projects/{pid}/")
        return {"ok": True}

    # ----------------------------------------------- share with a client
    def _public_copy(model: BuildingModel) -> BuildingModel:
        """The plan without personal details: names, addresses, the engineer, the parcel numbers, the map location, imports."""
        m = model.model_copy(deep=True)
        for f in ("client_name", "location", "designer_name", "designer_registration", "applicant_name", "applicant_address"):
            setattr(m.project, f, "")
        m.project.permit = type(m.project.permit)()
        m.plot.location = type(m.plot.location)()
        for f in ("survey_number", "block_number", "thandaper_number", "nearest_building_no", "electric_post_no", "village", "site_notes"):
            setattr(m.plot, f, "")
        m.references = []
        return m

    @app.post("/api/projects/{project_id}/share")
    def share_project(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            if not p.share_token:
                p.share_token = secrets.token_urlsafe(18)
                _audit(s, p.id, user, "project.share", {})
                s.commit()
            return {"token": p.share_token}

    @app.delete("/api/projects/{project_id}/share")
    def unshare_project(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            p.share_token = None
            _audit(s, p.id, user, "project.unshare", {})
            s.commit()
        return {"ok": True}

    @app.get("/api/shared/{token}")
    def shared_plan(token: str, database: Database = Depends(get_db)):
        """A plan its owner shared with a link: read only, without personal details. No sign-in needed."""
        if len(token) < 16:
            raise HTTPException(404, "This link does not work any more. Ask the sender for a new one.")
        with database.Session() as s:
            p = s.scalar(select(Project).where(Project.share_token == token))
            if p is None:
                raise HTTPException(404, "This link does not work any more. Ask the sender for a new one.")
            m = _public_copy(BuildingModel.model_validate(p.model))
            return {"name": p.name, "revision": p.revision, "updated_at": p.updated_at.isoformat(), "model": m.model_dump(mode="json"),
                    "derived": strip_private(derive_model(m))}

    @app.post("/api/shared/{token}/comments")
    def comment_on_shared(token: str, body: CommentBody, request: Request, database: Database = Depends(get_db)):
        """A client's comment on a shared plan, for its owner. No sign-in; limited per address and per plan."""
        if _limited("comment-ip:" + _ip(request), 20):
            raise HTTPException(429, "Too many comments sent from here. Try again in an hour.")
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "Write a comment first.")
        with database.Session() as s:
            p = s.scalar(select(Project).where(Project.share_token == token)) if len(token) >= 16 else None
            if p is None:
                raise HTTPException(404, "This link does not work any more. Ask the sender for a new one.")
            if s.scalar(select(func.count()).select_from(PlanComment).where(PlanComment.project_id == p.id)) >= 300:
                raise HTTPException(429, "This plan has too many comments. Ask the sender to clear some.")
            s.add(PlanComment(project_id=p.id, author=body.name.strip()[:80], text=text, revision=p.revision))
            s.commit()
        return {"ok": True}

    @app.get("/api/projects/{project_id}/comments")
    def list_comments(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            rows = s.scalars(select(PlanComment).where(PlanComment.project_id == project_id).order_by(PlanComment.id.desc())).all()
            return [{"id": c.id, "author": c.author, "text": c.text, "revision": c.revision, "created_at": c.created_at.isoformat()} for c in rows]

    @app.delete("/api/projects/{project_id}/comments/{comment_id}")
    def delete_comment(project_id: str, comment_id: int, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            s.execute(delete(PlanComment).where(PlanComment.project_id == project_id, PlanComment.id == comment_id))
            s.commit()
        return {"ok": True}

    # ------------------------------------------------------------- helpers
    def _project(s, project_id: str, user: User) -> Project:
        p = s.get(Project, project_id)
        if p is None or p.owner_id != user.id:
            raise HTTPException(404, "Project not found.")
        return p

    def _check_limits(model: BuildingModel) -> None:
        if len(model.building.floors) > config.MAX_FLOORS:
            raise HTTPException(422, f"At most {config.MAX_FLOORS} floors are supported.")
        for f in model.building.floors:
            if len(f.rooms) > config.MAX_ROOMS_PER_FLOOR:
                raise HTTPException(422, f"At most {config.MAX_ROOMS_PER_FLOOR} rooms per floor are supported.")
        if len(model.model_dump_json()) > config.MAX_MODEL_BYTES:
            raise HTTPException(413, "Model is too large.")

    def _audit(s, project_id: str, user: User, action: str, detail: dict) -> None:
        s.add(AuditLog(project_id=project_id, user_id=user.id, action=action, detail=detail))

    def _artifacts(s, project_id: str) -> list[dict]:
        rows = s.scalars(select(Artifact).where(Artifact.project_id == project_id).order_by(Artifact.created_at.desc())).all()
        return [{"id": a.id, "kind": a.kind, "filename": a.filename, "revision": a.revision, "sha256": a.sha256, "size": a.size,
                 "meta": a.meta, "created_at": a.created_at.isoformat()} for a in rows]

    def analyze(model: BuildingModel, artifacts: Optional[list[dict]] = None, revision: int = 0) -> dict:
        derived = derive_model(model)
        issues = validate_model(model, derived)
        rules = evaluate_rules(model, derived)
        comp = check_completeness(model)
        review = build_checklist(model, derived, issues, rules, comp, artifacts or [], revision)
        # 10 % is a drafting guide only (KBR-VENTILATION is a drafting default: Rule 41 says "sufficient")
        ventilation = ventilation_table(model, derived, 0.1 if model.project.rule_checks else None)
        sugg = suggestions(model, derived, ventilation, terrace_access(model, derived))
        pack = get_pack(model.plot.jurisdiction)
        juris = {"code": pack.code, "name": pack.name, "status": pack.status, "status_note": pack.status_note,
                 "submission": pack.submission, "title": drawing_title(model),
                 "route": submission_route(model, derived) if model.project.rule_checks else None} if pack else None
        return {"derived": strip_private(derived), "issues": issues, "rules": rules, "completeness": comp, "review": review,
                "jurisdiction": juris, "ventilation": ventilation, "suggestions": sugg}

    def _payload(s, p: Project) -> dict:
        model = BuildingModel.model_validate(p.model)
        arts = _artifacts(s, p.id)
        return {"id": p.id, "name": p.name, "revision": p.revision, "updated_at": p.updated_at.isoformat(),
                "model": model.model_dump(mode="json"), "analysis": analyze(model, arts, p.revision), "artifacts": arts,
                "history": _history_info(s, p), "share_token": p.share_token}

    def _save(s, p: Project, model: BuildingModel, user: User, action: str, detail: dict, history: str = "edit") -> None:
        """Persist a new revision. ``history``: "edit" pushes the previous revision on the
        undo stack (and clears redo); "undo"/"redo" are managed by those endpoints."""
        _check_limits(model)
        prev = p.revision
        p.model = model.model_dump(mode="json")
        p.name = model.project.name
        p.revision += 1
        p.updated_at = dt.datetime.now(dt.timezone.utc)
        if history == "edit":
            h = dict(p.history or {"undo": [], "redo": []})
            p.history = {"undo": (list(h.get("undo", [])) + [prev])[-100:], "redo": []}
        s.add(Revision(project_id=p.id, revision=p.revision, action=action, model=p.model))
        _audit(s, p.id, user, action, {**detail, "revision": p.revision})

    def _history_info(s, p: Project) -> dict:
        h = p.history or {"undo": [], "redo": []}
        def label(stack, which):
            if not stack:
                return None
            # the action that produced the state being left (undo) or returned to (redo)
            rev = p.revision if which == "undo" else stack[-1]
            row = s.scalar(select(Revision).where(Revision.project_id == p.id, Revision.revision == rev))
            return row.action if row else None
        return {"can_undo": bool(h.get("undo")), "can_redo": bool(h.get("redo")),
                "undo_label": label(h.get("undo"), "undo"), "redo_label": label(h.get("redo"), "redo")}

    def _snapshot(s, p: Project, user: User, label: str, kind: str) -> Version:
        n = (s.scalar(select(Version.number).where(Version.project_id == p.id).order_by(Version.number.desc())) or 0) + 1
        v = Version(project_id=p.id, number=n, label=label or f"Version {n}", kind=kind, model=p.model, created_by=user.id)
        s.add(v)
        return v

    # ------------------------------------------------------------ projects

    @app.get("/api/projects")
    def list_projects(user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            rows = s.scalars(select(Project).where(Project.owner_id == user.id).order_by(Project.updated_at.desc())).all()
            return [{"id": p.id, "name": p.name, "revision": p.revision, "updated_at": p.updated_at.isoformat(),
                     "is_sample": bool(p.model.get("project", {}).get("is_sample_data"))} for p in rows]

    @app.post("/api/projects")
    def create_project(body: NewProject, user: User = Depends(current_user), database: Database = Depends(get_db)):
        if body.design:
            dsn = gallery_design(body.design)
            if dsn is None:
                raise HTTPException(404, "Unknown design.")
            model = BuildingModel.model_validate(dsn["model"])
            model.project.name = body.name if body.name and body.name != "Untitled project" else dsn["title"]
        elif body.demo:
            model = demo_model()
        elif body.model is not None:
            model = body.model
        else:
            pack = get_pack(body.jurisdiction)
            if pack is None:
                raise HTTPException(422, f"Unknown jurisdiction {body.jurisdiction}.")
            model = new_model_for(pack)
            model.project.name = body.name
        _check_limits(model)
        with database.Session() as s:
            p = Project(owner_id=user.id, name=model.project.name, model=model.model_dump(mode="json"),
                        history={"undo": [], "redo": []})
            s.add(p)
            s.flush()
            s.add(Revision(project_id=p.id, revision=p.revision, action="project.create", model=p.model))
            _snapshot(s, p, user, "Initial", "initial")
            _audit(s, p.id, user, "project.create", {"demo": body.demo})
            s.commit()
            return _payload(s, p)

    def _step(project_id: str, body, user: User, database: Database, direction: str):
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, f"The project changed elsewhere (revision {p.revision}); reload first.")
            h = dict(p.history or {"undo": [], "redo": []})
            src, dst = ("undo", "redo") if direction == "undo" else ("redo", "undo")
            stack = list(h.get(src, []))
            if not stack:
                raise HTTPException(409, f"Nothing to {direction}.")
            target = stack.pop()
            row = s.scalar(select(Revision).where(Revision.project_id == p.id, Revision.revision == target))
            if row is None:
                raise HTTPException(409, f"Revision {target} is no longer available.")
            other = (list(h.get(dst, [])) + [p.revision])[-100:]
            p.history = {src: stack, dst: other}
            _save(s, p, BuildingModel.model_validate(row.model), user, f"history.{direction}", {"to_revision": target}, history="none")
            s.commit()
            return _payload(s, p)

    @app.post("/api/projects/{project_id}/undo")
    def undo(project_id: str, body: HistoryBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        return _step(project_id, body, user, database, "undo")

    @app.post("/api/projects/{project_id}/redo")
    def redo(project_id: str, body: HistoryBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        return _step(project_id, body, user, database, "redo")

    @app.post("/api/projects/{project_id}/duplicate")
    def duplicate(project_id: str, body: DuplicateBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Save As: a new project starting from the current working model."""
        with database.Session() as s:
            src = _project(s, project_id, user)
            model = BuildingModel.model_validate(src.model)
            model.project.name = body.name
            p = Project(owner_id=user.id, name=body.name, model=model.model_dump(mode="json"), history={"undo": [], "redo": []})
            s.add(p)
            s.flush()
            s.add(Revision(project_id=p.id, revision=p.revision, action="project.save_as", model=p.model))
            _snapshot(s, p, user, f"Saved as copy of '{src.name}' (rev {src.revision})", "initial")
            _audit(s, p.id, user, "project.save_as", {"source": src.id, "source_revision": src.revision})
            s.commit()
            return _payload(s, p)

    _thumbs: dict[tuple[str, int], str] = {}

    @app.get("/api/projects/{project_id}/thumbnail.svg")
    def thumbnail(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        from fastapi import Response
        from app.thumbnail import plan_svg
        with database.Session() as s:
            p = _project(s, project_id, user)
            key = (p.id, p.revision)
            if key not in _thumbs:
                if len(_thumbs) > 500:
                    _thumbs.clear()
                _thumbs[key] = plan_svg(BuildingModel.model_validate(p.model))
            return Response(_thumbs[key], media_type="image/svg+xml", headers={"Cache-Control": "private, max-age=60"})

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            return _payload(s, _project(s, project_id, user))

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            shared = _drop_project(s, p)
            _audit(s, project_id, user, "project.delete", {})
            s.commit()
        if not shared:
            shutil.rmtree(database.store.root / "projects" / p.id, ignore_errors=True)
            database.store.forget(f"projects/{p.id}/")
        return {"ok": True}

    def _drop_project(s, p: Project) -> bool:
        """Remove a plan's rows; True when another plan still uses its files (then the files stay)."""
        # SQLite does not enforce ON DELETE CASCADE here: remove every row of the plan, its undo history and chat included
        for table in (Version, Artifact, Revision, SiteIssue, ChatMessage, PlanComment):
            s.execute(delete(table).where(table.project_id == p.id))
        folder = f"projects/{p.id}/"
        # a copy made with "Save as" keeps the original's reference drawings: those files stay while a copy uses them
        shared = s.scalar(select(Project.id).where(Project.id != p.id, cast(Project.model, String).contains(folder)).limit(1))
        s.delete(p)
        return bool(shared)


    @app.put("/api/projects/{project_id}/model")
    def save_model(project_id: str, body: SaveModel, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, f"The project changed elsewhere (revision {p.revision}); reload before saving.")
            body.model.schema_version = SCHEMA_VERSION
            _save(s, p, body.model, user, body.action[:60], {})
            s.commit()
            return _payload(s, p)


    @app.post("/api/projects/{project_id}/ops")
    def apply_ops(project_id: str, body: OpsBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        try:
            ops = OPS.validate_python(body.ops)
        except ValidationError as exc:
            raise HTTPException(422, f"Invalid operation: {exc.errors()[:3]}")
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, f"The project changed elsewhere (revision {p.revision}); reload before editing.")
            model = BuildingModel.model_validate(p.model)
            new_model, results = apply_operations(model, ops, strict=body.strict)
            applied = [r for r in results if r.ok]
            if applied:
                _save(s, p, new_model, user, f"ops.{body.source}",
                      {"ops": body.ops, "messages": [r.message for r in results]})
                s.commit()
            out = _payload(s, p)
            out["results"] = [{"ok": r.ok, "message": r.message, "changed": r.changed, "created_id": r.created_id,
                               "new_errors": r.new_errors} for r in results]
            return out

    # -------------------------------------------------------- generation / AI

    @app.post("/api/projects/{project_id}/generate")
    def generate(project_id: str, body: GenerateBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = body.model or BuildingModel.model_validate(p.model)
        comp = check_completeness(model)
        if not comp["ready_to_generate"]:
            return {"alternatives": [], "conflicts": [], "questions": [m["question"] for m in comp["blocking"]]}
        res, note = generate_with_fallback(model, count=body.count, seed=body.seed)
        alts = []
        for m in res.models:
            a = analyze(m)
            alts.append({"label": m.generation.alternative_label, "score": m.generation.score, "conflicts": m.generation.conflicts,
                         "model": m.model_dump(mode="json"), "derived": a["derived"],
                         "errors": sum(1 for i in a["issues"] if i["severity"] == "error"),
                         "warnings": sum(1 for i in a["issues"] if i["severity"] == "warning")})
        return {"alternatives": alts, "conflicts": res.conflicts, "questions": res.questions, "note": note}


    @app.post("/api/projects/{project_id}/assistant")
    def assistant(project_id: str, body: AssistantBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = BuildingModel.model_validate(p.model)
            hist_rows = s.scalars(select(ChatMessage).where(ChatMessage.project_id == p.id).order_by(ChatMessage.id.desc()).limit(10)).all()
            history = [{"role": h.role, "content": h.content.get("text", "")} for h in reversed(hist_rows)]
            with ai_using(userkeys.config_for(user.ai_keys)):  # the person's own key, if they saved one
                result = run_assistant(model, body.message, history, get_provider())
            s.add(ChatMessage(project_id=p.id, role="user", content={"text": body.message}))
            s.add(ChatMessage(project_id=p.id, role="assistant", content={"text": result["reply"], "questions": result["questions"]}))
            _audit(s, p.id, user, "assistant.request", {"message": body.message, "provider": result["provider"],
                                                        "operations": [o.get("flat") for o in result["operations"]]})
            s.commit()
        return result

    @app.get("/api/projects/{project_id}/chat")
    def chat_history(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            rows = s.scalars(select(ChatMessage).where(ChatMessage.project_id == project_id).order_by(ChatMessage.id)).all()
            return [{"role": r.role, **r.content, "created_at": r.created_at.isoformat()} for r in rows[-100:]]

    # ------------------------------------------------------------ versions

    @app.get("/api/projects/{project_id}/versions")
    def versions(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            rows = s.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).all()
            return [{"id": v.id, "number": v.number, "label": v.label, "kind": v.kind, "created_at": v.created_at.isoformat(),
                     "same_as_current": v.model == p.model} for v in rows]

    @app.post("/api/projects/{project_id}/versions")
    def save_version(project_id: str, body: VersionBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            v = _snapshot(s, p, user, body.label, body.kind)
            _audit(s, p.id, user, "version.create", {"label": v.label, "number": v.number})
            s.commit()
            return {"id": v.id, "number": v.number, "label": v.label}

    @app.get("/api/projects/{project_id}/versions/{version_id}")
    def get_version(project_id: str, version_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            v = s.get(Version, version_id)
            if v is None or v.project_id != project_id:
                raise HTTPException(404, "Version not found.")
            model = BuildingModel.model_validate(v.model)
            return {"id": v.id, "number": v.number, "label": v.label, "model": model.model_dump(mode="json"),
                    "derived": strip_private(derive_model(model))}

    @app.post("/api/projects/{project_id}/versions/{version_id}/restore")
    def restore_version(project_id: str, version_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            v = s.get(Version, version_id)
            if v is None or v.project_id != project_id:
                raise HTTPException(404, "Version not found.")
            _snapshot(s, p, user, f"Before restoring v{v.number}", "auto")
            _save(s, p, BuildingModel.model_validate(v.model), user, "version.restore", {"version": v.number})  # undoable
            s.commit()
            return _payload(s, p)

    @app.get("/api/projects/{project_id}/compare")
    def compare(project_id: str, a: str, b: str = "working", user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)

            def load(ref):
                if ref == "working":
                    return BuildingModel.model_validate(p.model)
                v = s.get(Version, ref)
                if v is None or v.project_id != project_id:
                    raise HTTPException(404, "Version not found.")
                return BuildingModel.model_validate(v.model)
            ma, mb = load(a), load(b)
        return compare_models(ma, mb)

    @app.post("/api/projects/{project_id}/restore-previous")
    def restore_previous(project_id: str, body: HistoryBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Restore the most recent saved version that differs from the current model (undoable)."""
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, "The project changed elsewhere; reload first.")
            for v in s.scalars(select(Version).where(Version.project_id == p.id).order_by(Version.number.desc())).all():
                if v.model != p.model:
                    _snapshot(s, p, user, f"Before restoring v{v.number}", "auto")
                    _save(s, p, BuildingModel.model_validate(v.model), user, "version.restore", {"version": v.number})
                    s.commit()
                    out = _payload(s, p)
                    out["restored_version"] = {"number": v.number, "label": v.label}
                    return out
            raise HTTPException(409, "There is no earlier saved version that differs from the current drawing.")

    # ------------------------------------------------------------ quantities
    @app.get("/api/projects/{project_id}/quantities")
    def quantities(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = BuildingModel.model_validate(p.model)
        return compute_quantities(model)

    @app.get("/api/projects/{project_id}/permit")
    def permit(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """After the permit: validity, the next K-SMART step and its checklist, and the property tax estimate."""
        from app.ksmart import permit_status
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = BuildingModel.model_validate(p.model)
        return permit_status(model, derive_model(model))

    # ------------------------------------------------------------ concept images
    @app.post("/api/projects/{project_id}/concept")
    def concept(project_id: str, body: ConceptBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = BuildingModel.model_validate(p.model)
        return build_prompt(model, body.style, body.materials, body.view)

    # ------------------------------------------------------------ CAD import
    @app.post("/api/projects/{project_id}/references")
    def import_reference(project_id: str, body: ImportBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        try:
            data = base64.b64decode(body.content_base64, validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "File content is not valid base64.")
        if len(data) > MAX_IMPORT_BYTES:
            raise HTTPException(413, "File is too large.")
        if not body.filename.lower().endswith(".dxf"):
            raise HTTPException(422, "Only .dxf files can be imported (convert DWG to DXF first).")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "upload.dxf"
            src.write_bytes(data)
            try:
                info = inspect_dxf(src, body.units_to_mm)
            except ImportErrorUser as exc:
                raise HTTPException(422, str(exc))
            key, digest, size = database.store.put_file(src, f"projects/{project_id}/imports", keep=True)
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = BuildingModel.model_validate(p.model)
            ref = ImportedReference(filename=Path(body.filename).name[:200], storage_key=key, sha256=digest,
                                    units_to_mm=info["units_to_mm"], entity_counts=info["entity_counts"], extents_mm=info["extents_mm"])
            model.references.append(ref)
            _save(s, p, model, user, "reference.import", {"filename": ref.filename, "sha256": digest})
            s.commit()
            out = _payload(s, p)
        out["import"] = {**info, "reference_id": ref.id, "size": size}
        return out

    def _reference(s, project_id: str, ref_id: str, user: User):
        p = _project(s, project_id, user)
        model = BuildingModel.model_validate(p.model)
        ref = next((r for r in model.references if r.id == ref_id), None)
        if ref is None:
            raise HTTPException(404, "Reference not found.")
        return p, model, ref

    @app.get("/api/projects/{project_id}/references/{ref_id}/underlay")
    def reference_underlay(project_id: str, ref_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _, _, ref = _reference(s, project_id, ref_id, user)
        try:
            geo = underlay_geometry(database.store.path(ref.storage_key), ref.units_to_mm)
        except ImportErrorUser as exc:
            raise HTTPException(422, str(exc))
        return {**geo, "offset": ref.offset.model_dump()}

    @app.post("/api/projects/{project_id}/references/{ref_id}/rooms")
    def reference_rooms(project_id: str, ref_id: str, body: RoomsFromRefBody, user: User = Depends(current_user),
                        database: Database = Depends(get_db)):
        """Editable rooms from an imported DXF (preview, or apply to the ground floor). No AI is involved."""
        from app.cad_rooms import reconstruct_rooms, to_model
        with database.Session() as s:
            p, model, ref = _reference(s, project_id, ref_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, f"The project changed elsewhere (revision {p.revision}); reload first.")
            try:
                rec = reconstruct_rooms(database.store.path(ref.storage_key), ref.units_to_mm)
            except ImportErrorUser as exc:
                raise HTTPException(422, str(exc))
            if not rec["rooms"]:
                return {"applied": False, "report": rec}
            dx, dy = ref.offset.x, ref.offset.y
            for r in rec["rooms"]:
                r["polygon"] = [(x + dx, y + dy) for x, y in r["polygon"]]
            built = to_model(rec, model.building.walls.interior_thickness)
            if not body.apply:
                return {"applied": False, "report": rec, "rooms": [r.name for r in built.building.floors[0].rooms]}
            model.building.floors[0].rooms = built.building.floors[0].rooms
            model.building.floors[0].openings = built.building.floors[0].openings
            model.assumptions += built.assumptions
            _save(s, p, model, user, "references.rooms", {"ref": ref_id, "rooms": len(rec["rooms"])})
            s.commit()
            out = _payload(s, p)
            out["report"] = rec
            out["applied"] = True
            return out

    @app.post("/api/projects/{project_id}/references/{ref_id}/edit")
    def reference_edit(project_id: str, ref_id: str, body: RefEditBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p, _, ref = _reference(s, project_id, ref_id, user)
            original = database.store.path(ref.storage_key)
            before = hashlib.sha256(original.read_bytes()).hexdigest()
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / (Path(ref.filename).stem + "_edited.dxf")
                try:
                    report = edit_copy(original, out, body.edits)
                except ImportErrorUser as exc:
                    raise HTTPException(422, str(exc))
                key, digest, size = database.store.put_file(out, f"projects/{p.id}", keep=True)  # the person's edit: not made again
            after = hashlib.sha256(original.read_bytes()).hexdigest()
            meta = {**report, "source_reference": ref.filename, "source_sha256": ref.sha256, "original_unchanged": before == after == ref.sha256}
            art = Artifact(project_id=p.id, revision=p.revision, kind="dxf", filename=out.name, storage_key=key, sha256=digest, size=size, meta=meta)
            s.add(art)
            _audit(s, p.id, user, "reference.edit_copy", {"reference": ref.id, "edits": body.edits})
            s.commit()
            return {"id": art.id, "kind": "dxf", "filename": art.filename, "revision": art.revision, "sha256": digest, "size": size,
                    "meta": meta, "created_at": art.created_at.isoformat()}

    @app.put("/api/projects/{project_id}/references/{ref_id}")
    def reference_update(project_id: str, ref_id: str, body: RefUpdateBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p, model, ref = _reference(s, project_id, ref_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, "The project changed elsewhere; reload first.")
            for r in model.references:
                if r.id == ref_id:
                    if body.visible is not None:
                        r.visible = body.visible
                    if body.offset is not None:
                        r.offset = body.offset
                    if body.remove:
                        model.references = [x for x in model.references if x.id != ref_id]
                        break
            _save(s, p, model, user, "reference.update", {"reference": ref_id})
            s.commit()
            return _payload(s, p)

    # -------------------------------------------------------------- exports

    @app.post("/api/projects/{project_id}/exports")
    def create_export(project_id: str, body: ExportBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            model = BuildingModel.model_validate(p.model)
            prof = user.profile or {}
            if not model.project.designer_name and prof.get("role") in ("engineer", "licensee") and user.name:
                # the signing engineer / licensee is the signed-in professional, unless the project names someone else
                model.project.designer_name = user.name
                model.project.designer_registration = model.project.designer_registration or prof.get("licence_no", "")
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in p.name)[:60] or "project"
            if body.completion:
                model.project.proposal = "COMPLETED RESIDENTIAL BUILDING (COMPLETION PLAN)"
                safe += "_completion_plan"
            filename = f"{safe}_r{p.revision}.{body.kind}"
            with tempfile.TemporaryDirectory() as tmp:
                out = Path(tmp) / filename
                if body.kind == "dxf":
                    info = export_dxf(model, out, body.units, body.cad_version, body.paper)
                    check = verify_dxf(out)
                    if check["errors"] or check["insunits"] != (6 if info["units"] == "m" else 4):
                        raise HTTPException(500, f"Exported DXF failed re-open verification: {check}")
                    meta = {"verification": check, "floors": info["floors"], "layers": info["layers"], "units": info["units"],
                            "cad_version": info["version"],
                            "permit_sheet": info["permit_sheet"]}
                elif body.kind == "package":
                    out = out.with_suffix(".zip")
                    filename = out.name
                    meta = build_package(model, out, p.revision, body.paper, body.cad_version)
                elif body.kind == "ifc":
                    from app.export.ifc_export import export_ifc, verify_ifc
                    info = export_ifc(model, out)
                    check = verify_ifc(out)
                    if check["geometry_failures"]:
                        raise HTTPException(500, f"Exported IFC failed re-open verification: {check['geometry_failures'][:3]}")
                    meta = {"schema": info["schema"], "counts": info["counts"], "verification": {"products_with_geometry": check["products_with_geometry"]}}
                elif body.kind == "csv":
                    out.write_text(quantities_csv(compute_quantities(model)), encoding="utf-8")
                    meta = {"content": "preliminary quantities"}
                elif body.kind == "forms":
                    from app.ksmart import export_forms_pdf
                    out = out.with_suffix(".pdf")
                    filename = out.name.replace(".pdf", "_ksmart_forms.pdf")
                    meta = export_forms_pdf(model, derive_model(model), out)
                elif body.kind == "predcr":  # K-SMART automatic plan scrutiny (PreDCR layer standard)
                    from app.export.predcr import export_predcr
                    out = out.with_suffix(".dxf")
                    filename = out.name.replace(".dxf", "_ksmart_predcr.dxf")
                    meta = export_predcr(model, out)
                elif body.kind == "svg":
                    from app.export.dxf_export import export_svg
                    meta = export_svg(model, out, body.paper)
                elif body.kind == "estimate":
                    from app.estimate import export_estimate_pdf
                    out = out.with_suffix(".pdf")
                    filename = out.name.replace(".pdf", "_estimate.pdf")
                    try:
                        meta = {**export_estimate_pdf(model, derive_model(model), out), "media": "application/pdf"}
                    except ValueError as exc:
                        raise HTTPException(400, str(exc))
                elif body.kind == "dwg":
                    try:
                        info = export_dwg(model, out, body.units, body.cad_version)
                    except ExportUnavailable as exc:
                        raise HTTPException(501, str(exc))
                    meta = {"units": info["units"], "format": "AutoCAD 2000 DWG via ODA File Converter"}
                else:
                    info = export_pdf(model, out, body.paper)
                    meta = {"pages": info["pages"], "sheet": info["sheet"], "scale": info["scale"], "note": info.get("note", "")}
                    filename = filename.replace(".pdf", f"_{info['sheet']}.pdf")
                key, digest, size = database.store.put_file(out, f"projects/{p.id}")
            art = Artifact(project_id=p.id, revision=p.revision, kind=body.kind, filename=filename, storage_key=key,
                           sha256=digest, size=size, meta=meta)
            s.add(art)
            _audit(s, p.id, user, "export.create", {"kind": body.kind, "revision": p.revision, "sha256": digest})
            s.commit()
            return {"id": art.id, "kind": art.kind, "filename": filename, "revision": art.revision, "sha256": digest,
                    "size": size, "meta": meta, "created_at": art.created_at.isoformat()}

    @app.get("/api/artifacts/{artifact_id}/download")
    def download(artifact_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            a = s.get(Artifact, artifact_id)
            if a is None:
                raise HTTPException(404, "File not found.")
            _project(s, a.project_id, user)
            path = database.store.path(a.storage_key)
            media = {"pdf": "application/pdf", "dxf": "application/dxf", "dwg": "application/acad", "csv": "text/csv",
                     "package": "application/zip", "ifc": "application/x-step"}.get(a.kind) or a.meta.get("media", "application/octet-stream")
            return FileResponse(path, media_type=media, filename=a.filename)

    # -------------------------------------------------------------- review

    @app.put("/api/projects/{project_id}/review")
    def update_review(project_id: str, body: ReviewBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, "The project changed elsewhere; reload first.")
            model = BuildingModel.model_validate(p.model)
            model.review[body.item_id] = ReviewItem(status=body.status, note=body.note, reviewer=user.name or user.email,
                                                    updated_at=dt.datetime.now(dt.timezone.utc).isoformat())
            _save(s, p, model, user, "review.update", {"item": body.item_id, "status": body.status})
            s.commit()
            return _payload(s, p)

    @app.get("/api/projects/{project_id}/audit")
    def audit(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            rows = s.scalars(select(AuditLog).where(AuditLog.project_id == project_id).order_by(AuditLog.id.desc()).limit(200)).all()
            return [{"action": r.action, "detail": r.detail, "created_at": r.created_at.isoformat()} for r in rows]

    # ---------------------------------------------------------------- misc
    @app.get("/api/jurisdictions")
    def jurisdictions():
        return [p.model_dump() for p in list_packs()]

    @app.get("/api/jurisdictions/{code}/local-bodies")
    def jurisdiction_local_bodies(code: str):
        data = local_bodies(code)
        if data is None:
            raise HTTPException(404, "No list of local bodies for this state yet.")
        return data

    @app.get("/api/jurisdictions/{code}/rulesets/{ruleset_id}")
    def ruleset(code: str, ruleset_id: str):
        try:
            return load_ruleset(ruleset_id, code)
        except KeyError as exc:
            raise HTTPException(404, str(exc))


    @app.post("/api/units/parse")
    def units_parse(body: ParseBody):
        try:
            return {"mm": parse_length(body.text, body.units)}
        except ValueError as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/survey/polygon")
    def survey_polygon(body: PolygonSurveyBody):
        try:
            return polygon_from_measurements(body.sides, body.diagonals, body.inward, body.checks)
        except (SurveyError, ValueError) as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/survey/rectangle-check")
    def survey_rectangle_check(body: RectangleCheckBody):
        msg = rectangle_check(body.width, body.length, body.diagonal)
        return {"rectangle": msg is None, "message": msg or "The diagonal matches: the corners are square."}

    @app.post("/api/survey/quadrilateral")
    def survey_quadrilateral(body: SurveyBody):
        try:
            return quadrilateral_from_measurements(body.ab, body.bc, body.cd, body.da, body.ac, body.bd)
        except SurveyError as exc:
            raise HTTPException(422, str(exc))

    def _upload(body: ReadDrawingBody) -> tuple[bytes, str]:
        """The uploaded drawing's bytes and media type, checked."""
        name = body.filename.lower()
        if name.endswith(".dxf"):
            raise HTTPException(422, "DXF files are opened as an existing drawing: use 'Existing drawings (DXF import)' in the Site tab.")
        if name.endswith((".dwg", ".dwf", ".dwfx")):
            raise HTTPException(422, "DWG and DWF files cannot be read directly. In AutoCAD use 'Export > PDF' (or Save As DXF) and upload that file.")
        media = "application/pdf" if name.endswith(".pdf") else {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                                                                  "webp": "image/webp", "gif": "image/gif"}.get(name.rsplit(".", 1)[-1])
        if media is None:
            raise HTTPException(422, "Upload a photo (JPG, PNG, WEBP) or a PDF.")
        try:
            data = base64.b64decode(body.content_base64, validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "File content is not valid base64.")
        if len(data) > 20 * 1024 * 1024:
            raise HTTPException(413, "File is larger than 20 MB.")
        return data, media

    def _keep_source(database: Database, project_id: str, user: User, filename: str, data: bytes, media: str, meta: dict) -> str:
        """Keep the user's drawing with the project, unchanged, to compare with the plan built from it."""
        with database.Session() as s, tempfile.TemporaryDirectory() as tmp:
            p = _project(s, project_id, user)
            src = Path(tmp) / ("source" + Path(filename.lower()).suffix)
            src.write_bytes(data)
            key, digest, size = database.store.put_file(src, f"projects/{p.id}", keep=True)
            art = Artifact(project_id=p.id, revision=p.revision, kind="source", filename=Path(filename).name[:300], storage_key=key,
                           sha256=digest, size=size, meta={"media": media, **meta})
            s.add(art)
            s.commit()
            return art.id

    @app.post("/api/projects/{project_id}/read-drawing")
    def read_drawing_endpoint(project_id: str, body: ReadDrawingBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Read a sketch photo or plan with the vision model. Nothing is changed; the reading is returned for review."""
        with database.Session() as s:
            _project(s, project_id, user)
        data, media = _upload(body)
        try:
            with ai_using(userkeys.config_for(user.ai_keys)):
                reading = review_reading(read_drawing(data, media))
        except VisionUnavailable as exc:
            raise HTTPException(503, str(exc))
        source_id = _keep_source(database, project_id, user, body.filename, data, media, {"reading": reading.model_dump()})
        return {"reading": reading.model_dump(), "source_id": source_id}

    @app.post("/api/projects/{project_id}/source")
    def keep_source_endpoint(project_id: str, body: ReadDrawingBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """Keep a drawing the user will trace themselves (no AI). Nothing in the plan changes."""
        with database.Session() as s:
            _project(s, project_id, user)
        data, media = _upload(body)
        if media == "application/pdf":
            raise HTTPException(422, "To trace a drawing, upload it as a photo or picture (JPG, PNG or WEBP).")
        return {"source_id": _keep_source(database, project_id, user, body.filename, data, media, {"traced": True})}

    @app.post("/api/projects/{project_id}/ai-picture")
    def ai_picture(project_id: str, body: AiPictureBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        """A lifelike version of one of the house pictures (an illustration: details can differ from the drawing)."""
        from app.ai.render import ImageUnavailable, enhance, image_model
        with database.Session() as s:
            _project(s, project_id, user)
        try:
            png = base64.b64decode(body.image_base64.split(",")[-1], validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "The picture is not valid base64.")
        if len(png) > 8 * 1024 * 1024 or png[:4] != bytes([0x89, 0x50, 0x4E, 0x47]):  # PNG signature
            raise HTTPException(422, "Send a PNG picture under 8 MB.")
        try:
            with ai_using(userkeys.config_for(user.ai_keys, "gemini")):  # pictures need Gemini: the person's Gemini key
                data, mime = enhance(png, body.style)
        except ImageUnavailable as exc:
            raise HTTPException(503, str(exc))
        return {"image": f"data:{mime};base64,{base64.b64encode(data).decode()}", "model": image_model(), "style": body.style,
                "note": "AI illustration made from the 3D picture: materials and surroundings are invented and details can differ from the drawing."}

    @app.post("/api/review-reading")
    def review_reading_endpoint(body: DrawingReading, traced: bool = False, user: User = Depends(current_user)):
        """The checks a reading gets before it is shown (sizes from the text, positions from the room outlines), without AI.
        Used for rooms the user traced over their own drawing."""
        return review_reading(body, traced=traced).model_dump()

    @app.post("/api/projects/{project_id}/apply-reading")
    def apply_reading_endpoint(project_id: str, body: ApplyReadingBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, "The project changed elsewhere; reload first.")
            try:
                model, notes = apply_reading(BuildingModel.model_validate(p.model), body.reading, body.build_rooms, body.place_openings)
            except ValueError as exc:
                raise HTTPException(422, str(exc))
            _save(s, p, model, user, "reading.apply", {"build_rooms": body.build_rooms, "place_openings": body.place_openings, "source": body.source_id})
            if body.build_rooms:  # the plan exactly as read: it can be compared with and restored later, whatever is edited
                src = s.get(Artifact, body.source_id) if body.source_id else None
                _snapshot(s, p, user, f"Original: as read from {src.filename if src and src.project_id == p.id else 'the drawing'}", "original")
            s.commit()
            out = _payload(s, p)
        out["notes"] = notes
        return out

    # ------------------------------------------------------------ site problems (supervisor)

    ISSUE_STATUS = ("open", "in_progress", "awaiting_inspection", "resolved")
    PHOTO_TYPES = {b"\xff\xd8\xff": ("image/jpeg", ".jpg"), b"\x89PNG": ("image/png", ".png"), b"RIFF": ("image/webp", ".webp")}

    def _issue_out(i: SiteIssue) -> dict:
        return {"id": i.id, "number": i.number, "title": i.title, "location": i.location, "details": i.details, "assigned_to": i.assigned_to,
                "status": i.status, "photos": [{"n": k, "filename": ph["filename"]} for k, ph in enumerate(i.photos)], "history": i.history,
                "created_at": i.created_at.isoformat(), "updated_at": i.updated_at.isoformat()}

    def _photo(database: Database, project_id: str, photo: dict) -> dict:
        try:
            data = base64.b64decode(photo.get("content_base64", ""), validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "Photo content is not valid base64.")
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(413, "Photo is larger than 10 MB.")
        kind = next((v for sig, v in PHOTO_TYPES.items() if data.startswith(sig)), None)
        if kind is None or (kind[0] == "image/webp" and data[8:12] != b"WEBP"):
            raise HTTPException(422, "Use a JPG, PNG or WEBP photo.")
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / ("photo" + kind[1])
            f.write_bytes(data)
            key, digest, _ = database.store.put_file(f, f"projects/{project_id}/site", keep=True)
        return {"key": key, "sha256": digest, "filename": Path(str(photo.get("filename") or "photo")).name[:120], "media": kind[0]}

    def _who(user: User) -> str:
        return user.name or user.email

    @app.get("/api/projects/{project_id}/issues")
    def list_issues(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            rows = s.scalars(select(SiteIssue).where(SiteIssue.project_id == project_id).order_by(SiteIssue.number.desc())).all()
            return [_issue_out(i) for i in rows]

    @app.post("/api/projects/{project_id}/issues")
    def create_issue(project_id: str, body: IssueBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        if not body.title.strip():
            raise HTTPException(422, "Say what the problem is.")
        with database.Session() as s:
            _project(s, project_id, user)
        photos = [_photo(database, project_id, ph) for ph in body.photos[:5]]
        with database.Session() as s:
            p = _project(s, project_id, user)
            n = (s.scalar(select(SiteIssue.number).where(SiteIssue.project_id == p.id).order_by(SiteIssue.number.desc())) or 0) + 1
            now = dt.datetime.now(dt.timezone.utc)
            i = SiteIssue(project_id=p.id, number=n, title=body.title.strip()[:300], location=body.location[:200], details=body.details[:4000],
                          assigned_to=body.assigned_to[:200], status="open", photos=photos, created_by=user.id,
                          history=[{"at": now.isoformat(), "by": _who(user), "status": "open", "note": "Recorded"}])
            s.add(i)
            _audit(s, p.id, user, "issue.create", {"number": n})
            s.commit()
            return _issue_out(i)

    @app.patch("/api/projects/{project_id}/issues/{issue_id}")
    def update_issue(project_id: str, issue_id: str, body: IssueUpdateBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        if body.status is not None and body.status not in ISSUE_STATUS:
            raise HTTPException(422, "Unknown status.")
        with database.Session() as s:
            _project(s, project_id, user)
        photos = [_photo(database, project_id, ph) for ph in body.add_photos[:5]]
        with database.Session() as s:
            _project(s, project_id, user)
            i = s.get(SiteIssue, issue_id)
            if i is None or i.project_id != project_id:
                raise HTTPException(404, "Problem not found.")
            for f in ("title", "location", "details", "assigned_to"):
                v = getattr(body, f)
                if v is not None:
                    setattr(i, f, v[:4000])
            if photos:
                i.photos = list(i.photos) + photos
            if body.status is not None or body.note:
                i.status = body.status or i.status
                i.history = list(i.history) + [{"at": dt.datetime.now(dt.timezone.utc).isoformat(), "by": _who(user), "status": i.status,
                                                "note": (body.note or "")[:500]}]
            i.updated_at = dt.datetime.now(dt.timezone.utc)
            _audit(s, project_id, user, "issue.update", {"number": i.number, "status": i.status})
            s.commit()
            return _issue_out(i)

    @app.get("/api/projects/{project_id}/issues/{issue_id}/photos/{n}")
    def issue_photo(project_id: str, issue_id: str, n: int, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            _project(s, project_id, user)
            i = s.get(SiteIssue, issue_id)
            if i is None or i.project_id != project_id or not 0 <= n < len(i.photos):
                raise HTTPException(404, "Photo not found.")
            ph = i.photos[n]
            return FileResponse(database.store.path(ph["key"]), media_type=ph["media"], filename=ph["filename"])

    @app.get("/api/projects/{project_id}/issues-report")
    def issues_report(project_id: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        from app.site_report import write_report
        with database.Session() as s:
            p = _project(s, project_id, user)
            rows = s.scalars(select(SiteIssue).where(SiteIssue.project_id == project_id)).all()
            issues = [{"number": i.number, "title": i.title, "location": i.location, "details": i.details, "assigned_to": i.assigned_to,
                       "status": i.status, "photos": i.photos, "history": i.history} for i in rows]
            name = p.name
        out = Path(tempfile.mkdtemp()) / "site_inspection_report.pdf"
        write_report(out, name, issues, lambda ph: database.store.path(ph["key"]))
        safe = "".join(ch if ch.isalnum() else "_" for ch in name)[:50] or "project"
        return FileResponse(out, media_type="application/pdf", filename=f"{safe}_site_report.pdf")

    def _my_keys(authorization, database):
        """The signed-in person's saved AI keys (None for a visitor or a bad token): public pages still answer."""
        if not authorization:
            return None
        try:
            return current_user(authorization, database).ai_keys
        except HTTPException:
            return None

    @app.get("/api/ai/status")
    def ai_status(authorization: Optional[str] = Header(default=None), database: Database = Depends(get_db)):
        from app.ai.llm import resolve
        with ai_using(userkeys.config_for(_my_keys(authorization, database))):  # the person's own key, if they saved one
            cfg = resolve()
        return {"provider": cfg.provider, "model": cfg.model or None, "vision_model": cfg.vision_model or None,
                "configured": cfg.provider != "offline",
                "uses": ["Understanding typed requests (assistant)", "Reading photos/PDFs of sketches and plans"],
                "not_ai": ["Floor-plan generation, geometry, validation, quantities and exports are deterministic code"]}

    @app.post("/api/ai/test")
    def ai_test(user: User = Depends(current_user)):
        """A real round trip to the configured AI service."""
        with ai_using(userkeys.config_for(user.ai_keys)):  # test the person's own key when they saved one
            return _ai_round_trip()

    def _ai_round_trip() -> dict:
        from app.ai.llm import LLMError, OpenAICompatible, anthropic_client, resolve
        cfg = resolve()
        if cfg.provider == "offline":
            return {"ok": False, "provider": "offline", "message": "No AI key is configured; the offline parser is used."}
        try:
            if cfg.provider == "anthropic":
                import time
                t0 = time.time()
                r = anthropic_client().messages.create(model=cfg.model, max_tokens=64,
                                                          messages=[{"role": "user", "content": "Reply with the word OK."}])
                return {"ok": r.stop_reason != "refusal", "provider": cfg.label, "latency_ms": round((time.time() - t0) * 1000)}
            res = OpenAICompatible(cfg, timeout=60).ping()
            return {**res, "provider": cfg.label}
        except (LLMError, Exception) as exc:  # noqa: BLE001 - report any failure to the user
            return {"ok": False, "provider": cfg.label, "message": f"{type(exc).__name__}: {str(exc)[:300]}"}

    @app.post("/api/projects/{project_id}/services")
    def set_services(project_id: str, body: ServicesBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        bad = [k for k in body.kinds if k not in ("well", "septic_tank", "soak_pit", "waste_pit", "rainwater_pit", "swimming_pool", "trees")]
        if bad:
            raise HTTPException(422, f"Unknown service: {', '.join(bad)}")
        with database.Session() as s:
            p = _project(s, project_id, user)
            if body.base_revision != p.revision:
                raise HTTPException(409, f"The project changed elsewhere (revision {p.revision}); reload first.")
            model, notes = place_services(BuildingModel.model_validate(p.model), [k for k in body.kinds if k != "trees"])
            if "trees" in body.kinds:  # trees go after the services so they keep clear of them
                from app.geometry.site_works import place_trees
                model, tree_notes = place_trees(model)
                notes += tree_notes
            elif any(t.source == "auto" for t in model.plot.trees):
                model.plot.trees = [t for t in model.plot.trees if t.source == "user"]
            _save(s, p, model, user, "site.services", {"kinds": body.kinds, "notes": notes})
            s.commit()
            out = _payload(s, p)
            out["notes"] = notes
            return out

    @app.get("/api/designs")
    def designs(limit: Optional[int] = None):
        """Ready-made designs for the gallery (public; no personal data). limit=1 gives the first one quickly (guest page)."""
        if limit:
            from app.designs import HIDDEN, TEMPLATES
            shown = [t for t in TEMPLATES if t[0] not in HIDDEN][:limit]  # never a design taken out of the gallery
            return [{k: v for k, v in d.items() if k != "model"} for d in (gallery_design(t[0]) for t in shown) if d]
        return gallery()

    def _local(request: Request) -> bool:
        # a public copy never takes settings from the web, whatever address a request claims
        return not config.PUBLIC_COPY and (request.client.host if request.client else "") in ("127.0.0.1", "::1", "localhost", "testclient")

    @app.get("/api/settings/ai")
    def get_ai_settings(request: Request, user: User = Depends(current_user)):
        import os
        from app.ai.llm import resolve
        cfg = resolve()
        return {"editable": _local(request), "provider": cfg.provider, "model": cfg.model or None,
                "keys": {name: bool(os.environ.get(var)) for name, var in AI_KEY_VARS.items()}, "fallback": os.environ.get("KBP_AI_FALLBACK", "") == "all",
                "note": "Keys are stored in backend/.env on this computer and are never shown again."}

    @app.put("/api/settings/ai")
    def put_ai_settings(body: AISettingsBody, request: Request, user: User = Depends(current_user)):
        if not _local(request):
            raise HTTPException(403, "AI keys can only be changed on the computer that runs the server.")
        key = body.api_key.strip()
        upd: dict[str, Optional[str]] = {}
        if key or body.fallback is None:  # saving only the backup switch keeps the saved keys and the main service
            upd = {AI_KEY_VARS[body.provider]: key or None, "KBP_AI_PROVIDER": body.provider if key else "auto"}
        if body.fallback is not None:
            upd["KBP_AI_FALLBACK"] = "all" if body.fallback else None
        if body.provider == "openai_compatible":
            upd["KBP_LLM_BASE_URL"] = body.base_url.strip() or None
            upd["KBP_LLM_MODEL"] = body.model.strip() or None
        _write_env(upd)
        return get_ai_settings(request, user)

    @app.get("/api/health")
    def health(authorization: Optional[str] = Header(default=None), database: Database = Depends(get_db)):
        """What this server can do; for a signed-in person, with their own AI key if they saved one."""
        mine = _my_keys(authorization, database)
        with ai_using(userkeys.config_for(mine)):
            ai, vision = get_provider().name, vision_available()
        with ai_using(userkeys.config_for(mine, "gemini")):
            pictures = image_available()
        return {"ok": True, "schema_version": SCHEMA_VERSION, "ai_provider": ai, "dwg_export": dwg_available(),
                "vision": vision, "demo_login": config.SEED_DEMO, "ai_pictures": pictures}

    # ------------------------------------------------------------ people's own AI keys
    @app.get("/api/account/ai")
    def my_ai(user: User = Depends(current_user)):
        return userkeys.summary(user.ai_keys)

    @app.put("/api/account/ai")
    def save_my_ai_key(body: AIKeyBody, user: User = Depends(current_user), database: Database = Depends(get_db)):
        _not_demo(user)
        if body.provider not in userkeys.PROVIDERS:
            raise HTTPException(422, "Choose Google Gemini, Groq, NVIDIA or Hugging Face.")
        key = body.api_key.strip()
        if any(ch.isspace() for ch in key):
            raise HTTPException(422, "Paste the key without spaces.")
        if not userkeys.can_store():
            raise HTTPException(503, "This server is not set up to keep AI keys (KBP_SECRET_KEY is missing).")
        if _limited("ai-key:" + user.id, 20):
            raise HTTPException(429, "Too many changes. Try again in an hour.")
        with database.Session() as s:
            u = s.get(User, user.id)
            keys = dict(u.ai_keys or {})
            keys[body.provider] = userkeys.seal(key)
            keys["use"] = body.provider
            u.ai_keys = keys
            s.commit()
            return userkeys.summary(keys)

    @app.delete("/api/account/ai/{provider}")
    def remove_my_ai_key(provider: str, user: User = Depends(current_user), database: Database = Depends(get_db)):
        with database.Session() as s:
            u = s.get(User, user.id)
            keys = {k: v for k, v in (u.ai_keys or {}).items() if k != provider}
            if keys.get("use") == provider or keys.get("use") not in keys:
                keys["use"] = next((p for p in userkeys.PROVIDERS if p in keys), None)
            u.ai_keys = keys
            s.commit()
            return userkeys.summary(keys)

    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


def new_model_for(pack) -> BuildingModel:
    """A blank model with the jurisdiction pack's drafting defaults applied."""
    m = BuildingModel()
    d = pack.defaults
    m.plot.jurisdiction = pack.code
    m.project.display_units = d.get("display_units", m.project.display_units)
    m.project.dimension_style = d.get("dimension_style", m.project.dimension_style)
    m.building.walls.exterior_thickness = d.get("exterior_wall_mm", m.building.walls.exterior_thickness)
    m.building.walls.interior_thickness = d.get("interior_wall_mm", m.building.walls.interior_thickness)
    for f in m.building.floors:
        f.floor_height = d.get("floor_height_mm", f.floor_height)
    return m


def seed_demo_user(db: Database) -> None:
    """Optional local demo account (KBP_SEED_DEMO=1). Credentials are documented in the README."""
    with db.Session() as s:
        if s.scalar(select(User).where(User.email == DEMO_EMAIL)):
            return
        user = User(email=DEMO_EMAIL, name="Demo Engineer", password_hash=hash_password("demo-password"))
        s.add(user)
        s.flush()
        model = demo_model()
        p = Project(owner_id=user.id, name=model.project.name, model=model.model_dump(mode="json"), history={"undo": [], "redo": []})
        s.add(p)
        s.flush()
        s.add(Revision(project_id=p.id, revision=p.revision, action="project.create", model=p.model))
        s.add(Version(project_id=p.id, number=1, label="Initial (sample)", kind="initial", model=p.model, created_by=user.id))
        s.commit()


def build() -> FastAPI:
    database = Database()
    warm_gallery()
    if config.SEED_DEMO:
        seed_demo_user(database)
    return create_app(database)
