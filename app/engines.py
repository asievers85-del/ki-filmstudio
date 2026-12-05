# -*- coding: utf-8 -*-
"""Zusatz-Engines in eigenen venvs: Chatterbox (Stimme), LatentSync (Lippensync), MMAudio (Geräusche), PuLID (Gesicht)."""
import json, os, re, subprocess, time
from pathlib import Path
import studio_core as sc
from studio_core import log, ff, http

STUDIO = sc.STUDIO
VENVS = STUDIO / "venvs"
TOOLS = STUDIO / "tools"
APP = Path(__file__).resolve().parent
VOICES_DIR = STUDIO / "stimmen"; VOICES_DIR.mkdir(parents=True, exist_ok=True)
HF = str(STUDIO / "hf_cache")
NO_WIN = sc.NO_WIN
CB = "http://127.0.0.1:7871"

def vpy(name):
    p = VENVS / name / "Scripts" / "python.exe"
    return p if p.exists() else None

def env_for(extra=None):
    e = dict(os.environ); e["HF_HOME"] = HF; e["PYTHONIOENCODING"] = "utf-8"
    e.update(extra or {}); return e

def status():
    return {"chatterbox": bool(vpy("chatterbox")) and (STUDIO / "venvs" / "chatterbox" / ".ok").exists(),
            "latentsync": (VENVS / "latentsync" / ".ok").exists(),
            "mmaudio": (VENVS / "mmaudio" / ".ok").exists(),
            "pulid": (VENVS / "pulid" / ".ok").exists(),
            "whisper": (STUDIO / "models" / "whisper-turbo" / ".ok").exists() and bool(vpy("chatterbox"))}

# ---------- Chatterbox ----------
def cb_alive():
    try: http("GET", CB + "/", timeout=3); return True
    except Exception: return False

def cb_start(wait=120):
    if cb_alive(): return True
    py = vpy("chatterbox")
    if not py: raise RuntimeError("Chatterbox ist nicht installiert")
    logf = open(STUDIO / "logs" / "chatterbox.log", "a", encoding="utf-8")
    subprocess.Popen([str(py), str(APP / "runners" / "cb_server.py")], cwd=str(APP), stdout=logf, stderr=subprocess.STDOUT,
                     creationflags=NO_WIN, env=env_for())
    t0 = time.time()
    while time.time() - t0 < wait:
        if cb_alive(): return True
        time.sleep(2)
    raise RuntimeError("Chatterbox startet nicht (siehe logs\\chatterbox.log)")

def cb_unload():
    if cb_alive():
        try: http("POST", CB + "/unload", {}, timeout=60)
        except Exception: pass

def cb_voices():
    out = [("Chatterbox Standard (kommerziell nutzbar)", "cb:standard")]
    for w in sorted(VOICES_DIR.glob("*.wav")):
        out.append((f"{w.stem} – Chatterbox-Klon (kommerziell nutzbar)", f"cb:{w.stem}"))
    return out

def cb_tts(text, voice, out_wav, seed=None, speed=1.0):
    cb_start()
    name = voice.split(":", 1)[1]
    ref = str(VOICES_DIR / f"{name}.wav") if name != "standard" else None
    raw = str(out_wav) + ".cb.wav"
    r = http("POST", CB + "/tts", {"text": text, "ref": ref, "out": raw, "seed": seed, "language": "de"}, timeout=900)
    if r.get("error"): raise RuntimeError("Chatterbox: " + r["error"])
    af = "loudnorm=I=-16:TP=-1.5:LRA=11"
    if abs(float(speed) - 1.0) > 0.01: af = f"atempo={float(speed):.3f}," + af
    ff("-i", raw, "-ac", "1", "-ar", "16000", "-af", af, "-c:a", "pcm_s16le", str(out_wav))
    os.remove(raw)
    return sc.wav_duration(out_wav)

