"""Réinitialise (ou crée) un compte admin sans supprimer les données.
Usage, depuis le dossier senepredict : python reset_password.py [identifiant]"""
import sys
from getpass import getpass

from app.core import db
from app.core.security import hash_pw

db.init()
name = sys.argv[1] if len(sys.argv) > 1 else "admin"
pw = getpass(f"Nouveau mot de passe pour '{name}' (saisie masquée) : ")
if len(pw) < 8 or pw != getpass("Confirmer : "):
    sys.exit("Échec : 8 caractères minimum et deux saisies identiques.")

found = db.q("select id from users where username=?", (name,))
if found:
    db.ex("update users set pw=? where id=?", (hash_pw(pw), found[0]["id"]))
    db.ex("delete from sessions where user_id=?", (found[0]["id"],))
else:
    db.ex("insert into users(username,pw,role) values(?,?,'admin')", (name, hash_pw(pw)))
print(f"OK : mot de passe de '{name}' enregistré dans {db.DB}")