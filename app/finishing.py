# -*- coding: utf-8 -*-
"""Veredeln: Export-Vorlage (TikTok/Shorts/Reels/YouTube), Musik mit Ducking, Soundeffekte (MMAudio),
Intro/Outro, Wasserzeichen/Logo, Cover-Bild und Titel-/Hashtag-Vorschlag."""
import json, os, random, shutil, subprocess
from pathlib import Path
import studio_core as sc
from studio_core import log, ff

STUDIO = sc.STUDIO
SETTINGS_FILE = STUDIO / "settings.json"
DEFAULT_SETTINGS = {"music_dir": str(Path.home() / "Music" / "Filmstudio"), "music_vol": 0.22, "watermark_text": "", "watermark_logo": "",
                    "intro_text": "", "outro_text": "Folge für mehr!", "default_preset": "tiktok", "default_style": "Comic",
                    "default_voice": "", "brand_color": "#ffd54a", "backend_idle_min": 15}
PRESETS = {
    "tiktok":   {"name": "TikTok", "w": 1080, "h": 1920, "max": 600},
    "shorts":   {"name": "YouTube Shorts", "w": 1080, "h": 1920, "max": 180},
    "reels":    {"name": "Instagram Reels", "w": 1080, "h": 1920, "max": 180},
    "youtube":  {"name": "YouTube 16:9", "w": 1920, "h": 1080, "max": 36000},
    "original": {"name": "Original", "w": None, "h": None, "max": 36000},
}
MUSIC_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".flac")

def settings():
    s = dict(DEFAULT_SETTINGS)
    try: s.update(json.load(open(SETTINGS_FILE, encoding="utf-8")))
    except Exception: pass
    Path(s["music_dir"]).mkdir(parents=True, exist_ok=True)
    return s

