# -*- coding: utf-8 -*-
"""Figuren-Bibliothek: Figur einmal anlegen (Name, Referenzbild, Beschreibung, Stimme) und überall wiederverwenden."""
import json, re, shutil, time, uuid
from pathlib import Path
import studio_core as sc

DIR = sc.STUDIO / "figuren"; DIR.mkdir(parents=True, exist_ok=True)
FILE = DIR / "figuren.json"

def load():
    try: return json.load(open(FILE, encoding="utf-8"))
    except Exception: return []

def save_all(lst):
    json.dump(lst, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def get(fid_or_name):
    if not fid_or_name: return None
    k = str(fid_or_name).strip().lower()
    return next((f for f in load() if f["id"] == fid_or_name or f["name"].lower() == k), None)

def upsert(d, image_path=None):
    lst = load()
    f = next((x for x in lst if x["id"] == d.get("id")), None)
    if not f:
        f = {"id": uuid.uuid4().hex[:8], "created": time.time()}; lst.append(f)
    for k in ("name", "prompt", "voice", "notiz"):
        if k in d: f[k] = (d[k] or "").strip()
    if image_path:
        dst = DIR / f"{f['id']}{Path(image_path).suffix.lower() or '.png'}"
        shutil.copy(image_path, dst); f["bild"] = str(dst)
    save_all(lst); return f

def delete(fid):
    lst = [f for f in load() if f["id"] != fid]; save_all(lst)

def seed_defaults():
    """Uwe & Horst als Start-Figuren"""
    if load(): return
    still = sc.PUPPET_STILL
    upsert({"name": "Uwe", "prompt": "a brown shaggy felt puppet with big round eyes and a wide mouth", "voice": "d8942d6f",
            "notiz": "linke Puppe"})
    upsert({"name": "Horst", "prompt": "a pink shaggy felt puppet with small dark eyes and a wide mouth", "voice": "c63b616f",
            "notiz": "rechte Puppe"})
    if still.exists():
        for f in load():
            upsert({"id": f["id"]}, str(still))

def text_for(names):
    fs = [get(n) for n in (names or [])]
    return "; ".join(f"{f['name']}: {f.get('prompt','')}" for f in fs if f)
