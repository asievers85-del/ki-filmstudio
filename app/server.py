# -*- coding: utf-8 -*-
"""KI-Filmstudio 2: lokale Weboberfläche + Agenten-API (nur 127.0.0.1) mit Auftragswarteschlange."""
import base64, json, mimetypes, os, re, sys, threading, time, traceback, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import studio_core as sc
import studio_modes as sm

PORT = 7870
JOBS_FILE = sc.WORK / "jobs.json"
UPLOADS = sc.WORK / "uploads"
for d in (sc.WORK, UPLOADS, sc.OUT_DIR): d.mkdir(parents=True, exist_ok=True)
MODES = {"puppen": "Uwe & Horst", "kurzfilm": "Kurzfilm", "erklaer": "Erklärvideo", "bewegung": "Bewegung",
         "tiktok": "TikTok 60s", "bilder": "Bilder", "werkzeug": "Werkzeug"}
TOOL_FILES = ("bild", "endbild", "video", "audio_file", "stilbild", "datei")

lock = threading.Lock()
jobs = []
if JOBS_FILE.exists():
    try:
        jobs = json.load(open(JOBS_FILE, encoding="utf-8"))
        for j in jobs:
            if j["status"] == "läuft":   # wartende Aufträge bleiben in der Schlange
                j["status"] = "abgebrochen"; j["log"].append("Studio wurde neu gestartet")
    except Exception:
        jobs = []

def save():
    with lock:
        tmp = str(JOBS_FILE) + ".tmp"
        json.dump(jobs, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, JOBS_FILE)

def safe_name(s):
    s = re.sub(r"[^A-Za-z0-9ÄÖÜäöüß _-]", "", s or "").strip().replace(" ", "_")
    return s[:40] or "Video"

def save_upload(data_url, stem):
    if not data_url: return None
    if data_url.startswith("file:"): return data_url[5:]
    if not data_url.startswith("data:"): return data_url if os.path.exists(data_url) else None
    head, b64 = data_url.split(",", 1)
    ext = mimetypes.guess_extension(head[5:].split(";")[0]) or ".bin"
    ext = {".jpe": ".jpg", ".jpeg": ".jpg", ".qt": ".mov", ".mpga": ".mp3"}.get(ext, ext)
    p = UPLOADS / f"{stem}_{uuid.uuid4().hex[:6]}{ext}"
    p.write_bytes(base64.b64decode(b64))
    return str(p)

def strip_uploads(params):
    """große data:-URLs sofort als Datei speichern (nicht in jobs.json)"""
    def walk(o, key="x"):
        if isinstance(o, dict): return {k: walk(v, k) for k, v in o.items()}
        if isinstance(o, list): return [walk(v, key) for v in o]
        if isinstance(o, str) and o.startswith("data:") and len(o) > 200: return "file:" + save_upload(o, f"up_{key}")
        return o
    return walk(params)

# ---------- Zeitschätzung ----------
def estimate(mode, p):
    o = p.get("opts") or {}; fx = p.get("fx") or {}
    post = 0
    if int(o.get("rife") or 1) > 1 or o.get("upscale"): post += 150
    if (o.get("subs") or "aus") != "aus" or mode == "tiktok": post += 30
    if fx.get("sfx"): post += 120
    post += 25
    if mode == "puppen":
        n = len([l for l in p.get("lines") or [] if l.get("text")]) or int(p.get("n_zeilen") or 6)
        per = 75 if p.get("lipsync") == "latentsync" else (300 if p.get("quality") == "schnell" else 480)
        return 60 + n * (per + (150 if post > 100 else 0)) + post
    if mode == "tiktok":
        n = int(p.get("n_bilder") or 10)
        return (45 if not p.get("script") else 0) + n * (8 + 30 + 12) + post + 40
    if mode == "kurzfilm":
        sc_ = p.get("scenes") or [{}] * int(p.get("n_szenen") or 4)
        t = 0
        for s in sc_:
            t += 480 if s.get("lipsync") else (15 if s.get("animation") == "kenburns" else 470)
            t += 0 if s.get("image") else 30
        return 45 + t + post
    if mode == "erklaer":
        n = len(p.get("images") or []) or int(p.get("n_bilder") or 4)
        return 45 + n * (35 + (470 if p.get("animation") == "wan" else 12)) + post
    if mode == "bilder":
        return 30 + int(p.get("anzahl") or 4) * 32
    if mode == "bewegung":
        return 60 + float(p.get("max_seconds") or 10) * (160 if p.get("quality") == "schnell" else 250) + post
    if mode == "werkzeug":
        import studio_tools
        return studio_tools.estimate(p) + (post - 25 if studio_tools.TOOLS.get(p.get("aktion"), ("", "video"))[1] == "video" else 0)
    return 300