def save_settings(d):
    s = settings(); s.update({k: v for k, v in d.items() if k in DEFAULT_SETTINGS})
    json.dump(s, open(SETTINGS_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return s

def music_list():
    d = Path(settings()["music_dir"])
    return sorted([p.name for p in d.iterdir() if p.suffix.lower() in MUSIC_EXT]) if d.exists() else []

def probe(path):
    out = subprocess.run([sc.FFMPEG, "-i", str(path)], capture_output=True, text=True, creationflags=sc.NO_WIN, encoding="utf-8", errors="ignore").stderr
    import re
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out); dur = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0
    m = re.search(r", (\d{2,5})x(\d{2,5})[, ]", out); w, h = (int(m[1]), int(m[2])) if m else (0, 0)
    m = re.search(r"([\d.]+) fps", out); fps = float(m[1]) if m else 25
    return dur, w, h, fps, ("Audio:" in out)

def _card(text, w, h, path, sub=""):
    from PIL import Image, ImageDraw
    import images
    im = Image.new("RGB", (w, h), (18, 18, 24)); d = ImageDraw.Draw(im)
    for y in range(h):  # leichter Verlauf
        c = int(18 + 40 * y / h); d.line([(0, y), (w, y)], fill=(c, c // 2 + 10, 60))
    size = int(min(w, h) * 0.11)
    font = images._font(size); lines = images._wrap(text, font, int(w * 0.85))
    lh = font.getbbox("Ag")[3] + 14; y = (h - lh * len(lines)) // 2
    for ln in lines:
        lw = font.getbbox(ln)[2]
        d.text(((w - lw) // 2, y), ln, font=font, fill=(255, 220, 70), stroke_width=max(3, size // 12), stroke_fill=(0, 0, 0)); y += lh
    if sub:
        f2 = images._font(int(size * 0.45)); lw = f2.getbbox(sub)[2]
        d.text(((w - lw) // 2, y + 20), sub, font=f2, fill=(230, 230, 230))
    im.save(path); return path

def _watermark_png(s, w, h, path):
    from PIL import Image, ImageDraw
    import images
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if s.get("watermark_logo") and os.path.exists(s["watermark_logo"]):
        logo = Image.open(s["watermark_logo"]).convert("RGBA"); lw = int(w * 0.18)
        logo = logo.resize((lw, int(logo.height * lw / logo.width)))
        a = logo.split()[3].point(lambda v: int(v * 0.8)); logo.putalpha(a)
        lay.paste(logo, (w - lw - int(w * 0.04), int(h * 0.04)), logo)
    elif s.get("watermark_text"):
        d = ImageDraw.Draw(lay); font = images._font(int(min(w, h) * 0.035)); t = s["watermark_text"]
        tw = font.getbbox(t)[2]
        d.text((w - tw - int(w * 0.04), int(h * 0.04)), t, font=font, fill=(255, 255, 255, 170), stroke_width=2, stroke_fill=(0, 0, 0, 140))
    else:
        return None
    lay.save(path); return path

def _fit_filter(src_w, src_h, tw, th, label_in, label_out):
    """einpassen; bei anderem Seitenverhältnis unscharfer Hintergrund statt schwarzer Balken"""
    if not tw: return f"[{label_in}]null[{label_out}]"
    if src_w and src_h and abs(src_w / src_h - tw / th) < 0.03:
        return f"[{label_in}]scale={tw}:{th}:flags=lanczos,setsar=1[{label_out}]"
    return (f"[{label_in}]split=2[bgs][fgs];[bgs]scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},boxblur=30:3,eq=brightness=-0.08[bg];"
            f"[fgs]scale={tw}:{th}:force_original_aspect_ratio=decrease:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1[{label_out}]")

def veredeln(src, out_mp4, fx, title="", job_dir=None, cb=None, script_text=""):
    """fx: preset, music ('aus'|'zufall'|Dateiname), music_vol, sfx(bool), sfx_prompt, intro(bool), outro(bool), watermark(bool), cover(bool), info(bool)"""
    s = settings(); fx = fx or {}
    job_dir = Path(job_dir or Path(out_mp4).parent); job_dir.mkdir(parents=True, exist_ok=True)
    pr = PRESETS.get(fx.get("preset") or "original", PRESETS["original"])
    dur, sw, sh, fps, has_audio = probe(src)
    tw, th = (pr["w"], pr["h"]) if pr["w"] else (sw - sw % 2, sh - sh % 2)
    fps_out = min(60, round(fps)) or 25
    need = any([pr["w"] and (sw, sh) != (tw, th), fx.get("music") not in (None, "", "aus"), fx.get("sfx"), fx.get("intro"), fx.get("outro"),
                fx.get("watermark") and (s.get("watermark_text") or s.get("watermark_logo"))])
    if not need:
        if str(src) != str(out_mp4): shutil.copy(src, out_mp4)
    else:
        log(f"Veredeln: {pr['name']}" + (" · Musik" if fx.get("music") not in (None, "", "aus") else "") + (" · Soundeffekte" if fx.get("sfx") else "")
            + (" · Intro/Outro" if fx.get("intro") or fx.get("outro") else ""), cb)
        inputs = ["-i", str(src)]; fc = []; n = 1
        fc.append(_fit_filter(sw, sh, tw, th, "0:v", "mv"))
        fc.append(f"[mv]fps={fps_out},format=yuv420p[mvf]")
        # Audio der Hauptspur
        if has_audio: fc.append("[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2[voice][vsc]")
        else: fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{dur:.3f},asplit=2[voice][vsc]")
        mix = ["[voice]"]
        if fx.get("sfx"):
            try:
                import engines
                sfx = str(job_dir / "sfx.wav")
                engines.mmaudio_sfx(src, sfx, fx.get("sfx_prompt") or script_text[:200], cb)
                inputs += ["-i", sfx]; fc.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,volume=0.55,apad,atrim=0:{dur:.3f}[sfx]")
                mix.append("[sfx]"); n += 1
            except Exception as e:
                log(f"Soundeffekte übersprungen: {str(e)[:200]}", cb)
        mfile = None
        if fx.get("music") not in (None, "", "aus"):
            lst = music_list()
            if fx["music"] == "zufall" and lst: mfile = Path(s["music_dir"]) / random.choice(lst)
            elif os.path.exists(str(fx["music"])): mfile = Path(fx["music"])
            elif (Path(s["music_dir"]) / str(fx["music"])).exists(): mfile = Path(s["music_dir"]) / fx["music"]
            if not mfile: log("Keine Musik gefunden – lege Dateien in " + s["music_dir"], cb)
        if mfile:
            vol = float(fx.get("music_vol") or s.get("music_vol") or 0.22)
            inputs += ["-stream_loop", "-1", "-i", str(mfile)]
            fc.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},volume={vol:.3f},"
                      f"afade=t=in:d=0.8,afade=t=out:st={max(0, dur-2):.3f}:d=2[mus];"
                      f"[mus][vsc]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=450:makeup=1[duck]")
            mix.append("[duck]"); n += 1
        else:
            fc.append("[vsc]anullsink")
        fc.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,alimiter=limit=0.95[ma]")
        segs_v, segs_a = [], []
        def card_seg(text, sub, secs, tag):
            nonlocal n
            png = _card(text, tw, th, str(job_dir / f"{tag}.png"), sub)
            inputs.extend(["-loop", "1", "-t", f"{secs}", "-framerate", str(fps_out), "-i", png])
            fc.append(f"[{n}:v]fps={fps_out},format=yuv420p,setsar=1,fade=t=in:d=0.3,fade=t=out:st={secs-0.3}:d=0.3[{tag}v]")
            fc.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{secs}[{tag}a]")
            n += 1
            return f"[{tag}v]", f"[{tag}a]"
        if fx.get("intro"):
            v, a = card_seg(s.get("intro_text") or title or "Filmstudio", "", 1.6, "intro"); segs_v.append(v); segs_a.append(a)
        segs_v.append("[mvf]"); segs_a.append("[ma]")
        if fx.get("outro"):
            v, a = card_seg(s.get("outro_text") or "Folge für mehr!", s.get("watermark_text") or "", 2.0, "outro"); segs_v.append(v); segs_a.append(a)
        if len(segs_v) > 1:
            fc.append("".join(f"{v}{a}" for v, a in zip(segs_v, segs_a)) + f"concat=n={len(segs_v)}:v=1:a=1[cv][ca]")
        else:
            fc.append("[mvf]null[cv];[ma]anull[ca]")
        wm = _watermark_png(s, tw, th, str(job_dir / "wasserzeichen.png")) if fx.get("watermark") else None
        if wm:
            inputs += ["-i", wm]; fc.append(f"[cv][{n}:v]overlay=0:0[fv]"); n += 1
        else:
            fc.append("[cv]null[fv]")
        ff(*inputs, "-filter_complex", ";".join(fc), "-map", "[fv]", "-map", "[ca]", "-c:v", "libx264", "-crf", "18", "-preset", "medium",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out_mp4))
    extras = {}
    if fx.get("cover", True):
        try:
            import images
            d2 = probe(out_mp4)[0]
            frame = str(job_dir / "cover_src.png")
            ff("-ss", f"{max(0.0, d2 * 0.3):.2f}", "-i", str(out_mp4), "-frames:v", "1", frame)
            cover = str(Path(out_mp4).with_name(Path(out_mp4).stem + "_cover.jpg"))
            images.thumbnail(frame, cover, title or "Neues Video"); extras["cover"] = cover
        except Exception as e:
            log(f"Cover übersprungen: {e}", cb)
    if fx.get("info", True):
        try:
            import llm
            info = llm.titel_hashtags(script_text or title, pr["name"] if pr["w"] else "TikTok")
            txt = Path(out_mp4).with_suffix(".txt")
            tags = " ".join(info.get("hashtags", []))
            txt.write_text(f"Titel: {info.get('titel','')}\n\nBeschreibung: {info.get('beschreibung','')}\n\nHashtags: {tags}\n", encoding="utf-8")
            extras["info"] = str(txt); extras["titel_vorschlag"] = info.get("titel", ""); extras["hashtags"] = tags
            log(f"Titelvorschlag: {info.get('titel','')}", cb)
        except Exception as e:
            log(f"Titel/Hashtags übersprungen: {str(e)[:150]}", cb)
    d3 = probe(out_mp4)[0]
    if pr["w"] and d3 > pr["max"]:
        log(f"Hinweis: {d3:.0f} s ist länger als bei {pr['name']} erlaubt ({pr['max']} s)", cb)
    return extras
