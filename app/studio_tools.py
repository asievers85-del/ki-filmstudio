# -*- coding: utf-8 -*-
"""Werkzeuge: Einzel-Funktionen und „Eigene Dateien bearbeiten“ – nutzt nur bereits installierte Modelle.
Jede Aktion bekommt (p, jd, name, seed, cb) und liefert (Ausgabedatei, Art, Extras)."""
import math, os, random, shutil, subprocess, time
from pathlib import Path
import studio_core as sc
from studio_core import log, ff, COMFY_IN, OUT_DIR

# Aktion: (Name, Art der Ausgabe, Gruppe)
TOOLS = {
    "foto_video":   ("Foto wird Video", "video", "erstellen"),
    "text_video":   ("Text wird Video", "video", "erstellen"),
    "foto_spricht": ("Foto spricht", "video", "erstellen"),
    "video_stil":   ("Video umstylen", "video", "bearbeiten"),
    "video_besser": ("Video verbessern", "video", "bearbeiten"),
    "video_laenger": ("Video verlängern", "video", "bearbeiten"),
    "lipsync":      ("Lippensync für eigenes Video", "video", "bearbeiten"),
    "untertitel":   ("Untertitel für eigenes Video", "video", "bearbeiten"),
    "fertig":       ("Video fertig machen", "video", "bearbeiten"),
    "bild_besser":  ("Bild vergrößern", "bild", "bearbeiten"),
    "bild_stil":    ("Foto im neuen Stil", "bild", "bearbeiten"),
    "sprache":      ("Sprachaufnahme", "audio", "ton"),
    "geraeusch":    ("Geräusch aus Text", "audio", "ton"),
    "transkript":   ("Text aus Audio/Video", "text", "ton"),
}

CAMERA = {
    "ruhig": "static camera, subtle natural motion",
    "zoom_rein": "slow smooth camera push-in towards the subject",
    "zoom_raus": "slow smooth camera pull-back revealing more of the scene",
    "links": "slow smooth camera pan to the left",
    "rechts": "slow smooth camera pan to the right",
    "kreisen": "the camera slowly orbits around the subject",
    "hoch": "the camera slowly rises upward, crane shot",
    "hand": "handheld camera with slight natural shake, documentary style",
}

def estimate(p):
    a = p.get("aktion"); s = float(p.get("sekunden") or 5)
    return {"foto_video": 60 + math.ceil(s / 5) * 300, "text_video": 100 + math.ceil(s / 5) * 300,
            "foto_spricht": 90 + s * (25 if p.get("engine") == "schnell" else 75), "video_stil": 90 + math.ceil(float(p.get("max_seconds") or 5) / 5) * 240,
            "video_besser": 180, "video_laenger": 60 + math.ceil(s / 5) * 300, "lipsync": 150, "untertitel": 90, "fertig": 60,
            "bild_besser": 30, "bild_stil": 40 + 35 * int(p.get("anzahl") or 2), "sprache": 40, "geraeusch": 90, "transkript": 60}.get(a, 300)

# ---------- Hilfen ----------
def en(text, cb=None):
    """kurze Beschreibung ins Englische (Video-KI versteht Englisch am besten); ohne Skript-KI unverändert"""
    t = (text or "").strip()
    if not t: return t
    try:
        import llm
        r = llm.chat(f"Übersetze ins Englische, nur die Übersetzung, ohne Anführungszeichen:\n{t}", system="Du übersetzt knapp.", temperature=0.2, max_tokens=300, retries=1)
        return (r or t).strip().strip('"')
    except Exception:
        return t

def fit_size(img, big=False):
    from PIL import Image
    w, h = Image.open(img).size; r = w / h
    if r < 0.8: return (576, 1024)
    if r > 1.25: return (1024, 576)
    return (768, 768)