def add_voice_sample(src, name):
    """Stimmprobe (5-20 s) für das Klonen speichern"""
    safe = re.sub(r"[^A-Za-z0-9ÄÖÜäöüß_-]", "_", name).strip("_") or "Stimme"
    dst = VOICES_DIR / f"{safe}.wav"
    ff("-i", str(src), "-t", "20", "-ac", "1", "-ar", "24000", "-af", "loudnorm=I=-18", str(dst))
    return f"cb:{safe}"

# ---------- generischer Runner ----------
def run_venv(name, args, cb=None, label="", timeout=3600, cwd=None):
    py = vpy(name)
    if not py or not (VENVS / name / ".ok").exists(): raise RuntimeError(f"{name} ist nicht installiert")
    logp = STUDIO / "logs" / f"{name}_run.log"
    t0 = time.time()
    with open(logp, "a", encoding="utf-8") as lf:
        lf.write(f"\n=== {time.ctime()} {args}\n"); lf.flush()
        p = subprocess.Popen([str(py)] + [str(a) for a in args], cwd=str(cwd or APP), stdout=lf, stderr=subprocess.STDOUT,
                             creationflags=NO_WIN, env=env_for())
        last = 0
        try:
            while p.poll() is None:
                if time.time() - t0 > timeout: p.kill(); raise RuntimeError(f"{label or name}: Zeitüberschreitung")
                if cb and time.time() - last > 15:
                    last = time.time(); cb(f"{label or name} läuft... {int(time.time()-t0)} s")
                time.sleep(2)
        except BaseException:
            if p.poll() is None: subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=sc.NO_WIN)
            raise
    if p.returncode != 0:
        tail = open(logp, encoding="utf-8", errors="ignore").read()[-800:]
        raise RuntimeError(f"{label or name} fehlgeschlagen: {tail}")
    return time.time() - t0

# ---------- MMAudio ----------
def mmaudio_sfx(video, out_wav, prompt="", cb=None):
    """passende Geräusche zum Video erzeugen (Stückweise à 8 s)"""
    sc.comfy_free()
    run_venv("mmaudio", [APP / "runners" / "mmaudio_run.py", video, out_wav, prompt or ""], cb, "Soundeffekte", cwd=TOOLS / "MMAudio")
    return out_wav

def mmaudio_text(prompt, seconds, out_wav, cb=None):
    """Geräusch nur aus einer Beschreibung (ohne Video)"""
    sc.comfy_free()
    run_venv("mmaudio", [APP / "runners" / "mmaudio_run.py", "--text", out_wav, prompt, seconds], cb, "Geräusch", cwd=TOOLS / "MMAudio")
    if not Path(out_wav).exists(): raise RuntimeError("MMAudio lieferte keinen Ton")
    return out_wav

# ---------- LatentSync ----------
def latentsync(video, audio, out_mp4, cb=None, steps=20):
    sc.comfy_free()
    run_venv("latentsync", [APP / "runners" / "latentsync_run.py", video, audio, out_mp4, steps], cb, "Lippensync (LatentSync)",
             cwd=TOOLS / "LatentSync")
    if not Path(out_mp4).exists(): raise RuntimeError("LatentSync lieferte kein Video")
    return out_mp4

# ---------- PuLID ----------
def pulid_image(face_img, prompt, neg, out_png, width, height, seed, cb=None, id_scale=0.8):
    sc.comfy_free()
    run_venv("pulid", [APP / "runners" / "pulid_run.py", face_img, prompt, neg, out_png, width, height, seed, id_scale], cb,
             "Gesicht fixieren (PuLID)", cwd=TOOLS / "PuLID")
    return out_png


def whisper_words(wav, cb=None, lang="de"):
    """eigene Spracherkennung (faster-whisper large-v3-turbo) in der Chatterbox-Umgebung"""
    out = str(wav) + ".words.json"
    run_venv("chatterbox", [APP / "runners" / "whisper_run.py", wav, out, lang], cb, "Untertitel-Erkennung", timeout=1800)
    return json.load(open(out, encoding="utf-8")).get("words", [])
