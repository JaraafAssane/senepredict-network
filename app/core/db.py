"""Accès SQLite : connexion, requêtes utilitaires, schéma et migrations légères."""
import sqlite3
from datetime import datetime
from .config import DB

SCHEMA = """
create table if not exists users(id integer primary key, username text unique, pw text, role text);
create table if not exists sessions(token text primary key, user_id integer, created real);
create table if not exists imports(id integer primary key, filename text, sha text unique, user text, at text, mapping text, report text);
create table if not exists measures(id integer primary key, import_id integer, ts text, day text, lon real, lat real, zone text, operator text, tech text, rsrp real, snr real, dl real, ul real, cell_id text, cell_changed integer, pollution real, band text, speed real);
create index if not exists ix_m on measures(operator, day);
create table if not exists audit(id integer primary key, at text, user text, action text, detail text);
create table if not exists settings(k text primary key, v text);
create table if not exists models(id integer primary key, target text, kind text, algo text, horizon text, trained_at text, version integer, status text, n_rows integer, period text, metrics text, path text, user text, horizon_s integer, active integer, batch text);
"""
MIGRATIONS = {"measures": [("cell_id", "text"), ("cell_changed", "integer"), ("pollution", "real"), ("band", "text"), ("speed", "real")],
              "models": [("horizon_s", "integer"), ("active", "integer"), ("batch", "text")]}
def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c
def q(sql, a=()):
    with db() as c: return [dict(r) for r in c.execute(sql, a).fetchall()]
def ex(sql, a=()):
    with db() as c: return c.execute(sql, a).lastrowid
def now(): return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
def log(user, action, detail=""): ex("insert into audit(at,user,action,detail) values(?,?,?,?)", (now(), user, action, detail))
def init():
    with db() as c: c.executescript(SCHEMA)
    for table, cols in MIGRATIONS.items():
        have = {r["name"] for r in q(f"pragma table_info({table})")}
        for col, typ in cols:
            if col not in have: ex(f"alter table {table} add column {col} {typ}")