def fit_image(src, w, h, dst):
    from PIL import Image
    im = Image.open(src).convert("RGB"); sw, sh = im.size; ta = w / h
    if sw / sh > ta:
        nw = int(sh * ta); im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw / ta); im = im.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
    im.resize((w, h), Image.Resampling.LANCZOS).save(dst); return dst

def aspect_of(w, h):
    r = w / h
    return "9:16" if r < 0.8 else ("16:9" if r > 1.25 else "1:1")

def probe(path):
    import finishing
    return finishing.probe(path)   # dur, w, h, fps, has_audio

def to_wav(src, dst, sr=44100):
    ff("-i", str(src), "-vn", "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(dst)); return dst

def need(path, what):
    if not path or not os.path.exists(str(path)): raise ValueError(f"Bitte {what} auswählen")
    return path

def speak(text, voice, out, seed, speed, cb=None):
    """Stimme erzeugen; startet VoiceStudio bei Bedarf, sonst Chatterbox als Ersatz"""
    v = str(voice or "")
    if not v.startswith("cb:") and not sc.vs_start():
        import engines
        if not engines.status().get("chatterbox"): raise RuntimeError("Keine Stimmen-KI erreichbar")
        log("VoiceStudio nicht erreichbar – nehme Chatterbox-Standardstimme", cb); v = "cb:standard"
    sc.tts(text, v, out, seed=(seed or 1) % 100000, speed=float(speed or 1.0))
    return out

def voice_audio(p, jd, cb, seed):
    """eigene Audiodatei oder Text -> Stimme"""
    if p.get("audio_file"):
        return to_wav(p["audio_file"], jd / "ton.wav")
    text = (p.get("text") or "").strip()
    if not text: raise ValueError("Bitte Text eingeben oder eine Audiodatei wählen")
    log("Stimme wird erzeugt", cb)
    w = jd / "tts.wav"; speak(text, p.get("voice"), w, seed, p.get("speed"), cb)
    sc.vs_unload(cb)
    sc.pad_audio(w, jd / "tts_pad.wav", lead=0.2, tail=0.5)
    return jd / "tts_pad.wav"

# ---------- Wan 2.2: Start-/Endbild ----------
def flf_prompt(start, end, text, length, seed, w, h, prefix):
    import studio_modes as sm
    P = sm.i2v_prompt(start, text, length, seed, w, h, prefix=prefix)
    P["82"] = {"class_type": "LoadImage", "inputs": {"image": end}}
    P["81"] = {"class_type": "WanFirstLastFrameToVideo", "inputs": {"positive": ["6", 0], "negative": ["7", 0], "vae": ["39", 0],
               "width": w, "height": h, "length": length, "batch_size": 1, "start_image": ["80", 0], "end_image": ["82", 0]}}
    return P

def animate(img, p, jd, seed, cb, tag="v"):
    """Bild -> Video (Wan 2.2 I2V 14B, 4 Schritte). Mit Endbild: Übergang Start -> Ende."""
    import studio_modes as sm
    W, H = fit_size(img)
    secs = max(2.0, min(20.0, float(p.get("sekunden") or 5)))
    motion = en(p.get("beschreibung") or "", cb)
    cam = CAMERA.get(p.get("kamera") or "ruhig", CAMERA["ruhig"])
    text = ", ".join(x for x in (motion, cam, "high quality, natural motion") if x)
    start = jd / f"{tag}_start.png"; fit_image(img, W, H, start)
    if p.get("endbild"):
        secs = min(secs, 5.0)
        L = sm.r4(int(secs * sm.FPS) + 1)
        a, b = f"fs_{jd.name}_{tag}_a.png", f"fs_{jd.name}_{tag}_b.png"
        shutil.copy(start, COMFY_IN / a); fit_image(p["endbild"], W, H, COMFY_IN / b)
        log(f"Übergang vom Start- zum Endbild ({secs:.0f} s) wird berechnet", cb)
        e = sc.comfy_run(flf_prompt(a, b, text, L, seed, W, H, f"filmstudio/{jd.name}_{tag}"), progress=cb, label="Video")
        v = [x for x in sc.find_outputs(e) if x.suffix == ".mp4"]
        if not v: raise RuntimeError("Kein Video von ComfyUI")
        frames = sm.read_frames(v[0])
    else:
        n = int(secs * sm.FPS) + 1
        log(f"Video wird berechnet ({secs:.0f} s, {W}x{H})", cb)
        frames = sm.i2v_long(str(start), text, n, seed, W, H, jd, tag, cb)
    out = jd / f"{tag}.mp4"; sm.write_video(frames, out, sm.FPS); return out

# ---------- Aktionen ----------
def a_foto_video(p, jd, seed, cb):
    return animate(need(p.get("bild"), "ein Foto"), p, jd, seed, cb)

def a_text_video(p, jd, seed, cb):
    import images
    idee = (p.get("idee") or "").strip()
    if not idee: raise ValueError("Bitte beschreiben, was zu sehen sein soll")
    aspect = p.get("aspect") or "9:16"
    figs = []
    if p.get("figuren"):
        import figuren
        figs = [f for f in (figuren.get(x) for x in p["figuren"]) if f]
    log("Startbild wird gemalt", cb)
    img = jd / "startbild.png"
    images.gen_image(en(idee, cb), img, p.get("style") or "Realistisch", aspect, seed, figs[0] if figs else None,
                     face_fix=bool(p.get("face_fix")), cb=cb, tag=f"{jd.name}_start")
    q = dict(p); q.setdefault("beschreibung", idee)
    return animate(str(img), q, jd, seed + 1, cb)

def a_foto_spricht(p, jd, seed, cb):
    import studio_modes as sm
    img = need(p.get("bild"), "ein Foto")
    aud = voice_audio(p, jd, cb, seed)
    W, H = fit_size(img); dur = sc.wav_duration(str(aud))
    if dur > 60: raise ValueError("Bitte höchstens 60 Sekunden Ton")
    frames = None
    if (p.get("engine") or "qualitaet") == "schnell":
        try:
            import lipsync_fast
            log("Lippensync (Schnell, LatentSync)", cb)
            v = lipsync_fast.still_talk(img, str(aud), jd / "ls.mp4", W, H, cb)
            frames = sm.read_frames(v); fps = sc.FPS_TALK
        except Exception as e:
            log(f"Schnell-Modus klappt hier nicht ({str(e)[:140]}) – nehme Qualität", cb)
    if frames is None:
        log("Lippensync (Qualität, InfiniteTalk) – dauert etwas", cb)
        sc.comfy_free()
        still = jd / "talk_still.png"; fit_image(img, W, H, still)
        name = f"fs_{jd.name}_talk.png"; shutil.copy(still, COMFY_IN / name)
        awav = f"fs_{jd.name}_talk.wav"; shutil.copy(aud, COMFY_IN / awav)
        needed = int(math.ceil(dur * sc.FPS_TALK)) + 1
        text = en(p.get("beschreibung") or "", cb) or "A person talks to the camera, natural lip movement, static camera."
        P = sc.build_talk_prompt(name, awav, None, None, None, text, W - W % 16, H - H % 16, sc.segment_plan(needed), seed,
                                 prefix=f"filmstudio/{jd.name}_talk", two_speakers=False)
        e = sc.comfy_run(P, progress=cb, label="Sprechen")
        v = [x for x in sc.find_outputs(e) if x.suffix == ".mp4"][0]
        frames = sm.read_frames(v)[:needed]; fps = sc.FPS_TALK
    out = jd / "spricht.mp4"; sm.mux(frames, str(aud), str(out), fps); return out

FUN_NEG = None
def fun_prompt(ref, ctrl, text, length, seed, w, h, prefix):
    import studio_modes as sm
    return {
        "90": {"class_type": "CLIPLoader", "inputs": {"clip_name": sc.TEXT_ENC, "type": "wan", "device": "default"}},
        "91": {"class_type": "CLIPTextEncode", "inputs": {"text": sm.NEG, "clip": ["90", 0]}},
        "92": {"class_type": "CLIPTextEncode", "inputs": {"text": text, "clip": ["90", 0]}},
        "93": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
        "94": {"class_type": "LoadImage", "inputs": {"image": ref}},
        "95": {"class_type": "LoadVideo", "inputs": {"file": ctrl}},
        "96": {"class_type": "GetVideoComponents", "inputs": {"video": ["95", 0]}},
        "97": {"class_type": "ImageScale", "inputs": {"image": ["96", 0], "upscale_method": "bilinear", "width": w, "height": h, "crop": "center"}},
        "97b": {"class_type": "ImageBlur", "inputs": {"image": ["97", 0], "blur_radius": 2, "sigma": 1.0}},
        "98": {"class_type": "Canny", "inputs": {"image": ["97b", 0], "low_threshold": 0.15, "high_threshold": 0.45}},
        "99": {"class_type": "Wan22FunControlToVideo", "inputs": {"positive": ["92", 0], "negative": ["91", 0], "vae": ["93", 0], "width": w, "height": h,
               "length": length, "batch_size": 1, "ref_image": ["94", 0], "control_video": ["98", 0]}},
        "100": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_fun_control_high_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "101": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_fun_control_low_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "102": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["100", 0], "lora_name": "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", "strength_model": 1.0}},
        "103": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["101", 0], "lora_name": "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", "strength_model": 1.0}},
        "104": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["102", 0], "shift": 8.0}},
        "105": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["103", 0], "shift": 8.0}},
        "106": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["104", 0], "add_noise": "enable", "noise_seed": seed, "steps": 4, "cfg": 1.0,
                "sampler_name": "euler", "scheduler": "simple", "positive": ["99", 0], "negative": ["99", 1], "latent_image": ["99", 2],
                "start_at_step": 0, "end_at_step": 2, "return_with_leftover_noise": "enable"}},
        "107": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["105", 0], "add_noise": "disable", "noise_seed": 0, "steps": 4, "cfg": 1.0,
                "sampler_name": "euler", "scheduler": "simple", "positive": ["99", 0], "negative": ["99", 1], "latent_image": ["106", 0],
                "start_at_step": 2, "end_at_step": 4, "return_with_leftover_noise": "disable"}},
        "108": {"class_type": "VAEDecode", "inputs": {"samples": ["107", 0], "vae": ["93", 0]}},
        "109": {"class_type": "CreateVideo", "inputs": {"images": ["108", 0], "fps": 16.0}},
        "110": {"class_type": "SaveVideo", "inputs": {"video": ["109", 0], "filename_prefix": prefix, "format": "auto", "codec": "auto"}},
    }