# ---------- Auftrag ausführen ----------
def run_job(j):
    def cb(line):
        if j.get("cancel"): raise sc.JobCancelled()
        with lock:
            j["log"].append(line); j["log"] = j["log"][-200:]
            if not re.search(r"(rendert|läuft)\.\.\. \d+ s", line): j["step"] = line; j["step_t"] = time.time()
        save()
    p = j["params"]; mode = j["mode"]
    if mode == "werkzeug":
        import studio_tools
        title = p.get("title") or studio_tools.TOOLS.get(p.get("aktion"), ("Werkzeug",))[0]
    else:
        title = p.get("title") or (p.get("idee") or MODES.get(mode, "Video"))[:40]
    name = f"{time.strftime('%Y-%m-%d_%H-%M')}_{safe_name(title)}"
    out = str(sc.OUT_DIR / f"{name}.mp4")
    jn = j["id"]; jd = sc.WORK / jn; jd.mkdir(parents=True, exist_ok=True)
    seed = int(p["seed"]) if str(p.get("seed", "")).strip().isdigit() else None
    o = p.get("opts") or {}
    opts = {"rife": int(o.get("rife") or 1), "upscale": bool(o.get("upscale")), "subs": o.get("subs") or "aus", "capcut": bool(o.get("capcut"))}
    import figuren
    script_text = ""
    if mode == "puppen":
        lines = [(l["side"], l["text"].strip()) for l in (p.get("lines") or []) if l.get("text", "").strip()]
        if not lines:
            import llm
            cb("Skript-Assistent schreibt den Dialog…")
            d = llm.dialog(p.get("idee") or title, n=int(p.get("n_zeilen") or 6), ton=p.get("ton") or "witzig")
            lines = [(l["side"], l["text"]) for l in d["lines"]]
            with lock: p["lines"] = d["lines"]
            cb("Dialog: " + " / ".join(t for _, t in lines)[:300])
        script_text = " ".join(t for _, t in lines)
        w, h = (480, 848) if p.get("quality") == "schnell" else (576, 1024)
        fl, fr = figuren.get("Uwe"), figuren.get("Horst")
        voices = {"left": p.get("voice_left") or (fl or {}).get("voice") or "d8942d6f",
                  "right": p.get("voice_right") or (fr or {}).get("voice") or "c63b616f"}
        sc.puppet_dialog(lines, voices, out, job_name=jn, seed=seed, width=w, height=h, progress=cb,
                         speed=float(p.get("speed") or 1.0), opts=opts, engine=p.get("lipsync") or "infinitetalk")
    elif mode == "tiktok":
        import studio_tiktok
        r = studio_tiktok.make(p, out, jn, seed=seed, progress=cb, opts=opts)
        script_text = r["text"]; title = r.get("titel") or title
    elif mode == "kurzfilm":
        scenes = []
        src = p.get("scenes") or []
        if not any((s.get("text") or s.get("image") or s.get("image_prompt")) for s in src):
            import llm
            cb("Skript-Assistent schreibt den Kurzfilm…")
            d = llm.kurzfilm(p.get("idee") or title, int(p.get("n_szenen") or 4))
            src = [{"text": s["text"], "image_prompt": s.get("bild", ""), "motion": s.get("bewegung", ""), "animation": p.get("animation") or "wan"}
                   for s in d["szenen"]]
            with lock: p["scenes"] = src
        for i, s in enumerate(src, 1):
            scenes.append({"image": save_upload(s.get("image"), f"{jn}_sz{i}"), "image_prompt": s.get("image_prompt", ""),
                           "text": s.get("text", ""), "voice": s.get("voice") or p.get("voice"), "motion": s.get("motion", ""),
                           "lipsync": bool(s.get("lipsync")), "animation": s.get("animation", "wan"), "seconds": s.get("seconds"),
                           "lipsync_engine": p.get("lipsync") or "infinitetalk"})
        script_text = " ".join(s["text"] for s in scenes)
        sm.short_film(scenes, out, aspect=p.get("aspect", "9:16"), job_name=jn, seed=seed, progress=cb, subtitles=False,
                      speed=float(p.get("speed") or 1.0), opts=opts, style=p.get("style"), figuren_names=p.get("figuren") or [])
    elif mode == "erklaer":
        import images
        imgs = [save_upload(d, f"{jn}_b{i}") for i, d in enumerate(p.get("images") or [], 1)]
        text = p.get("text") or ""
        if not text.strip():
            import llm
            cb("Skript-Assistent schreibt den Erklärtext…")
            d = llm.erklaer(p.get("idee") or title, int(p.get("n_bilder") or max(3, len(imgs)) or 4))
            text = "\n\n".join(a["text"] for a in d["absaetze"]); prompts = [a.get("bild", "") for a in d["absaetze"]]
            with lock: p["text"] = text
        else:
            paras = [x for x in text.split("\n\n") if x.strip()]
            bp = [x for x in (p.get("bild_prompts") or []) if str(x).strip()]
            prompts = [bp[i] if i < len(bp) else paras[i] for i in range(len(paras))]
        if not imgs:
            figs = [figuren.get(x) for x in (p.get("figuren") or [])]; figs = [f for f in figs if f]
            for i, pr in enumerate(prompts, 1):
                cb(f"Bild {i}/{len(prompts)} wird gemalt")
                dst = jd / f"bild_{i:02d}.png"
                images.gen_image(pr, dst, p.get("style") or "Comic", p.get("aspect", "16:9"), (seed or 1000) + i,
                                 figs[(i - 1) % len(figs)] if figs else None, face_fix=bool(p.get("face_fix")), cb=cb, tag=f"{jn}_{i}")
                imgs.append(str(dst))
        script_text = text
        sm.explainer(text, imgs, p.get("voice"), out, aspect=p.get("aspect", "16:9"), animation=p.get("animation", "kenburns"),
                     subtitles=False, job_name=jn, seed=seed, progress=cb, speed=float(p.get("speed") or 1.0),
                     motion=p.get("motion", ""), opts=opts)
    elif mode == "bewegung":
        vid = save_upload(p.get("video"), f"{jn}_video")
        if not vid: raise ValueError("Bitte ein Video hochladen")
        fig = figuren.get((p.get("figuren") or [None])[0]) if p.get("figuren") else None
        ref = save_upload(p.get("image"), f"{jn}_ref") or (fig or {}).get("bild") or str(sc.PUPPET_STILL)
        import studio_motion
        studio_motion.motion_transfer(ref, vid, out, char_text=p.get("char", "") or (fig or {}).get("prompt", ""), motion_text=p.get("motion", ""),
                                      quality=p.get("quality", "standard"), keep_audio=bool(p.get("keep_audio", True)),
                                      max_seconds=float(p.get("max_seconds") or 20), job_name=jn, seed=seed, progress=cb, opts=opts)
    elif mode == "werkzeug":
        import studio_tools
        q = dict(p)
        for k in TOOL_FILES:
            if q.get(k): q[k] = save_upload(q[k], f"{jn}_{k}")
        r, kind, extras = studio_tools.run(q, name, jd, seed, cb, o)
        with lock: j.update(extras); j["kind"] = kind
        if kind != "video":
            cb(f"Fertig: {r}"); return r
        import shutil
        shutil.copy(r, out)
        if extras.get("srt"): shutil.copy(extras["srt"], str(Path(out).with_suffix(".srt")))
        script_text = p.get("text") or p.get("beschreibung") or p.get("idee") or ""
    elif mode == "bilder":
        import studio_tiktok
        folder = sc.OUT_DIR / "Bilder" / name
        res, sheet = studio_tiktok.bilder(p, folder, jn, seed=seed, progress=cb)
        with lock: j["images"] = res; j["folder"] = str(folder)
        cb(f"Fertig: {len(res)} Bilder in {folder}")
        return sheet
    else:
        raise ValueError("Unbekannter Modus")
    # Veredeln (Export-Vorlage, Musik, Effekte, Intro/Outro, Logo, Cover, Titel)
    import finishing
    fx = dict(p.get("fx") or {}); fx.setdefault("preset", "original" if mode == "werkzeug" else ("tiktok" if p.get("aspect", "9:16") == "9:16" else "youtube"))
    raw = str(jd / "vor_veredeln.mp4"); os.replace(out, raw)
    extras = finishing.veredeln(raw, out, fx, title, jd, cb, script_text)
    with lock: j.update(extras)
    cb(f"Fertig: {out}")
    return out

