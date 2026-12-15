
# -*- coding: utf-8 -*-
"""
YourHR: FastAPI + SQLite.
Р—Р°РїСѓСЃРє:
py -m uvicorn app:app --reload --port 8000
"""

import os
import re
import hmac
import smtplib
import hashlib
import secrets
import sqlite3

from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from db import DB_NAME, create_database


# ==================================================
# РќРђРЎРўР РћР™РљР
# ==================================================

SECRET_KEY = os.getenv(
    "YOURHR_SECRET_KEY",
    "yourhr-local-development-secret-change-before-deployment"
)

SESSION_COOKIE = "yourhr_session"

SMTP_HOST = os.getenv("YOURHR_SMTP_HOST", "smtp.yandex.ru")
SMTP_PORT = int(os.getenv("YOURHR_SMTP_PORT", "465"))
SMTP_EMAIL = os.getenv("YOURHR_SMTP_EMAIL", "")
SMTP_PASSWORD = os.getenv("YOURHR_SMTP_PASSWORD", "")

# Р’РєР»СЋС‡Р°С‚СЊ С‚РѕР»СЊРєРѕ РґР»СЏ Р»РѕРєР°Р»СЊРЅРѕРіРѕ С‚РµСЃС‚РёСЂРѕРІР°РЅРёСЏ.
# РџСЂРё РІРєР»СЋС‡РµРЅРёРё РєРѕРґ РїРѕРґС‚РІРµСЂР¶РґРµРЅРёСЏ РІРѕР·РІСЂР°С‰Р°РµС‚СЃСЏ РІ API,
# РµСЃР»Рё SMTP РЅРµ РЅР°СЃС‚СЂРѕРµРЅ.
ALLOW_DEV_VERIFICATION = (
    os.getenv("YOURHR_ALLOW_DEV_VERIFICATION", "false").lower()
    == "true"
)


# ==================================================
# РџР РР›РћР–Р•РќРР•
# ==================================================

app = FastAPI(
    title="YourHR API",
    description="РџР»Р°С‚С„РѕСЂРјР° РїРѕРёСЃРєР° СЂР°Р±РѕС‚С‹ Рё РїРѕРґР±РѕСЂР° РІР°РєР°РЅСЃРёР№",
    version="4.0.0",
)

app.add_middleware(
    SessionMiddleware,
    secret_key=SECRET_KEY,
    session_cookie=SESSION_COOKIE,
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
    https_only=False,
)

app.mount(
    "/static",
    StaticFiles(directory="static"),
    name="static"
)

templates = Jinja2Templates(directory="templates")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    """РЎРѕР·РґР°РЅРёРµ Рё РѕР±РЅРѕРІР»РµРЅРёРµ СЃС‚СЂСѓРєС‚СѓСЂС‹ Р±Р°Р·С‹ РїСЂРё Р·Р°РїСѓСЃРєРµ."""
    create_database()


# ==================================================
# РњРћР”Р•Р›Р Р—РђРџР РћРЎРћР’
# ==================================================

class RegisterRequest(BaseModel):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(default="", max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


class VerifyEmailRequest(BaseModel):
    email: str
    code: str = Field(min_length=6, max_length=6)


class ResendCodeRequest(BaseModel):
    email: str


class ProfileRequest(BaseModel):
    first_name: str = ""
    last_name: str = ""
    work_format: str = ""
    professions: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)


class FavoriteRequest(BaseModel):
    vacancy_id: int


# ==================================================
# РџРћР”РљР›Р®Р§Р•РќРР• Рљ Р‘РђР—Р• Р”РђРќРќР«РҐ
# ==================================================

def get_connection():
    connection = sqlite3.connect(DB_NAME)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# ==================================================
# Р‘Р•Р—РћРџРђРЎРќРћРЎРўР¬ Р РџРђР РћР›Р
# ==================================================

def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email(email: str):
    pattern = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

    if not re.match(pattern, email):
        raise HTTPException(
            status_code=400,
            detail="РЈРєР°Р¶РёС‚Рµ РєРѕСЂСЂРµРєС‚РЅС‹Р№ Р°РґСЂРµСЃ СЌР»РµРєС‚СЂРѕРЅРЅРѕР№ РїРѕС‡С‚С‹"
        )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)

    password_hash = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
    )

    return (
        salt.hex()
        + ":"
        + password_hash.hex()
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, hash_hex = stored_hash.split(":", 1)

        salt = bytes.fromhex(salt_hex)
        expected_hash = bytes.fromhex(hash_hex)

        actual_hash = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=16384,
            r=8,
            p=1,
        )

        return hmac.compare_digest(
            actual_hash,
            expected_hash
        )

    except (ValueError, TypeError):
        return False


