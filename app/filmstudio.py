# -*- coding: utf-8 -*-
r"""KI-Filmstudio Kommandozeile (auch für Hermes).
Beispiele:
  filmstudio.py make --mode tiktok60 --idee "Warum Katzen Montage hassen" --wait
  filmstudio.py make --mode dialog --idee "Uwe will Veganer werden" --preset tiktok
  filmstudio.py status <id>      filmstudio.py wait <id>      filmstudio.py list      filmstudio.py figuren
  filmstudio.py tool foto_video --bild C:\pfad\foto.jpg --beschreibung "winkt" --kamera zoom_rein --wait
  filmstudio.py tool untertitel --video C:\pfad\clip.mp4 --wait
Modi: tiktok60, dialog (Uwe & Horst), film (Kurzfilm), erklaervideo, bild
Werkzeuge (tool): foto_video, text_video, foto_spricht, video_stil, video_besser, video_laenger, lipsync, untertitel,
  fertig, bild_besser, bild_stil, sprache, geraeusch, transkript
Kamera: ruhig, zoom_rein, zoom_raus, links, rechts, kreisen, hoch, hand
Presets: tiktok, shorts, reels, youtube, original"""
import argparse, json, sys, time, urllib.request, subprocess, os
BASE = "http://127.0.0.1:7870"
APP = os.path.dirname(os.path.abspath(__file__))