def worker():
    while True:
        j = None
        with lock:
            for x in jobs:
                if x["status"] == "wartet": j = x; break
            if j: j["status"] = "läuft"; j["started"] = time.time(); j["eta"] = estimate(j["mode"], j["params"])
        if not j:
            time.sleep(1.5); continue
        save()
        try:
            if j["mode"] != "bilder" or True:
                sc.comfy_ensure(lambda m: (j["log"].append(m), save()))
            out = run_job(j)
            with lock: j["status"] = "fertig"; j["output"] = out; j["step"] = "Fertig"
        except sc.JobCancelled:
            with lock: j["status"] = "abgebrochen"; j["step"] = "Abgebrochen"; j["log"].append("Vom Nutzer abgebrochen")
            try: sc.comfy_free()
            except Exception: pass
        except Exception as e:
            traceback.print_exc()
            with lock: j["status"] = "Fehler"; j["log"].append("FEHLER: " + str(e)[:800]); j["step"] = "Fehler: " + str(e)[:200]
        with lock: j["ended"] = time.time()
        save()

_idle = {"t": time.time()}
def idle_watcher():
    """beendet vom Studio gestartete Hintergrund-Programme, wenn länger nichts zu tun ist (Grafikkarte frei)"""
    import finishing
    while True:
        time.sleep(30)
        try:
            with lock: busy = any(x["status"] in ("wartet", "läuft") for x in jobs)
            if busy: _idle["t"] = time.time(); continue
            mins = float(finishing.settings().get("backend_idle_min") or 0)
            if mins > 0 and time.time() - _idle["t"] > mins * 60 and sc.backends_owned():
                stopped = sc.backend_stop()
                try:
                    import engines; engines.cb_unload()
                except Exception: pass
                if stopped: print("Leerlauf: beendet", stopped, flush=True)
        except Exception:
            traceback.print_exc()