def hash_email_code(code: str) -> str:
    return hmac.new(
        SECRET_KEY.encode("utf-8"),
        code.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


# ==================================================
# Р РђР‘РћРўРђ РЎ РџРћР›Р¬Р—РћР’РђРўР•Р›Р•Рњ
# ==================================================

def get_current_user(request: Request):
    user_id = request.session.get("user_id")

    if not user_id:
        return None

    connection = get_connection()

    try:
        user = connection.execute("""
            SELECT
                id,
                email,
                first_name,
                last_name,
                is_verified,
                work_format,
                created_at
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

        if not user or not user["is_verified"]:
            request.session.clear()
            return None

        return dict(user)

    finally:
        connection.close()


def require_user(request: Request):
    user = get_current_user(request)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="РќРµРѕР±С…РѕРґРёРјРѕ РІРѕР№С‚Рё РІ Р°РєРєР°СѓРЅС‚"
        )

    return user


# ==================================================
# РћРўРџР РђР’РљРђ РџРРЎР¬РњРђ
# ==================================================


def send_verification_email(email: str, code: str):
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        print("SMTP ERROR: РЅР°СЃС‚СЂРѕР№РєРё РѕС‚РїСЂР°РІРёС‚РµР»СЏ РѕС‚СЃСѓС‚СЃС‚РІСѓСЋС‚")
        return False

    message = EmailMessage()

    message["Subject"] = "РџРѕРґС‚РІРµСЂР¶РґРµРЅРёРµ СЂРµРіРёСЃС‚СЂР°С†РёРё YourHR"
    message["From"] = SMTP_EMAIL
    message["To"] = email

    message.set_content(
        f"""Р—РґСЂР°РІСЃС‚РІСѓР№С‚Рµ!

Р”Р»СЏ РїРѕРґС‚РІРµСЂР¶РґРµРЅРёСЏ СЂРµРіРёСЃС‚СЂР°С†РёРё РІ YourHR
РІРІРµРґРёС‚Рµ СЃР»РµРґСѓСЋС‰РёР№ РєРѕРґ:

{code}

РљРѕРґ РґРµР№СЃС‚РІСѓРµС‚ 10 РјРёРЅСѓС‚.

Р•СЃР»Рё РІС‹ РЅРµ СЂРµРіРёСЃС‚СЂРёСЂРѕРІР°Р»РёСЃСЊ РЅР° YourHR,
РїСЂРѕСЃС‚Рѕ РїСЂРѕРёРіРЅРѕСЂРёСЂСѓР№С‚Рµ СЌС‚Рѕ РїРёСЃСЊРјРѕ.
"""
    )

    try:
        print("SMTP: РїРѕРґРєР»СЋС‡РµРЅРёРµ...")

        if SMTP_PORT == 465:
            with smtplib.SMTP_SSL(
                SMTP_HOST,
                SMTP_PORT,
                timeout=20
            ) as server:
                print("SMTP: Р°РІС‚РѕСЂРёР·Р°С†РёСЏ...")
                server.login(SMTP_EMAIL, SMTP_PASSWORD)

                print("SMTP: РѕС‚РїСЂР°РІРєР° РїРёСЃСЊРјР°...")
                refused = server.send_message(message)

                if refused:
                    print("SMTP: РїРѕР»СѓС‡Р°С‚РµР»СЊ РѕС‚РєР»РѕРЅС‘РЅ:", refused)
                    return False

        else:
            with smtplib.SMTP(
                SMTP_HOST,
                SMTP_PORT,
                timeout=20
            ) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()

                print("SMTP: Р°РІС‚РѕСЂРёР·Р°С†РёСЏ...")
                server.login(SMTP_EMAIL, SMTP_PASSWORD)

                print("SMTP: РѕС‚РїСЂР°РІРєР° РїРёСЃСЊРјР°...")
                refused = server.send_message(message)

                if refused:
                    print("SMTP: РїРѕР»СѓС‡Р°С‚РµР»СЊ РѕС‚РєР»РѕРЅС‘РЅ:", refused)
                    return False

        print("SMTP: РїРёСЃСЊРјРѕ СѓСЃРїРµС€РЅРѕ РѕС‚РїСЂР°РІР»РµРЅРѕ!")
        return True

    except Exception as error:
        print("SMTP ERROR:", type(error).__name__)
        print("SMTP DETAILS:", repr(error))
        return False


def create_email_code(connection, user_id: int):
    code = f"{secrets.randbelow(1000000):06d}"

    code_hash = hash_email_code(code)

    expires_at = (
        datetime.utcnow() + timedelta(minutes=10)
    ).isoformat(timespec="seconds")

    connection.execute("""
        UPDATE email_codes
        SET used_at = ?
        WHERE user_id = ?
          AND used_at IS NULL
    """, (
        datetime.utcnow().isoformat(timespec="seconds"),
        user_id
    ))

    connection.execute("""
        INSERT INTO email_codes (
            user_id,
            code_hash,
            expires_at
        )
        VALUES (?, ?, ?)
    """, (
        user_id,
        code_hash,
        expires_at
    ))

    return code


# ==================================================
# HTML-РЎРўР РђРќРР¦Р«
# ==================================================

def render_page(request: Request, page_name: str):
    active_pages = {
        "index.html": "home",
        "vacancies.html": "vacancies",
        "profile.html": "profile",
        "favorites.html": "favorites",
        "companies.html": "companies",
        "top_companies.html": "top-companies",
        "register.html": "register",
        "login.html": "login",
        "verify_email.html": "verify-email",
    }

    return templates.TemplateResponse(
        request=request,
        name=page_name,
        context={
            "request": request,
            "active_page": active_pages.get(page_name, ""),
        },
    )


@app.get("/")
async def home(request: Request):
    return render_page(request, "index.html")


@app.get("/vacancies-page")
async def vacancies_page(request: Request):
    return render_page(request, "vacancies.html")


@app.get("/profile")
async def profile_page(request: Request):
    return render_page(request, "profile.html")


@app.get("/favorites")
async def favorites_page(request: Request):
    return render_page(request, "favorites.html")


@app.get("/companies")
async def companies_page(request: Request):
    return render_page(request, "companies.html")


@app.get("/top-companies")
async def top_companies_page(request: Request):
    return render_page(request, "top_companies.html")


@app.get("/register")
async def register_page(request: Request):
    return render_page(request, "register.html")


@app.get("/login")
async def login_page(request: Request):
    return render_page(request, "login.html")


@app.get("/verify-email")
async def verify_email_page(request: Request):
    return render_page(request, "verify_email.html")


# ==================================================
# Р Р•Р“РРЎРўР РђР¦РРЇ
# ==================================================


@app.post("/auth/register")
def register(data: RegisterRequest):
    print("SERVER DATABASE:", DB_NAME)

    email = normalize_email(data.email)
    first_name = data.first_name.strip()
    last_name = data.last_name.strip()

    validate_email(email)

    if not first_name:
        raise HTTPException(
            status_code=400,
            detail="Р’РІРµРґРёС‚Рµ РёРјСЏ"
        )

    connection = get_connection()

    try:
        existing = connection.execute("""
            SELECT id, is_verified
            FROM users
            WHERE LOWER(email) = ?
        """, (email,)).fetchone()

        if existing:
            if existing["is_verified"]:
                raise HTTPException(
                    status_code=409,
                    detail="Р­С‚Р° РїРѕС‡С‚Р° СѓР¶Рµ Р·Р°СЂРµРіРёСЃС‚СЂРёСЂРѕРІР°РЅР°. Р’РѕР№РґРёС‚Рµ РІ Р°РєРєР°СѓРЅС‚."
                )

            # РђРєРєР°СѓРЅС‚ СЃСѓС‰РµСЃС‚РІСѓРµС‚, РЅРѕ РїРѕС‡С‚Р° РµС‰С‘ РЅРµ РїРѕРґС‚РІРµСЂР¶РґРµРЅР°.
            # РќРµ СЃРѕР·РґР°С‘Рј РґСѓР±Р»РёРєР°С‚ вЂ” РѕС‚РїСЂР°РІР»СЏРµРј РЅРѕРІС‹Р№ РєРѕРґ.
            user_id = existing["id"]

            print("REGISTRATION: РїРѕРІС‚РѕСЂРЅР°СЏ РѕС‚РїСЂР°РІРєР° РєРѕРґР°")

        else:
            password_hash = hash_password(data.password)

            cursor = connection.execute("""
                INSERT INTO users (
                    email,
                    password_hash,
                    first_name,
                    last_name,
                    is_verified
                )
                VALUES (?, ?, ?, ?, 0)
            """, (
                email,
                password_hash,
                first_name,
                last_name
            ))

            user_id = cursor.lastrowid

            print("REGISTRATION: СЃРѕР·РґР°РЅ РЅРѕРІС‹Р№ Р°РєРєР°СѓРЅС‚")

        # Р”Р»СЏ РЅРѕРІРѕРіРѕ Рё РЅРµРїРѕРґС‚РІРµСЂР¶РґС‘РЅРЅРѕРіРѕ Р°РєРєР°СѓРЅС‚Р°
        # СЃРѕР·РґР°С‘Рј РЅРѕРІС‹Р№ РєРѕРґ, РїСЂРµРґС‹РґСѓС‰РёР№ СЃС‚Р°РЅРѕРІРёС‚СЃСЏ РЅРµРґРµР№СЃС‚РІРёС‚РµР»СЊРЅС‹Рј.
        code = create_email_code(connection, user_id)

        connection.commit()

    except HTTPException:
        connection.rollback()
        raise

    except sqlite3.IntegrityError:
        connection.rollback()
        raise HTTPException(
            status_code=409,
            detail="РќРµ СѓРґР°Р»РѕСЃСЊ СЃРѕР·РґР°С‚СЊ Р°РєРєР°СѓРЅС‚. Р’РѕР·РјРѕР¶РЅРѕ, РїРѕС‡С‚Р° СѓР¶Рµ Р·Р°РЅСЏС‚Р°."
        )

    finally:
        connection.close()

    email_sent = send_verification_email(email, code)

    result = {
        "success": True,
        "message": (
            "РљРѕРґ РїРѕРґС‚РІРµСЂР¶РґРµРЅРёСЏ РѕС‚РїСЂР°РІР»РµРЅ РЅР° РІР°С€Сѓ РїРѕС‡С‚Сѓ."
            if email_sent
            else "РђРєРєР°СѓРЅС‚ СЃРѕС…СЂР°РЅС‘РЅ. РџРёСЃСЊРјРѕ РЅРµ РѕС‚РїСЂР°РІР»РµРЅРѕ. РџРѕРїСЂРѕР±СѓР№С‚Рµ Р·Р°РїСЂРѕСЃРёС‚СЊ РєРѕРґ РїРѕРІС‚РѕСЂРЅРѕ."
        ),
        "email": email,
        "email_sent": email_sent,
    }

    if not email_sent and ALLOW_DEV_VERIFICATION:
        result["dev_code"] = code

    return result


# ==================================================
# РџРћР’РўРћР РќРђРЇ РћРўРџР РђР’РљРђ РљРћР”Рђ
# ==================================================

@app.post("/auth/resend-code")
def resend_verification_code(data: ResendCodeRequest):
    email = normalize_email(data.email)
    validate_email(email)

    connection = get_connection()

    try:
        user = connection.execute("""
            SELECT id, is_verified
            FROM users
            WHERE LOWER(email) = ?
        """, (email,)).fetchone()

        if not user:
            raise HTTPException(
                status_code=404,
                detail="РџРѕР»СЊР·РѕРІР°С‚РµР»СЊ РЅРµ РЅР°Р№РґРµРЅ"
            )

        if user["is_verified"]:
            raise HTTPException(
                status_code=400,
                detail="Р­Р»РµРєС‚СЂРѕРЅРЅР°СЏ РїРѕС‡С‚Р° СѓР¶Рµ РїРѕРґС‚РІРµСЂР¶РґРµРЅР°"
            )

        code = create_email_code(connection, user["id"])
        connection.commit()

    finally:
        connection.close()

    email_sent = send_verification_email(email, code)

    result = {
        "success": email_sent,
        "email_sent": email_sent,
        "message": (
            "РќРѕРІС‹Р№ РєРѕРґ РѕС‚РїСЂР°РІР»РµРЅ"
            if email_sent
            else "РќРµ СѓРґР°Р»РѕСЃСЊ РѕС‚РїСЂР°РІРёС‚СЊ РїРёСЃСЊРјРѕ. РџСЂРѕРІРµСЂСЊС‚Рµ SMTP."
        )
    }

    if not email_sent and ALLOW_DEV_VERIFICATION:
        result["dev_code"] = code

    return result


# ==================================================
# РџРћР”РўР’Р•Р Р–Р”Р•РќРР• РџРћР§РўР«
# ==================================================

@app.post("/auth/verify-email")
def verify_email(
    data: VerifyEmailRequest,
    request: Request
):
    email = normalize_email(data.email)

    validate_email(email)

    if not data.code.isdigit():
        raise HTTPException(
            status_code=400,
            detail="РљРѕРґ РґРѕР»Р¶РµРЅ СЃРѕСЃС‚РѕСЏС‚СЊ РёР· С€РµСЃС‚Рё С†РёС„СЂ"
        )

    connection = get_connection()

    try:
        user = connection.execute("""
            SELECT id, is_verified
            FROM users
            WHERE LOWER(email) = ?
        """, (email,)).fetchone()

        if not user:
            raise HTTPException(
                status_code=404,
                detail="РџРѕР»СЊР·РѕРІР°С‚РµР»СЊ РЅРµ РЅР°Р№РґРµРЅ"
            )

        if user["is_verified"]:
            raise HTTPException(
                status_code=400,
                detail="РџРѕС‡С‚Р° СѓР¶Рµ РїРѕРґС‚РІРµСЂР¶РґРµРЅР°"
            )

        record = connection.execute("""
            SELECT id, code_hash, expires_at
            FROM email_codes
            WHERE user_id = ?
              AND used_at IS NULL
            ORDER BY id DESC
            LIMIT 1
        """, (user["id"],)).fetchone()

        if not record:
            raise HTTPException(
                status_code=400,
                detail="РљРѕРґ РЅРµ РЅР°Р№РґРµРЅ. Р—Р°РїСЂРѕСЃРёС‚Рµ РЅРѕРІС‹Р№."
            )

        if datetime.fromisoformat(record["expires_at"]) < datetime.utcnow():
            raise HTTPException(
                status_code=400,
                detail="РЎСЂРѕРє РґРµР№СЃС‚РІРёСЏ РєРѕРґР° РёСЃС‚С‘Рє. Р—Р°РїСЂРѕСЃРёС‚Рµ РЅРѕРІС‹Р№."
            )

        expected_hash = hash_email_code(data.code)

        if not hmac.compare_digest(
            expected_hash,
            record["code_hash"]
        ):
            raise HTTPException(
                status_code=400,
                detail="РќРµРІРµСЂРЅС‹Р№ РєРѕРґ РїРѕРґС‚РІРµСЂР¶РґРµРЅРёСЏ"
            )

        now = datetime.utcnow().isoformat(timespec="seconds")

        connection.execute("""
            UPDATE email_codes
            SET used_at = ?
            WHERE id = ?
        """, (now, record["id"]))

        connection.execute("""
            UPDATE users
            SET is_verified = 1
            WHERE id = ?
        """, (user["id"],))

        connection.commit()

        request.session.clear()
        request.session["user_id"] = user["id"]

        return {
            "success": True,
            "message": "РџРѕС‡С‚Р° СѓСЃРїРµС€РЅРѕ РїРѕРґС‚РІРµСЂР¶РґРµРЅР°. Р’С‹ РІРѕС€Р»Рё РІ Р°РєРєР°СѓРЅС‚."
        }

    except HTTPException:
        connection.rollback()
        raise

    finally:
        connection.close()


# ==================================================
# Р’РҐРћР”
# ==================================================

@app.post("/auth/login")
def login(data: LoginRequest, request: Request):
    email = normalize_email(data.email)
    validate_email(email)

    connection = get_connection()

    try:
        user = connection.execute("""
            SELECT
                id,
                email,
                password_hash,
                first_name,
                is_verified
            FROM users
            WHERE LOWER(email) = ?
        """, (email,)).fetchone()

        if not user or not verify_password(
            data.password,
            user["password_hash"]
        ):
            raise HTTPException(
                status_code=401,
                detail="РќРµРІРµСЂРЅР°СЏ РїРѕС‡С‚Р° РёР»Рё РїР°СЂРѕР»СЊ"
            )

        if not user["is_verified"]:
            raise HTTPException(
                status_code=403,
                detail="РЎРЅР°С‡Р°Р»Р° РїРѕРґС‚РІРµСЂРґРёС‚Рµ СЌР»РµРєС‚СЂРѕРЅРЅСѓСЋ РїРѕС‡С‚Сѓ"
            )

        request.session.clear()
        request.session["user_id"] = user["id"]

        return {
            "success": True,
            "message": "Р’С‹ СѓСЃРїРµС€РЅРѕ РІРѕС€Р»Рё",
            "user": {
                "id": user["id"],
                "email": user["email"],
                "first_name": user["first_name"],
            }
        }

    finally:
        connection.close()


# ==================================================
# Р’Р«РҐРћР”
# ==================================================

@app.post("/auth/logout")
def logout(request: Request):
    request.session.clear()

    return {
        "success": True,
        "message": "Р’С‹ РІС‹С€Р»Рё РёР· Р°РєРєР°СѓРЅС‚Р°"
    }


# ==================================================
# РўР•РљРЈР©РР™ РџРћР›Р¬Р—РћР’РђРўР•Р›Р¬
# ==================================================

@app.get("/auth/me")
def auth_me(request: Request):
    user = get_current_user(request)

    if not user:
        return {
            "authenticated": False,
            "user": None
        }

    return {
        "authenticated": True,
        "user": user
    }


# ==================================================
# РџР РћР¤РР›Р¬ РџРћР›Р¬Р—РћР’РђРўР•Р›РЇ
# ==================================================

@app.get("/profile-data")
def get_profile_data(request: Request):
    user = require_user(request)

    connection = get_connection()

    try:
        professions = connection.execute("""
            SELECT p.id, p.name
            FROM user_professions up
            JOIN professions p
                ON p.id = up.profession_id
            WHERE up.user_id = ?
            ORDER BY p.name
        """, (user["id"],)).fetchall()

        skills = connection.execute("""
            SELECT s.id, s.name
            FROM user_skills us
            JOIN skills s
                ON s.id = us.skill_id
            WHERE us.user_id = ?
            ORDER BY s.name
        """, (user["id"],)).fetchall()

        return {
            "user": user,
            "professions": [
                {"id": row["id"], "name": row["name"]}
                for row in professions
            ],
            "skills": [
                {"id": row["id"], "name": row["name"]}
                for row in skills
            ]
        }

    finally:
        connection.close()


def resolve_catalog_id(connection, table, value):
    """
    РџРѕР»СѓС‡Р°РµС‚ ID РґРѕР»Р¶РЅРѕСЃС‚Рё РёР»Рё РЅР°РІС‹РєР°.
    РџСЂРёРЅРёРјР°РµС‚ РєР°Рє С‡РёСЃР»РѕРІРѕР№ ID, С‚Р°Рє Рё РЅР°Р·РІР°РЅРёРµ.
    """

    value = str(value).strip()

    if not value:
        return None

    if value.isdigit():
        row = connection.execute(
            f"SELECT id FROM {table} WHERE id = ?",
            (int(value),)
        ).fetchone()

        if row:
            return row["id"]

    row = connection.execute(
        f"SELECT id FROM {table} WHERE LOWER(name) = LOWER(?)",
        (value,)
    ).fetchone()

    if row:
        return row["id"]

    connection.execute(
        f"INSERT OR IGNORE INTO {table} (name) VALUES (?)",
        (value,)
    )

    row = connection.execute(
        f"SELECT id FROM {table} WHERE LOWER(name) = LOWER(?)",
        (value,)
    ).fetchone()

    return row["id"] if row else None


@app.put("/profile-data")
def update_profile_data(
    data: ProfileRequest,
    request: Request
):
    user = require_user(request)

    connection = get_connection()

    try:
        connection.execute("""
            UPDATE users
            SET
                first_name = ?,
                last_name = ?,
                work_format = ?
            WHERE id = ?
        """, (
            data.first_name.strip(),
            data.last_name.strip(),
            data.work_format.strip(),
            user["id"]
        ))

        # РћР±РЅРѕРІР»РµРЅРёРµ Р¶РµР»Р°РµРјС‹С… РґРѕР»Р¶РЅРѕСЃС‚РµР№.
        connection.execute("""
            DELETE FROM user_professions
            WHERE user_id = ?
        """, (user["id"],))

        for profession in data.professions:
            profession_id = resolve_catalog_id(
                connection,
                "professions",
                profession
            )

            if profession_id:
                connection.execute("""
                    INSERT OR IGNORE INTO user_professions (
                        user_id,
                        profession_id
                    )
                    VALUES (?, ?)
                """, (
                    user["id"],
                    profession_id
                ))

        # РћР±РЅРѕРІР»РµРЅРёРµ РЅР°РІС‹РєРѕРІ.
        connection.execute("""
            DELETE FROM user_skills
            WHERE user_id = ?
        """, (user["id"],))

        for skill in data.skills:
            skill_id = resolve_catalog_id(
                connection,
                "skills",
                skill
            )

            if skill_id:
                connection.execute("""
                    INSERT OR IGNORE INTO user_skills (
                        user_id,
                        skill_id
                    )
                    VALUES (?, ?)
                """, (
                    user["id"],
                    skill_id
                ))

        connection.commit()

        return {
            "success": True,
            "message": "РџСЂРѕС„РёР»СЊ СѓСЃРїРµС€РЅРѕ СЃРѕС…СЂР°РЅС‘РЅ"
        }

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


# ==================================================
# РР—Р‘Р РђРќРќРћР• РџРћР›Р¬Р—РћР’РђРўР•Р›РЇ
# ==================================================

@app.get("/favorites-data")
def get_favorites_data(request: Request):
    user = require_user(request)

    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT
                v.id,
                v.title,
                v.company_id,
                c.name AS company,
                v.salary_from,
                v.salary_to,
                v.currency,
                v.work_format,
                v.source,
                v.source_url,
                v.published_at,
                sv.saved_at
            FROM saved_vacancies sv
            JOIN vacancies v
                ON v.id = sv.vacancy_id
            JOIN companies c
                ON c.id = v.company_id
            WHERE sv.user_id = ?
            ORDER BY sv.saved_at DESC
        """, (user["id"],)).fetchall()

        return {
            "total": len(rows),
            "items": [dict(row) for row in rows]
        }

    finally:
        connection.close()


@app.post("/favorites-data")
def add_favorite(
    data: FavoriteRequest,
    request: Request
):
    user = require_user(request)

    connection = get_connection()

    try:
        vacancy = connection.execute("""
            SELECT id
            FROM vacancies
            WHERE id = ?
        """, (data.vacancy_id,)).fetchone()

        if not vacancy:
            raise HTTPException(
                status_code=404,
                detail="Р’Р°РєР°РЅСЃРёСЏ РЅРµ РЅР°Р№РґРµРЅР°"
            )

        connection.execute("""
            INSERT OR IGNORE INTO saved_vacancies (
                user_id,
                vacancy_id
            )
            VALUES (?, ?)
        """, (
            user["id"],
            data.vacancy_id
        ))

        connection.commit()

        return {
            "success": True,
            "message": "Р’Р°РєР°РЅСЃРёСЏ РґРѕР±Р°РІР»РµРЅР° РІ РёР·Р±СЂР°РЅРЅРѕРµ"
        }

    finally:
        connection.close()


@app.delete("/favorites-data/{vacancy_id}")
def delete_favorite(
    vacancy_id: int,
    request: Request
):
    user = require_user(request)

    connection = get_connection()

    try:
        connection.execute("""
            DELETE FROM saved_vacancies
            WHERE user_id = ?
              AND vacancy_id = ?
        """, (
            user["id"],
            vacancy_id
        ))

        connection.commit()

        return {
            "success": True,
            "message": "Р’Р°РєР°РЅСЃРёСЏ СѓРґР°Р»РµРЅР° РёР· РёР·Р±СЂР°РЅРЅРѕРіРѕ"
        }

    finally:
        connection.close()


# ==================================================
# Р—РђР“Р РЈР—РљРђ Р’РђРљРђРќРЎРР™
# ==================================================

def load_rows():
    connection = get_connection()

    try:
        vacancies = connection.execute("""
            SELECT
                v.id,
                v.title,
                v.company_id,
                c.name AS company,
                v.salary_from,
                v.salary_to,
                v.currency,
                v.work_format,
                v.source,
                v.source_url,
                v.published_at
            FROM vacancies v
            JOIN companies c ON c.id = v.company_id
            WHERE v.is_active = 1
            ORDER BY v.id DESC
        """).fetchall()

        if not vacancies:
            return []

        vacancy_ids = [vacancy["id"] for vacancy in vacancies]
        placeholders = ",".join("?" for _ in vacancy_ids)

        skills_rows = connection.execute(f"""
            SELECT
                vs.vacancy_id,
                s.id AS skill_id,
                s.name AS skill
            FROM vacancy_skills vs
            JOIN skills s ON s.id = vs.skill_id
            WHERE vs.vacancy_id IN ({placeholders})
            ORDER BY s.name
        """, vacancy_ids).fetchall()

        skills_by_vacancy = {}

        for row in skills_rows:
            skills_by_vacancy.setdefault(
                row["vacancy_id"], []
            ).append({
                "id": row["skill_id"],
                "name": row["skill"],
            })

        result = []

        for vacancy in vacancies:
            salary_from = vacancy["salary_from"]
            salary_to = vacancy["salary_to"]
            currency = vacancy["currency"] or ""

            salary_parts = []

            if salary_from is not None:
                salary_parts.append(f"РѕС‚ {salary_from:g}")

            if salary_to is not None:
                salary_parts.append(f"РґРѕ {salary_to:g}")

            salary_raw = " ".join(salary_parts)

            if currency and salary_raw:
                salary_raw += f" {currency}"

            result.append({
                "id": vacancy["id"],
                "title": vacancy["title"],
                "company_id": vacancy["company_id"],
                "company": vacancy["company"],
                "salary_from": salary_from,
                "salary_to": salary_to,
                "salary_raw": salary_raw or "Р—Р°СЂРїР»Р°С‚Р° РЅРµ СѓРєР°Р·Р°РЅР°",
                "currency": currency,
                "work_format": vacancy["work_format"] or "",
                "source": vacancy["source"] or "",
                "link": vacancy["source_url"] or "",
                "skills": skills_by_vacancy.get(vacancy["id"], []),
                "published_at": vacancy["published_at"] or "",
            })

        return result

    finally:
        connection.close()


# ==================================================
# РЎРџРРЎРћРљ РќРђР’Р«РљРћР’
# ==================================================

@app.get("/skills")
def list_skills(
    q: Optional[str] = Query(None, description="РџРѕРёСЃРє РЅР°РІС‹РєР°"),
    limit: int = Query(500, ge=1, le=1000),
):
    connection = get_connection()

    try:
        if q:
            rows = connection.execute("""
                SELECT id, name
                FROM skills
                WHERE name LIKE ?
                ORDER BY name
                LIMIT ?
            """, (f"%{q.strip()}%", limit)).fetchall()
        else:
            rows = connection.execute("""
                SELECT id, name
                FROM skills
                ORDER BY name
                LIMIT ?
            """, (limit,)).fetchall()

        return {
            "total": len(rows),
            "items": [
                {"id": row["id"], "name": row["name"]}
                for row in rows
            ],
        }

    finally:
        connection.close()


# ==================================================
# Р’РђР РРђРќРўР« Р”Р›РЇ РџРћР”Р‘РћР Рђ Р’РђРљРђРќРЎРР™
# ==================================================

@app.get("/matching/options")
def matching_options():
    connection = get_connection()

    try:
        professions = connection.execute("""
            SELECT DISTINCT title
            FROM vacancies
            WHERE is_active = 1
              AND title IS NOT NULL
              AND TRIM(title) != ''
            ORDER BY title
        """).fetchall()

        skills = connection.execute("""
            SELECT id, name
            FROM skills
            ORDER BY name
        """).fetchall()

        return {
            "professions": [row["title"] for row in professions],
            "skills": [
                {"id": row["id"], "name": row["name"]}
                for row in skills
            ],
        }

    finally:
        connection.close()


# ==================================================
# РЎРџРРЎРћРљ Р’РђРљРђРќРЎРР™
# ==================================================

@app.get("/vacancies")
def list_vacancies(
    q: Optional[str] = Query(None, description="РџРѕРёСЃРє РїРѕ РЅР°Р·РІР°РЅРёСЋ"),
    company: Optional[str] = Query(None, description="Р¤РёР»СЊС‚СЂ РїРѕ РєРѕРјРїР°РЅРёРё"),
    salary_from: Optional[int] = Query(
        None, description="РњРёРЅРёРјР°Р»СЊРЅР°СЏ Р·Р°СЂРїР»Р°С‚Р°"
    ),
    limit: int = Query(500, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    items = load_rows()

    if q:
        needle = q.strip().lower()
        items = [
            item for item in items
            if needle in item["title"].lower()
            or needle in item["company"].lower()
        ]

    if company:
        needle = company.strip().lower()
        items = [
            item for item in items
            if needle in item["company"].lower()
        ]

    if salary_from is not None:
        items = [
            item for item in items
            if (
                item["salary_from"] is not None
                and item["salary_from"] >= salary_from
            ) or (
                item["salary_from"] is None
                and item["salary_to"] is not None
                and item["salary_to"] >= salary_from
            )
        ]

    total = len(items)

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": items[offset:offset + limit],
    }


@app.get("/vacancies/{vacancy_id}")
def get_vacancy(vacancy_id: int):
    for vacancy in load_rows():
        if vacancy["id"] == vacancy_id:
            return vacancy

    raise HTTPException(
        status_code=404,
        detail="Р’Р°РєР°РЅСЃРёСЏ РЅРµ РЅР°Р№РґРµРЅР°",
    )


# ==================================================
# РљРћРњРџРђРќРР
# ==================================================

@app.get("/companies-data")
def list_companies():
    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT
                c.id,
                c.name,
                c.website,
                c.description,
                COUNT(v.id) AS vacancies_count
            FROM companies c
            LEFT JOIN vacancies v
                ON v.company_id = c.id
                AND v.is_active = 1
            GROUP BY c.id, c.name, c.website, c.description
            ORDER BY c.name
        """).fetchall()

        return {
            "total": len(rows),
            "items": [dict(row) for row in rows],
        }

    finally:
        connection.close()


@app.get("/top-companies-data")
def top_companies():
    connection = get_connection()

    try:
        rows = connection.execute("""
            SELECT
                c.id,
                c.name,
                c.website,
                c.description,
                COUNT(v.id) AS vacancies_count
            FROM companies c
            JOIN vacancies v ON v.company_id = c.id
            WHERE v.is_active = 1
            GROUP BY c.id, c.name, c.website, c.description
            ORDER BY vacancies_count DESC, c.name
            LIMIT 20
        """).fetchall()

        return {
            "total": len(rows),
            "items": [dict(row) for row in rows],
        }

    finally:
        connection.close()


# ==================================================
# РЎРўРђРўРРЎРўРРљРђ
# ==================================================

@app.get("/stats/salary")
def salary_stats():
    rows = [
        vacancy for vacancy in load_rows()
        if vacancy["salary_from"] is not None
        or vacancy["salary_to"] is not None
    ]

    if not rows:
        return {
            "message": "Р’ Р±Р°Р·Рµ РЅРµС‚ РІР°РєР°РЅСЃРёР№ СЃ СѓРєР°Р·Р°РЅРЅРѕР№ Р·Р°СЂРїР»Р°С‚РѕР№"
        }

    froms = [
        row["salary_from"]
        for row in rows
        if row["salary_from"] is not None
    ]

    tos = [
        row["salary_to"]
        for row in rows
        if row["salary_to"] is not None
    ]

    return {
        "vacancies_with_salary": len(rows),
        "avg_from": round(sum(froms) / len(froms)) if froms else None,
        "avg_to": round(sum(tos) / len(tos)) if tos else None,
        "min_from": min(froms) if froms else None,
        "max_to": max(tos) if tos else None,
    }


@app.get("/stats/overview")
def overview_stats():
    connection = get_connection()

    try:
        vacancies_count = connection.execute("""
            SELECT COUNT(*)
            FROM vacancies
            WHERE is_active = 1
        """).fetchone()[0]

        companies_count = connection.execute("""
            SELECT COUNT(DISTINCT company_id)
            FROM vacancies
            WHERE is_active = 1
        """).fetchone()[0]

        skills_count = connection.execute("""
            SELECT COUNT(*)
            FROM skills
        """).fetchone()[0]

        return {
            "vacancies": vacancies_count,
            "companies": companies_count,
            "skills": skills_count,
        }

    finally:
        connection.close()
