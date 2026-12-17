import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .config import DEMO_EMAIL, DEMO_PASSWORD, SECURE_COOKIES
from .db import engine, one, q

router = APIRouter(prefix="/auth")
COOKIE = "tallyvro_session"
SESSION_SECONDS = 8 * 3600
hasher = PasswordHasher()
dummy_hash = hasher.hash(secrets.token_urlsafe())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class User(BaseModel):
    id: int
    email: str


def bootstrap_user():
    if not DEMO_PASSWORD:
        return None
    if len(DEMO_PASSWORD) < 12:
        raise ValueError("TALLYVRO_DEMO_PASSWORD must be at least 12 characters")
    with engine.begin() as conn:
        q(conn, """INSERT INTO users(email,password_hash) VALUES(:email,:password)
                   ON CONFLICT(email) DO NOTHING""", email=DEMO_EMAIL, password=hasher.hash(DEMO_PASSWORD))
        return one(conn, "SELECT id,email FROM users WHERE email=:email", email=DEMO_EMAIL)


def current_user(request: Request):
    token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 128:
        raise HTTPException(401, "Sign in to continue.")
    with engine.connect() as conn:
        user = one(conn, """SELECT u.id,u.email FROM sessions s JOIN users u ON u.id=s.user_id
                            WHERE s.token_hash=:hash AND s.expires_at>now()""", hash=digest(token))
    if user is None:
        raise HTTPException(401, "Your session has expired.")
    return user


def require_merchant(conn, merchant_id: int, user_id: int):
    merchant = one(conn, "SELECT id,ref,name,source_label FROM merchants WHERE id=:id AND owner_id=:owner",
                   id=merchant_id, owner=user_id)
    if merchant is None:
        raise HTTPException(404, "Merchant not found.")
    return merchant


@router.post("/login", response_model=User)
def login(body: Login, request: Request, response: Response):
    email = body.email.strip().lower()
    ip = request.client.host if request.client else "unknown"
    with engine.begin() as conn:
        attempts = q(conn, """INSERT INTO login_limits(bucket) VALUES(:bucket)
            ON CONFLICT(bucket) DO UPDATE SET
              attempts=CASE WHEN login_limits.window_start < now()-interval '10 minutes'
                            THEN 1 ELSE LEAST(login_limits.attempts+1,100) END,
              window_start=CASE WHEN login_limits.window_start < now()-interval '10 minutes'
                                THEN now() ELSE login_limits.window_start END
            RETURNING attempts""", bucket=digest(ip)).scalar_one()
        user = one(conn, "SELECT * FROM users WHERE email=:email", email=email)
    if attempts > 12:
        raise HTTPException(429, "Too many sign-in attempts. Try again in 10 minutes.",
                            headers={"Retry-After": "600"})
    try:
        verified = hasher.verify(user["password_hash"] if user else dummy_hash, body.password)
    except VerificationError:
        verified = False
    if not verified or user is None:
        raise HTTPException(401, "Email or password is incorrect.")
    token = secrets.token_urlsafe(32)
    with engine.begin() as conn:
        old = request.cookies.get(COOKIE)
        if old and len(old) <= 128:
            q(conn, "DELETE FROM sessions WHERE token_hash=:hash", hash=digest(old))
        q(conn, "DELETE FROM sessions WHERE expires_at<=now()")
        q(conn, """INSERT INTO sessions(token_hash,user_id,expires_at)
                   VALUES(:hash,:user,now()+:seconds*interval '1 second')""",
          hash=digest(token), user=user["id"], seconds=SESSION_SECONDS)
    response.set_cookie(COOKIE, token, httponly=True, secure=SECURE_COOKIES, samesite="strict",
                        max_age=SESSION_SECONDS)
    return user


@router.get("/me", response_model=User)
def me(user=Depends(current_user)):
    return user


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token and len(token) <= 128:
        with engine.begin() as conn:
            q(conn, "DELETE FROM sessions WHERE token_hash=:hash", hash=digest(token))
    response.delete_cookie(COOKIE, secure=SECURE_COOKIES, httponly=True, samesite="strict")
    return {"signed_out": True}