def job_public(j, full=False):
    d = {k: v for k, v in j.items() if k != "params"}
    d["title"] = j["params"].get("title") or (j["params"].get("idee") or "")[:50]
    d["mode_name"] = MODES.get(j["mode"], j["mode"])
    if j["mode"] == "werkzeug":
        import studio_tools
        d["aktion"] = j["params"].get("aktion"); d["mode_name"] = studio_tools.TOOLS.get(d["aktion"], ("Werkzeug",))[0]
        if not d["title"]: d["title"] = d["mode_name"]
    if j["status"] == "läuft" and j.get("started"):
        el = time.time() - j["started"]; eta = j.get("eta") or 300
        d["elapsed"] = el; d["remaining"] = max(30, eta - el) if el < eta else 60
        d["progress"] = min(0.95, el / max(eta, el + 60))
    elif j["status"] == "wartet":
        d["eta"] = estimate(j["mode"], j["params"])
        ahead, wait_s = [], 0
        for x in jobs:
            if x is j: break
            if x["status"] == "läuft":
                ahead.append(x); wait_s += max(60, (x.get("eta") or 300) - (time.time() - (x.get("started") or time.time())))
            elif x["status"] == "wartet":
                ahead.append(x); wait_s += estimate(x["mode"], x["params"])
        if ahead:
            a = ahead[0]; nm = (a["params"].get("title") or a["params"].get("idee") or "")[:40]
            d["wartet_auf"] = f"{MODES.get(a['mode'], a['mode'])}: {nm}" + (f" (+{len(ahead)-1} weitere)" if len(ahead) > 1 else "")
            d["wartet_sek"] = int(wait_s)
            d["step"] = f"Wartet auf: {d['wartet_auf']}, noch ca. {max(1, round(wait_s/60))} Min."
    if j["status"] == "läuft" and j.get("step_t"): d["step_seit"] = int(time.time() - j["step_t"])
    if full: d["params"] = j["params"]
    else: d["log"] = j.get("log", [])[-8:]
    return d