def a_video_stil(p, jd, seed, cb):
    """Bewegung aus dem eigenen Video bleibt, Aussehen wird neu (Wan 2.2 Fun Control + Kanten)"""
    import images, studio_modes as sm
    src = need(p.get("video"), "ein Video")
    dur, sw, sh, fps, has_a = probe(src)
    secs = max(1.0, min(float(p.get("max_seconds") or 5), 15.0, dur or 5))
    W, H = (480, 832) if sw < sh * 0.8 else ((832, 480) if sw > sh * 1.25 else (624, 624))
    first = jd / "erstes_bild.png"; ff("-i", str(src), "-frames:v", "1", str(first))
    look = en(p.get("beschreibung") or "", cb)
    if p.get("stilbild"):
        ref = jd / "stil_ref.png"; fit_image(p["stilbild"], W, H, ref)
    else:
        log("Neues Aussehen für das erste Bild wird gemalt", cb)
        ref = jd / "stil_ref.png"
        images.gen_image(look or "the same scene", ref, p.get("style") or "Comic", aspect_of(W, H), seed,
                         {"bild": str(first), "prompt": look}, ref_weight=0.7, cb=cb, tag=f"{jd.name}_stil")
        fit_image(ref, W, H, ref)
    refname = f"fs_{jd.name}_ref.png"; shutil.copy(ref, COMFY_IN / refname)
    style_txt = images.STYLES.get(p.get("style") or "Comic", ("", ""))[0]
    text = ", ".join(x for x in (look, style_txt, "smooth natural motion") if x)
    chunks = []; t = 0.0; k = 0; CH = 81 / 16.0
    while t < secs - 0.2:
        d = min(CH, secs - t); n = sm.r4(int(d * 16))
        cname = f"fs_{jd.name}_ctl{k}.mp4"
        ff("-ss", f"{t:.3f}", "-t", f"{n/16:.3f}", "-i", str(src), "-an", "-vf", f"fps=16,scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}",
           "-c:v", "libx264", "-crf", "16", str(COMFY_IN / cname))
        log(f"Umstylen Teil {k+1}/{math.ceil(secs/CH)}", cb)
        e = sc.comfy_run(fun_prompt(refname, cname, text, n, seed + k, W, H, f"filmstudio/{jd.name}_stil{k}"), progress=cb, label="Umstylen")
        v = [x for x in sc.find_outputs(e) if x.suffix in (".mp4", ".webm", ".mkv") and "input" not in [q.lower() for q in x.parts]]
        if not v: raise RuntimeError("Kein Video von ComfyUI")
        chunks.append(v[0]); t += n / 16.0; k += 1
    vid = jd / "stil_video.mp4"
    inp = []
    for c in chunks: inp += ["-i", str(c)]
    fc = "".join(f"[{i}:v]fps=16,scale={W}:{H},setsar=1,format=yuv420p[v{i}];" for i in range(len(chunks))) + \
         "".join(f"[v{i}]" for i in range(len(chunks))) + f"concat=n={len(chunks)}:v=1:a=0[v]"
    ff(*inp, "-filter_complex", fc, "-map", "[v]", "-c:v", "libx264", "-crf", "16", str(vid))
    out = jd / "stil.mp4"
    if has_a and p.get("keep_audio", True):
        ff("-i", str(vid), "-i", str(src), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-shortest", str(out))
    else:
        ff("-i", str(vid), "-map", "0:v", "-c:v", "copy", str(out))
    return out

def a_video_besser(p, jd, seed, cb):
    import postfx
    src = need(p.get("video"), "ein Video")
    norm = jd / "eingang.mp4"
    ff("-i", str(src), "-vf", "format=yuv420p,setsar=1,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-b:a", "192k", str(norm))
    mult = int(p.get("rife_mult") or 2); up = bool(p.get("hochskalieren", True))
    dur, w, h, fps, _ = probe(norm)
    if fps * mult > 61: mult = max(1, int(60 // fps))
    if up and min(w, h) >= 1080: up = False; log("Video ist schon 1080p – nur flüssiger", cb)
    if mult <= 1 and not up: raise ValueError("Video ist schon 1080p und flüssig genug")
    log(("Hochskalieren auf 1080p" if up else "") + (" · " if up and mult > 1 else "") + (f"{mult}× flüssiger ({fps:.0f} → {fps*mult:.0f} Bilder/s)" if mult > 1 else ""), cb)
    out = jd / "besser.mp4"; postfx.enhance_clip(str(norm), str(out), mult, up, cb); return out

def a_video_laenger(p, jd, seed, cb):
    import studio_modes as sm
    src = need(p.get("video"), "ein Video")
    dur, sw, sh, fps, has_a = probe(src)
    last = jd / "letztes_bild.png"; ff("-sseof", "-0.2", "-i", str(src), "-frames:v", "1", "-update", "1", str(last))
    if not last.exists(): sm.last_frame(src, str(last))
    ext = animate(str(last), p, jd, seed, cb, tag="weiter")
    tw, th = sw - sw % 2, sh - sh % 2
    out = jd / "laenger.mp4"
    v = (f"[0:v]fps=24,scale={tw}:{th},setsar=1,format=yuv420p[a];[1:v]fps=24,scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},setsar=1,format=yuv420p[b];"
         f"[a][b]concat=n=2:v=1:a=0[v]")
    if has_a:
        ff("-i", str(src), "-i", str(ext), "-filter_complex", v + ";[0:a]aresample=48000,apad[aa]", "-map", "[v]", "-map", "[aa]",
           "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-shortest", str(out))
    else:
        ff("-i", str(src), "-i", str(ext), "-filter_complex", v, "-map", "[v]", "-c:v", "libx264", "-crf", "16", str(out))
    return out

def a_lipsync(p, jd, seed, cb):
    import engines
    src = need(p.get("video"), "ein Video")
    aud = voice_audio(p, jd, cb, seed)
    norm = jd / "eingang.mp4"
    ff("-i", str(src), "-an", "-vf", "fps=25,format=yuv420p,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-crf", "15", str(norm))
    a16 = to_wav(aud, jd / "ton16.wav", 16000)
    out = jd / "lipsync.mp4"
    engines.latentsync(str(norm), str(a16), str(out), cb, steps=30 if p.get("quality") == "standard" else 20)
    fin = jd / "lipsync_ton.mp4"
    ff("-i", str(out), "-i", str(aud), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-shortest", str(fin))
    return fin

def a_untertitel(p, jd, seed, cb):
    import postfx
    src = need(p.get("video"), "ein Video")
    words = postfx.transcribe_words(src, jd, cb)
    if not words: raise RuntimeError("Keine Sprache erkannt")
    srt = postfx.write_srt(words, jd / "untertitel.srt")
    if p.get("art") == "datei":
        out = jd / "kopie.mp4"; shutil.copy(src, out)
    else:
        log("Untertitel werden eingebrannt", cb)
        norm = jd / "eingang.mp4"
        ff("-i", str(src), "-vf", "format=yuv420p,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-b:a", "192k", str(norm))
        out = jd / "mit_untertiteln.mp4"; postfx.burn_tiktok(str(norm), words, str(out), cb)
    return out, {"srt": str(srt)}

def a_fertig(p, jd, seed, cb):
    src = need(p.get("video"), "ein Video")
    out = jd / "eingang.mp4"
    ff("-i", str(src), "-vf", "format=yuv420p,setsar=1,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-crf", "16", "-c:a", "aac", "-b:a", "192k", str(out))
    return out

def a_bild_besser(p, jd, seed, cb):
    import images
    from PIL import Image
    src = need(p.get("bild"), "ein Bild")
    w, h = Image.open(src).size; f = 2
    while max(w, h) * f > 4096 and f > 1: f -= 1
    if f <= 1: raise ValueError("Bild ist schon sehr groß")
    log(f"Bild wird vergrößert ({w}x{h} → {w*f}x{h*f})", cb)
    out = jd / "gross.png"; images._upscale_file(src, out, w * f, h * f); return out

def a_bild_stil(p, jd, seed, cb):
    import images
    src = need(p.get("bild"), "ein Foto")
    from PIL import Image
    w, h = Image.open(src).size; aspect = p.get("aspect") or aspect_of(w, h)
    look = en(p.get("beschreibung") or "", cb) or "portrait"
    n = max(1, min(8, int(p.get("anzahl") or 2))); res = []
    for i in range(1, n + 1):
        log(f"Bild {i}/{n} wird gemalt", cb)
        dst = jd / f"stil_{i:02d}.png"
        images.gen_image(look, dst, p.get("style") or "Comic", aspect, seed + i, {"bild": src, "prompt": look},
                         ref_weight=float(p.get("staerke") or 0.75), face_fix=bool(p.get("face_fix")), cb=cb, tag=f"{jd.name}_{i}")
        res.append(str(dst))
    return res

def a_sprache(p, jd, seed, cb):
    text = (p.get("text") or "").strip()
    if not text: raise ValueError("Bitte Text eingeben")
    w = jd / "sprache.wav"; speak(text, p.get("voice"), w, seed, p.get("speed"), cb)
    return w

def a_geraeusch(p, jd, seed, cb):
    import engines
    txt = en(p.get("beschreibung") or "", cb)
    if not txt: raise ValueError("Bitte das Geräusch beschreiben")
    secs = max(1.0, min(10.0, float(p.get("sekunden") or 6)))
    out = jd / "geraeusch.wav"; engines.mmaudio_text(txt, secs, str(out), cb); return out

def a_transkript(p, jd, seed, cb):
    import engines, postfx
    src = need(p.get("datei"), "eine Audio- oder Videodatei")
    wav = to_wav(src, jd / "ton16.wav", 16000)
    words = [{"w": x["word"].strip(), "s": float(x["start"]), "e": float(x["end"])}
             for x in engines.whisper_words(str(wav), cb, p.get("sprache") or "de") if x["word"].strip()]
    if not words: raise RuntimeError("Keine Sprache erkannt")
    srt = postfx.write_srt(words, jd / "text.srt", max_words=10)
    txt = jd / "text.txt"
    import re
    s = " ".join(w["w"] for w in words); s = re.sub(r"([.!?]) ", r"\1\n", s)
    txt.write_text(s, encoding="utf-8")
    return txt, {"srt": str(srt), "text": s[:20000]}

ACTIONS = {k: globals()["a_" + k] for k in TOOLS}

def run(p, name, jd, seed, cb, opts=None):
    """führt eine Aktion aus und kopiert das Ergebnis in den Ausgabe-Ordner. Rückgabe: (pfad, art, extras)"""
    a = p.get("aktion")
    if a not in ACTIONS: raise ValueError(f"Unbekanntes Werkzeug: {a}")
    label, kind, _ = TOOLS[a]
    seed = seed if seed is not None else random.randint(1, 10**9)
    log(f"Werkzeug: {label}", cb)
    r = ACTIONS[a](p, jd, seed, cb)
    extras = {}
    if isinstance(r, tuple): r, extras = r
    if kind == "bild":
        folder = OUT_DIR / "Bilder" / name; folder.mkdir(parents=True, exist_ok=True)
        lst = r if isinstance(r, list) else [r]; res = []
        for i, x in enumerate(lst, 1):
            d = folder / (f"bild_{i:02d}.png" if len(lst) > 1 else f"{name}.png"); shutil.copy(x, d); res.append(str(d))
        extras.update({"images": res, "folder": str(folder)})
        return res[0], kind, extras
    if kind == "audio":
        out = OUT_DIR / "Ton" / f"{name}.mp3"; out.parent.mkdir(parents=True, exist_ok=True)
        ff("-i", str(r), "-c:a", "libmp3lame", "-b:a", "192k", str(out))
        return str(out), kind, extras
    if kind == "text":
        out = OUT_DIR / "Texte" / f"{name}.txt"; out.parent.mkdir(parents=True, exist_ok=True); shutil.copy(r, out)
        if extras.get("srt"): shutil.copy(extras["srt"], out.with_suffix(".srt")); extras["srt"] = str(out.with_suffix(".srt"))
        return str(out), kind, extras
    # Video: optional flüssiger/hochskalieren (Experte)
    o = opts or {}
    if a not in ("video_besser",) and (int(o.get("rife") or 1) > 1 or o.get("upscale")):
        import postfx
        d = jd / "hq.mp4"; log("Nachbearbeitung (Experte)", cb)
        postfx.enhance_clip(str(r), str(d), int(o.get("rife") or 1), bool(o.get("upscale")), cb); r = d
    return str(r), kind, extras