def call(path, data=None, timeout=30):
    req = urllib.request.Request(BASE + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def ensure_server():
    try: call("/api/status", timeout=60); return
    except Exception: pass
    logs = os.path.join(os.path.dirname(APP), "logs"); os.makedirs(logs, exist_ok=True)
    subprocess.Popen([sys.executable, "-u", os.path.join(APP, "server.py"), "--no-browser"], cwd=APP,
                     stdout=open(os.path.join(logs, "server.log"), "a", encoding="utf-8"), stderr=open(os.path.join(logs, "server.err"), "a", encoding="utf-8"),
                     creationflags=0x08000000 if os.name == "nt" else 0)
    for _ in range(60):
        time.sleep(2)
        try: call("/api/status", timeout=60); return
        except Exception: pass
    sys.exit("Filmstudio-Server startet nicht")

def show(j):
    out = {k: j.get(k) for k in ("id", "status", "step", "output", "cover", "titel_vorschlag", "hashtags", "folder", "images", "srt") if j.get(k)}
    if j.get("remaining"): out["noch_sekunden"] = int(j["remaining"])
    print(json.dumps(out, ensure_ascii=False, indent=1)); sys.stdout.flush()

def wait(jid, quiet=False):
    last = None
    while True:
        j = call(f"/api/v1/status/{jid}")
        if not quiet and j.get("step") != last:
            print(f"[{time.strftime('%H:%M:%S')}] {j.get('status')}: {j.get('step')}", flush=True); last = j.get("step")
        if j["status"] not in ("wartet", "läuft"):
            show(j); return 0 if j["status"] == "fertig" else 1
        time.sleep(10)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    m = sp.add_parser("make"); m.add_argument("--mode", default="tiktok60"); m.add_argument("--idee", required=True)
    m.add_argument("--titel"); m.add_argument("--figuren", default="", help="Namen, komma-getrennt (z. B. Uwe,Horst)")
    m.add_argument("--preset", default=None); m.add_argument("--stil", default=None, help="Comic, Anime, Realistisch, Pixar-artig, Puppen")
    m.add_argument("--stimme", default=None); m.add_argument("--musik", default=None, help="aus | zufall | Dateiname")
    m.add_argument("--sfx", action="store_true"); m.add_argument("--intro", action="store_true"); m.add_argument("--outro", action="store_true")
    m.add_argument("--wasserzeichen", action="store_true"); m.add_argument("--ohne-untertitel", action="store_true")
    m.add_argument("--anzahl", type=int, default=None, help="Bilder/Sätze/Szenen"); m.add_argument("--lipsync", choices=["qualitaet", "schnell"], default=None)
    m.add_argument("--wait", action="store_true")
    t = sp.add_parser("tool"); t.add_argument("aktion")
    for o in ("bild", "endbild", "video", "audio", "stilbild", "datei"): t.add_argument("--" + o, help="Dateipfad")
    for o in ("beschreibung", "idee", "text", "kamera", "stil", "stimme", "engine", "art", "sprache", "titel", "preset", "musik", "format"): t.add_argument("--" + o)
    t.add_argument("--sekunden", type=float); t.add_argument("--max-sekunden", type=float); t.add_argument("--anzahl", type=int)
    t.add_argument("--flussiger", type=int, help="RIFE-Faktor 1-3 (video_besser)"); t.add_argument("--ohne-hochskalieren", action="store_true")
    t.add_argument("--gesicht", action="store_true", help="PuLID: Gesicht genau übernehmen"); t.add_argument("--sfx", action="store_true")
    t.add_argument("--wasserzeichen", action="store_true"); t.add_argument("--wait", action="store_true")
    for c in ("status", "wait"): sp.add_parser(c).add_argument("id")
    sp.add_parser("list"); sp.add_parser("figuren")
    a = ap.parse_args(); ensure_server()
    if a.cmd == "make":
        d = {"mode": a.mode, "idee": a.idee}
        if a.titel: d["titel"] = a.titel
        if a.figuren:
            figs = call("/api/status", timeout=60).get("figuren", [])
            d["figuren"] = [f["id"] for n in a.figuren.split(",") if n.strip() for f in figs if f["name"].lower() == n.strip().lower()]
        if a.preset: d["preset"] = a.preset
        if a.stil: d["style"] = a.stil
        if a.stimme: d["voice"] = a.stimme
        if a.musik: d["music"] = a.musik
        if a.sfx: d["sfx"] = True
        if a.intro: d["intro"] = True
        if a.outro: d["outro"] = True
        if a.wasserzeichen: d["watermark"] = True
        if a.ohne_untertitel: d["untertitel"] = False
        if a.lipsync: d["lipsync"] = "latentsync" if a.lipsync == "schnell" else "infinitetalk"
        if a.anzahl:
            for k in ("n_bilder", "n_zeilen", "n_szenen", "anzahl"): d[k] = a.anzahl
        r = call("/api/v1/make", d)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        return wait(r["id"]) if a.wait else 0
    if a.cmd == "tool":
        d = {"mode": a.aktion}
        for o in ("bild", "endbild", "video", "stilbild", "datei"):
            if getattr(a, o): d[o] = os.path.abspath(getattr(a, o))
        if a.audio: d["audio_file"] = os.path.abspath(a.audio)
        for o, k in (("beschreibung", "beschreibung"), ("idee", "idee"), ("text", "text"), ("kamera", "kamera"), ("stil", "style"), ("stimme", "voice"),
                     ("engine", "engine"), ("art", "art"), ("sprache", "sprache"), ("titel", "titel"), ("preset", "preset"), ("musik", "music"),
                     ("format", "aspect"), ("sekunden", "sekunden"), ("max_sekunden", "max_seconds"), ("anzahl", "anzahl"), ("flussiger", "rife_mult")):
            if getattr(a, o) is not None: d[k] = getattr(a, o)
        if a.ohne_hochskalieren: d["hochskalieren"] = False
        if a.gesicht: d["face_fix"] = True
        if a.sfx: d["sfx"] = True
        if a.wasserzeichen: d["watermark"] = True
        r = call("/api/v1/make", d)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        return wait(r["id"]) if a.wait else 0
    if a.cmd == "status": show(call(f"/api/v1/status/{a.id}")); return 0
    if a.cmd == "wait": return wait(a.id)
    if a.cmd == "list":
        for j in call("/api/v1/jobs")[:15]: print(f"{j['id']}  {j['status']:<10} {j.get('mode_name','')}: {j.get('title','')}  {j.get('output') or ''}")
        return 0
    if a.cmd == "figuren":
        for f in call("/api/status", timeout=60).get("figuren", []): print(f"{f['name']}: {f.get('prompt','')}")
        return 0

if __name__ == "__main__":
    sys.exit(main())