def new_job(mode, params):
    if mode not in MODES: raise ValueError(f"Unbekannter Modus: {mode}")
    j = {"id": time.strftime("%m%d_%H%M%S_") + uuid.uuid4().hex[:4], "mode": mode, "params": strip_uploads(params),
         "status": "wartet", "log": ["In Warteschlange"], "created": time.time(), "step": "Wartet auf freie Grafikkarte"}
    with lock: jobs.append(j)
    save(); return j

ALLOWED_ROOTS = [sc.OUT_DIR, sc.WORK, sc.STUDIO / "figuren", sc.STUDIO / "stimmen", sc.COMFY_ROOT / "input"]
def allowed(fp):
    try:
        rp = Path(fp).resolve()
        return any(str(rp).lower().startswith(str(r.resolve()).lower()) for r in ALLOWED_ROOTS) and rp.is_file()
    except Exception:
        return False

def make_from_agent(d):
    """vereinfachter Agenten-Aufruf: {mode, idee, figuren, preset, ...}"""
    import studio_tools
    mode = {"tiktok60": "tiktok", "dialog": "puppen", "uwe": "puppen", "film": "kurzfilm", "erklaervideo": "erklaer",
            "bild": "bilder", "images": "bilder"}.get(d.get("mode", "tiktok"), d.get("mode", "tiktok"))
    p = {k: v for k, v in d.items() if k not in ("mode",)}
    if mode in studio_tools.TOOLS: p["aktion"] = mode; mode = "werkzeug"
    if mode == "werkzeug":
        if p.get("aktion") not in studio_tools.TOOLS: raise ValueError("Unbekanntes Werkzeug: " + str(p.get("aktion")))
        for k in TOOL_FILES:
            if p.get(k) and not str(p[k]).startswith(("data:", "file:")):
                if not os.path.isfile(str(p[k])): raise ValueError(f"Datei nicht gefunden: {p[k]}")
                p[k] = "file:" + str(p[k])
        fx = dict(p.get("fx") or {})
        for k in ("preset", "music", "sfx", "intro", "outro", "watermark"):
            if k in d: fx[k] = d[k]
        fx.setdefault("preset", "original"); p["fx"] = fx
        p.setdefault("title", (d.get("titel") or "")[:40])
        return new_job("werkzeug", p)
    p.setdefault("title", (d.get("titel") or d.get("idee") or "")[:40])
    fx = dict(p.get("fx") or {})
    for k in ("preset", "music", "sfx", "intro", "outro", "watermark"):
        if k in d: fx[k] = d[k]
    fx.setdefault("preset", "tiktok"); p["fx"] = fx
    o = dict(p.get("opts") or {})
    if "untertitel" in d: o["subs"] = "einbrennen" if d["untertitel"] else "aus"
    o.setdefault("subs", "einbrennen" if mode in ("tiktok", "kurzfilm", "erklaer") else "aus"); p["opts"] = o
    if mode == "puppen": p.setdefault("quality", "schnell")
    if mode in ("kurzfilm", "erklaer") and fx["preset"] == "youtube": p.setdefault("aspect", "16:9")
    return new_job(mode, p)

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send_json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        u = urlparse(self.path); path = u.path; q = parse_qs(u.query)
        if path in ("/", "/index.html"):
            b = (APP / "index.html").read_bytes()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if path == "/api/status":
            import engines, finishing, images, figuren
            comfy = port_open(8188) and sc.comfy_alive(); vs = port_open(3900) and sc.vs_alive(); eng = engines.status()
            voices = ([[f"{n} (VoiceStudio, nicht-kommerziell)", i] for n, i in sc.vs_voices()] if vs else []) + \
                     ([list(x) for x in engines.cb_voices()] if eng.get("chatterbox") else [])
            ipa = images.ipadapter_available() if comfy else images.ipadapter_installed()
            return self.send_json({"comfy": comfy, "voicestudio": vs, "llm": llm_ok(), "voices": voices,
                                   "engines": eng, "ipadapter": ipa, "styles": list(images.STYLES),
                                   "presets": {k: v["name"] for k, v in finishing.PRESETS.items()}, "music": finishing.music_list(),
                                   "settings": finishing.settings(), "outdir": str(sc.OUT_DIR), "figuren": figuren.load(),
                                   "owned": sc.backends_owned(), "tools": list(__import__("studio_tools").TOOLS)})
        if path in ("/api/jobs", "/api/v1/jobs"):
            with lock: lst = [job_public(j) for j in jobs[-40:]]
            return self.send_json(lst[::-1])
        if path == "/api/projects":
            with lock: lst = [job_public(j, True) for j in jobs]
            return self.send_json(lst[::-1])
        m = re.match(r"^/api/(?:v1/status|jobs)/([\w-]+)$", path)
        if m:
            j = next((x for x in jobs if x["id"] == m.group(1)), None)
            if not j: return self.send_json({"error": "unbekannt"}, 404)
            with lock: d = job_public(j)
            d["log"] = j.get("log", [])[-15:]
            return self.send_json(d)
        m = re.match(r"^/api/video/([\w-]+)$", path)
        if m:
            j = next((x for x in jobs if x["id"] == m.group(1)), None)
            if not j or not j.get("output") or not os.path.exists(j["output"]): self.send_error(404); return
            return self.send_file(j["output"])
        if path == "/api/file":
            fp = (q.get("p") or [""])[0]
            if not allowed(fp): self.send_error(404); return
            return self.send_file(fp)
        self.send_error(404)
    def send_file(self, fp):
        size = os.path.getsize(fp); rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1): start = int(m.group(1))
                if m.group(2): end = int(m.group(2))
            self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(fp)[0] or "application/octet-stream"); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1)); self.end_headers()
        with open(fp, "rb") as f:
            f.seek(start); left = end - start + 1
            try:
                while left > 0:
                    b = f.read(min(1 << 20, left))
                    if not b: break
                    self.wfile.write(b); left -= len(b)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
    def do_POST(self):
        path = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        except Exception:
            return self.send_json({"error": "ungültiges JSON"}, 400)
        try:
            return self.route_post(path, data)
        except Exception as e:
            traceback.print_exc(); return self.send_json({"error": str(e)[:500]}, 500)
    def route_post(self, path, data):
        if path == "/api/jobs":
            j = new_job(data["mode"], data.get("params") or {}); return self.send_json({"id": j["id"]})
        if path == "/api/v1/make":
            j = make_from_agent(data)
            return self.send_json({"id": j["id"], "status": j["status"], "eta_sekunden": estimate(j["mode"], j["params"]),
                                   "status_url": f"http://127.0.0.1:{PORT}/api/v1/status/{j['id']}"})
        if path == "/api/batch":
            ids = []
            for idee in [x.strip() for x in (data.get("ideen") or "").split("\n") if x.strip()]:
                p = dict(data.get("params") or {}); p["idee"] = idee; p["title"] = idee[:40]
                ids.append(new_job(data.get("mode") or "tiktok", p)["id"])
            return self.send_json({"ids": ids})
        m = re.match(r"^/api/jobs/([\w-]+)/(cancel|delete|duplicate)$", path)
        if m:
            with lock: j = next((x for x in jobs if x["id"] == m.group(1)), None)
            if not j: return self.send_json({"error": "unbekannt"}, 404)
            if m.group(2) == "duplicate":
                p = json.loads(json.dumps(j["params"])); p["title"] = (p.get("title") or "") + " (Kopie)"
                return self.send_json({"id": new_job(j["mode"], p)["id"]})
            with lock:
                if j["status"] == "wartet": j["status"] = "abgebrochen"; j["step"] = "Abgebrochen"
                elif j["status"] == "läuft" and m.group(2) == "cancel":
                    j["cancel"] = True; j["step"] = "Wird abgebrochen…"
                    try:
                        sc.http("POST", sc.COMFY + "/interrupt", {}, timeout=5)
                        sc.http("POST", sc.COMFY + "/queue", {"clear": True}, timeout=5)
                    except Exception: pass
                elif m.group(2) == "delete" and j["status"] != "läuft": jobs.remove(j)
            save(); return self.send_json({"ok": True})
        if path == "/api/assist":
            import llm, figuren
            mode = data.get("mode"); idee = data.get("idee") or ""
            if not idee.strip(): return self.send_json({"error": "Bitte eine Idee eingeben"}, 400)
            if mode == "puppen": r = llm.dialog(idee, n=int(data.get("n") or 6), ton=data.get("ton") or "witzig")
            elif mode == "tiktok": r = llm.tiktok(idee, int(data.get("n") or 10), int(data.get("sekunden") or 45), figuren.text_for(data.get("figuren")),
                                                  data.get("ton") or "trocken-dokumentarisch, witzig")
            elif mode == "kurzfilm": r = llm.kurzfilm(idee, int(data.get("n") or 4))
            elif mode == "erklaer": r = llm.erklaer(idee, int(data.get("n") or 4))
            elif mode == "bilder": r = {"bilder": llm.bild_prompts(idee, int(data.get("n") or 4), data.get("stil") or "")}
            else: r = {"text": llm.chat(idee)}
            return self.send_json(r)
        if path == "/api/figuren":
            import figuren
            img = save_upload(data.get("bild_upload"), "figur") if data.get("bild_upload") else None
            return self.send_json(figuren.upsert(data, img))
        m = re.match(r"^/api/figuren/([\w-]+)/delete$", path)
        if m:
            import figuren; figuren.delete(m.group(1)); return self.send_json({"ok": True})
        if path == "/api/figuren/testbild":
            import figuren, images
            f = figuren.get(data.get("id"))
            if not f: return self.send_json({"error": "Figur nicht gefunden"}, 404)
            j = new_job("bilder", {"title": f"Test {f['name']}", "idee": data.get("szene") or "standing in a sunny park, waving",
                                   "anzahl": 2, "figuren": [f["id"]], "style": data.get("style") or "Comic", "face_fix": bool(data.get("face_fix"))})
            return self.send_json({"id": j["id"]})
        if path == "/api/voice_preview":
            out = sc.WORK / "previews" / f"p_{uuid.uuid4().hex[:6]}.wav"
            sc.tts(data.get("text") or "Hallo, so klinge ich im Filmstudio.", data.get("voice"), out, speed=float(data.get("speed") or 1.0))
            return self.send_json({"url": "/api/file?p=" + str(out)})
        if path == "/api/voice_clone":
            import engines
            src = save_upload(data.get("audio"), "stimme")
            if not src: return self.send_json({"error": "Keine Audiodatei"}, 400)
            return self.send_json({"voice": engines.add_voice_sample(src, data.get("name") or "Meine Stimme")})
        if path == "/api/settings":
            import finishing, shutil
            if data.get("watermark_logo_upload"):
                src = save_upload(data.pop("watermark_logo_upload"), "logo"); dst = sc.STUDIO / "logo.png"
                shutil.copy(src, dst); data["watermark_logo"] = str(dst)
            if data.get("music_dir"): Path(data["music_dir"]).mkdir(parents=True, exist_ok=True)
            return self.send_json(finishing.save_settings(data))
        if path == "/api/music_upload":
            import finishing, shutil
            src = save_upload(data.get("audio"), "musik")
            Path(finishing.settings()["music_dir"]).mkdir(parents=True, exist_ok=True)
            dst = Path(finishing.settings()["music_dir"]) / (safe_name(Path(data.get("name") or "musik").stem) + Path(src).suffix)
            shutil.move(src, dst); return self.send_json({"ok": True, "name": dst.name})
        if path == "/api/openfolder":
            fp = data.get("path") or str(sc.OUT_DIR)
            if os.path.isfile(fp): fp = str(Path(fp).parent)
            if any(str(Path(fp).resolve()).lower().startswith(str(r.resolve()).lower()) for r in ALLOWED_ROOTS + [sc.OUT_DIR]):
                os.startfile(fp)
            return self.send_json({"ok": True})
        if path == "/api/backends":
            act = data.get("action")
            if act == "stop":
                with lock: busy = any(x["status"] == "läuft" for x in jobs)
                if busy: return self.send_json({"error": "Es läuft gerade ein Auftrag"}, 409)
                stopped = sc.backend_stop()
                try:
                    import engines; engines.cb_unload()
                except Exception: pass
                return self.send_json({"ok": True, "stopped": stopped})
            if act == "start":
                _idle["t"] = time.time()
                if not port_open(8188): sc.comfy_launch()
                return self.send_json({"ok": True})
            return self.send_json({"error": "action?"}, 400)
        if path == "/api/start_voicestudio":
            threading.Thread(target=sc.vs_start, daemon=True).start(); return self.send_json({"ok": True})
        self.send_error(404)

def port_open(port):
    import socket
    try:
        socket.create_connection(("127.0.0.1", port), 0.5).close(); return True
    except OSError:
        return False

_llm = {"t": 0, "ok": False}
def llm_ok():
    if time.time() - _llm["t"] > 120:
        try:
            import llm; _llm["ok"] = llm.available()
        except Exception: _llm["ok"] = False
        _llm["t"] = time.time()
    return _llm["ok"]

def main():
    try:
        class Srv(ThreadingHTTPServer):
            allow_reuse_address = False   # Windows: SO_REUSEADDR erlaubt sonst mehrere Server auf demselben Port (-> doppelte Worker!)
            daemon_threads = True
            def server_bind(self):
                if os.name == "nt":
                    import socket; self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                super().server_bind()
        srv = Srv(("127.0.0.1", PORT), H)
    except OSError:
        webbrowser.open(f"http://127.0.0.1:{PORT}"); return
    try:
        import figuren; figuren.seed_defaults()
    except Exception: traceback.print_exc()
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=idle_watcher, daemon=True).start()
    print(f"KI-Filmstudio laeuft auf http://127.0.0.1:{PORT}", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    srv.serve_forever()

if __name__ == "__main__":
    main()
