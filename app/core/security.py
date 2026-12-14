"""Sécurité : hachage des mots de passe, sessions serveur, rôles."""
import hashlib, hmac, os, secrets, time
from fastapi import Depends, HTTPException, Request
from .config import SESSION_H
from .db import ex, q

def hash_pw(p, salt=None):
    salt = salt or secrets.token_bytes(16)
    return salt.hex() + "$" + hashlib.scrypt(p.encode(), salt=salt, n=2**14, r=8, p=1).hex()
def check_pw(p, h):
    s, k = h.split("$"); return hmac.compare_digest(hash_pw(p, bytes.fromhex(s)).split("$")[1], k)
def ensure_admin():
    if q("select 1 from users where role='admin'"): return
    pw = os.environ.get("SENEPREDICT_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
    ex("insert into users(username,pw,role) values(?,?,?)", (os.environ.get("SENEPREDICT_ADMIN_USER", "admin"), hash_pw(pw), "admin"))
    if not os.environ.get("SENEPREDICT_ADMIN_PASSWORD"): print(f"[SenePredict] Mot de passe admin généré (affiché une seule fois) : {pw}")
def user(request: Request):
    r = q("select u.id,u.username,u.role from sessions s join users u on u.id=s.user_id where s.token=? and s.created>?",
          (request.cookies.get("sp_session"), time.time() - SESSION_H * 3600))
    if not r: raise HTTPException(401, "Session absente ou expirée : reconnectez-vous.")
    return r[0]
def admin(u=Depends(user)):
    if u["role"] != "admin": raise HTTPException(403, "Action réservée aux administrateurs.")
    return u
