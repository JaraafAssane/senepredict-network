"""Authentification, sessions et gestion des utilisateurs."""
import secrets, time
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, File, Form
router = APIRouter()
from ..core.config import COOKIE_SECURE, SESSION_H
from ..core.db import ex, log, q
from ..core.security import admin, check_pw, hash_pw, user

class Login(BaseModel): username: str; password: str
class NewUser(BaseModel): username: str; password: str; role: str

@router.post("/api/login")
def login(b: Login, resp: Response):
    r = q("select * from users where username=?", (b.username,))
    if not r or not check_pw(b.password, r[0]["pw"]):
        log(b.username, "connexion_refusee"); raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    t = secrets.token_urlsafe(32); ex("insert into sessions values(?,?,?)", (t, r[0]["id"], time.time()))
    resp.set_cookie("sp_session", t, httponly=True, samesite="lax", secure=COOKIE_SECURE, max_age=SESSION_H * 3600)
    log(b.username, "connexion"); return {"username": b.username, "role": r[0]["role"]}
@router.post("/api/logout")
def logout(request: Request, resp: Response, u=Depends(user)):
    ex("delete from sessions where token=?", (request.cookies.get("sp_session"),)); resp.delete_cookie("sp_session"); log(u["username"], "deconnexion"); return {"ok": True}
@router.get("/api/me")
def me(u=Depends(user)): return u
@router.get("/api/users")
def users(u=Depends(admin)): return q("select id,username,role from users order by id")
@router.post("/api/users")
def new_user(b: NewUser, u=Depends(admin)):
    if b.role not in ("admin", "analyste"): raise HTTPException(400, "Rôle invalide (admin ou analyste).")
    if len(b.password) < 8 or not b.username.strip(): raise HTTPException(400, "Identifiant requis et mot de passe d'au moins 8 caractères.")
    if q("select 1 from users where username=?", (b.username,)): raise HTTPException(409, "Cet identifiant existe déjà.")
    ex("insert into users(username,pw,role) values(?,?,?)", (b.username.strip(), hash_pw(b.password), b.role)); log(u["username"], "creation_utilisateur", b.username); return {"ok": True}
