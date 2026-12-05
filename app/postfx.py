# -*- coding: utf-8 -*-
"""Nachbearbeitung: RIFE-Zwischenbilder, Real-ESRGAN-Hochskalierung, Whisper-Untertitel (TikTok-Stil/SRT), CapCut-Export."""
import json, os, re, shutil, subprocess, time
from pathlib import Path
import studio_core as sc
from studio_core import log, ff, NO_WIN

UPSCALE_MODEL = "RealESRGAN_x2plus.pth"
RIFE_CKPT = "rife49.pth"
CAPCUT_PY = r"C:\AI\filmstudio\capcut_venv\Scripts\python.exe"
CAPCUT_SCRIPT = str(Path(__file__).resolve().parent / "capcut_export.py")
FONT = next((f for f in [r"C:\Windows\Fonts\seguibl.ttf", r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
             if os.path.exists(f)), None)

def probe(path):
    import av
    c = av.open(str(path)); v = c.streams.video[0]
    n = v.frames or sum(1 for _ in c.decode(video=0))
    fps = float(v.average_rate); w, h = v.width, v.height
    c.close()
    return n, fps, w, h

def target_size(w, h):
    r = w / h
    for tw, th in ((1080, 1920), (1920, 1080), (1080, 1080)):   # Standardformate (Mittelausschnitt, keine Verzerrung)
        if abs(r - tw / th) / (tw / th) < 0.03:
            return tw, th
    s = 1080 / min(w, h)
    return int(round(w * s / 2) * 2), int(round(h * s / 2) * 2)

def enhance_prompt(path, skip, cap, mult, upscale, tw, th, prefix):
    P = {"1": {"class_type": "VHS_LoadVideoPath", "inputs": {"video": str(path), "force_rate": 0, "custom_width": 0, "custom_height": 0,
               "frame_load_cap": cap, "skip_first_frames": skip, "select_every_nth": 1, "format": "None"}}}
    img = ["1", 0]
    if mult > 1:
        P["2"] = {"class_type": "RIFE VFI", "inputs": {"ckpt_name": RIFE_CKPT, "frames": img, "clear_cache_after_n_frames": 10,
                  "multiplier": mult, "fast_mode": True, "ensemble": True, "scale_factor": 1.0, "dtype": "float32",
                  "torch_compile": False, "batch_size": 1}}
        img = ["2", 0]
    if upscale:
        P["3"] = {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALE_MODEL}}
        P["4"] = {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["3", 0], "image": img}}
        P["5"] = {"class_type": "ImageScale", "inputs": {"image": ["4", 0], "upscale_method": "lanczos", "width": tw, "height": th, "crop": "center"}}
        img = ["5", 0]
    P["9"] = {"class_type": "VHS_VideoCombine", "inputs": {"images": img, "frame_rate": 30, "loop_count": 0, "filename_prefix": prefix,
              "format": "video/h264-mp4", "pix_fmt": "yuv420p", "crf": 14, "save_metadata": False, "trim_to_audio": False,
              "pingpong": False, "save_output": True}}
    return P

def enhance_clip(src, dst, mult=1, upscale=False, cb=None, chunk=40):
    """RIFE (mult x fps) und/oder Hochskalierung auf 1080p, stueckweise (RAM-schonend); Ton bleibt erhalten"""
    import av
    n, fps, w, h = probe(src)
    tw, th = target_size(w, h) if upscale else (w, h)
    out_fps = fps * mult
    tmpv = str(dst) + ".v.mp4"
    oc = av.open(tmpv, "w"); st = oc.add_stream("libx264", rate=round(out_fps))
    st.width, st.height, st.pix_fmt = tw, th, "yuv420p"; st.options = {"crf": "16", "preset": "medium"}
    s = 0; k = 0
    while s < n - (1 if mult > 1 else 0):
        if mult > 1:
            c = min(chunk, n - 1 - s) + 1
        else:
            c = min(chunk, n - s)
        e = sc.comfy_run(enhance_prompt(src, s, c, mult, upscale, tw, th, f"filmstudio/enh_{Path(dst).stem}_{k}"),
                         progress=cb, label=f"Nachbearbeitung {Path(src).stem} Teil {k+1}")
        part = [p for p in sc.find_outputs(e) if p.suffix == ".mp4"][0]
        ic = av.open(str(part)); frames = list(ic.decode(video=0)); ic.close()
        last_chunk = (s + c >= n)
        if mult > 1 and not last_chunk:
            frames = frames[:-1]
        for f in frames:
            arr = f.to_ndarray(format="rgb24")
            if arr.shape[1] != tw or arr.shape[0] != th:
                from PIL import Image
                import numpy as np
                arr = np.array(Image.fromarray(arr).resize((tw, th), Image.Resampling.LANCZOS))
            for p in st.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")): oc.mux(p)
        try: os.remove(part)
        except Exception: pass
        s += (c - 1) if mult > 1 else c; k += 1
    for p in st.encode(): oc.mux(p)
    oc.close()
    ff("-i", tmpv, "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:v", "copy", "-c:a", "copy", "-shortest", str(dst))
    os.remove(tmpv)
    return dst

# ---------------- Untertitel ----------------
def words_from_script(segments):
    """Ersatz ohne Spracherkennung: Wörter gleichmäßig nach Textlänge über bekannte Abschnitte verteilen.
    segments: [(text, start_s, dauer_s)]"""
    words = []
    for text, st, dur in segments:
        ws = [w for w in (text or "").split() if w.strip()]
        if not ws or dur <= 0: continue
        tot = sum(len(w) + 1 for w in ws); t = st + 0.05; usable = max(0.3, dur - 0.3)
        for w in ws:
            d = usable * (len(w) + 1) / tot
            words.append({"w": w, "s": t, "e": t + d * 0.92}); t += d
    return words

def transcribe_words(media, workdir, cb=None, segments=None):
    wav = Path(workdir) / "subs_audio.wav"
    ff("-i", str(media), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav))
    words = []
    try:
        import engines
        if engines.status().get("whisper"):
            sc.comfy_free()
            words = [{"w": x["word"].strip(), "s": float(x["start"]), "e": float(x["end"])} for x in engines.whisper_words(str(wav), cb) if x["word"].strip()]
    except Exception as e:
        log(f"Spracherkennung (eigene) fehlgeschlagen: {str(e)[:150]}", cb)
    if not words and sc.vs_alive():
        try:
            p = subprocess.run(["curl.exe", "-s", "-F", f"file=@{wav}", "-F", "model=whisper-1", "-F", "language=de",
                                "-F", "response_format=verbose_json", "-F", "timestamp_granularities[]=word", "-m", "240",
                                sc.VS + "/v1/audio/transcriptions"], capture_output=True, text=True, encoding="utf-8", creationflags=NO_WIN)
            data = json.loads(p.stdout)
            words = [{"w": x["word"].strip(), "s": float(x["start"]), "e": float(x["end"])} for x in data.get("words", []) if x["word"].strip()]
        except Exception:
            words = []
    if not words and segments:
        words = words_from_script(segments)
        log("Untertitel aus dem Skript-Text erstellt (ohne Spracherkennung)", cb)
    log(f"Untertitel: {len(words)} Wörter", cb)
    return words

def group_words(words, max_words=3, max_gap=0.6):
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["s"] - cur[-1]["e"] > max_gap):
            groups.append(cur); cur = []
        cur.append(w)
        if re.search(r"[.!?,;:]$", w["w"]):
            groups.append(cur); cur = []
    if cur: groups.append(cur)
    return groups

def fmt_ts(t):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def write_srt(words, path, max_words=6):
    groups = group_words(words, max_words=max_words, max_gap=0.8)
    with open(path, "w", encoding="utf-8") as f:
        prev_end = 0.0
        for i, g in enumerate(groups, 1):
            st = max(g[0]["s"], prev_end + 0.01)
            en = g[-1]["e"] + 0.15
            if i < len(groups): en = min(en, groups[i][0]["s"] - 0.02)
            en = max(en, st + 0.2)
            prev_end = en
            f.write(f"{i}\n{fmt_ts(st)} --> {fmt_ts(en)}\n{' '.join(x['w'] for x in g)}\n\n")
    return path

def burn_tiktok(src, words, dst, cb=None):
    """Grosse, fette Untertitel mit Hervorhebung des aktuellen Wortes (TikTok-Stil)"""
    import av, numpy as np
    from PIL import Image, ImageDraw, ImageFont
    groups = group_words(words)
    spans = []
    for i, g in enumerate(groups):
        end = g[-1]["e"] + 0.25
        if i + 1 < len(groups): end = min(end, groups[i + 1][0]["s"])
        spans.append((g[0]["s"], end, g))
    ic = av.open(str(src)); vs = ic.streams.video[0]; fps = float(vs.average_rate); W, H = vs.width, vs.height
    portrait = H > W
    size = int((W * 0.085) if portrait else (H * 0.075))
    font = ImageFont.truetype(FONT, size) if FONT else ImageFont.load_default()
    ybase = int(H * (0.70 if portrait else 0.80))
    tmpv = str(dst) + ".v.mp4"
    oc = av.open(tmpv, "w"); st = oc.add_stream("libx264", rate=round(fps)); st.width, st.height, st.pix_fmt = W, H, "yuv420p"
    st.options = {"crf": "18", "preset": "veryfast"}; st.thread_type = "AUTO"
    si = 0; ntot = max(1, vs.frames or (int(float(vs.duration * vs.time_base) * fps) if vs.duration else 1800)); lastp = -1
    for idx, fr in enumerate(ic.decode(video=0)):
        t = idx / fps
        pc = min(4, int(idx * 100 / ntot) // 20)
        if pc != lastp and cb: lastp = pc; log(f"Untertitel werden eingebrannt ({min(100, pc * 20)} %)", cb)
        while si < len(spans) and spans[si][1] <= t: si += 1
        if si < len(spans) and spans[si][0] <= t < spans[si][1]:
            g = spans[si][2]
            im = fr.to_image(); d = ImageDraw.Draw(im)
            toks = [x["w"].upper() for x in g]
            space = d.textlength(" ", font=font)
            widths = [d.textlength(tk, font=font) for tk in toks]
            # Zeilen umbrechen
            lines, cur, cw = [], [], 0
            for j, wd in enumerate(widths):
                if cur and cw + space + wd > W * 0.9: lines.append(cur); cur, cw = [], 0
                cw += (space if cur else 0) + wd; cur.append(j)
            lines.append(cur)
            y = ybase - (len(lines) - 1) * int(size * 1.15) // 2
            for ln in lines:
                lw = sum(widths[j] for j in ln) + space * (len(ln) - 1); x = (W - lw) / 2
                for j in ln:
                    active = g[j]["s"] <= t < g[j]["e"] + 0.05
                    d.text((x, y), toks[j], font=font, fill=(255, 226, 0) if active else (255, 255, 255),
                           stroke_width=max(3, size // 10), stroke_fill=(0, 0, 0))
                    x += widths[j] + space
                y += int(size * 1.15)
            arr = np.array(im)
            for p in st.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")): oc.mux(p)
        else:
            f2 = av.VideoFrame.from_ndarray(fr.to_ndarray(format="rgb24"), format="rgb24")
            for p in st.encode(f2): oc.mux(p)
    for p in st.encode(): oc.mux(p)
    oc.close(); ic.close()
    ff("-i", tmpv, "-i", str(src), "-map", "0:v", "-map", "1:a?", "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart", str(dst))
    os.remove(tmpv)
    return dst

# ---------------- CapCut ----------------
def capcut_drafts_dir():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local"), "CapCut", "User Data", "Projects", "com.lveditor.draft")

def capcut_export(clips, name, width, height, fps, srt=None, cb=None):
    if not os.path.exists(CAPCUT_PY): raise RuntimeError("CapCut-Export nicht installiert")
    man = Path(clips[0]).parent / "capcut_manifest.json"
    cover = Path(clips[0]).parent / "capcut_cover.jpg"
    try:
        ff("-ss", "0.5", "-i", str(clips[0]), "-frames:v", "1", str(cover))
    except Exception:
        cover = None
    json.dump({"name": name, "width": width, "height": height, "fps": int(round(fps)) if fps else 30,
               "clips": [{"path": str(c)} for c in clips], "srt": str(srt) if srt else None, "drafts_dir": capcut_drafts_dir(),
               "cover": str(cover) if cover else None},
              open(man, "w", encoding="utf-8"), ensure_ascii=False)
    p = subprocess.run([CAPCUT_PY, CAPCUT_SCRIPT, str(man)], capture_output=True, text=True, encoding="utf-8", creationflags=NO_WIN)
    if p.returncode != 0: raise RuntimeError("CapCut-Export: " + p.stderr[-800:])
    res = json.loads(p.stdout.strip().splitlines()[-1])
    log(f"CapCut-Entwurf angelegt: {res['draft']}", cb)
    return res

# ---------------- Gesamter Abschluss ----------------
def finish(clips, out_mp4, opts, job_dir, cb=None, title="Filmstudio"):
    """opts: {rife: 1|2, upscale: bool, subs: 'aus'|'einbrennen'|'capcut'|'beides', capcut: bool}"""
    opts = opts or {}
    job_dir = Path(job_dir)
    mult = int(opts.get("rife") or 1); up = bool(opts.get("upscale"))
    if mult > 1 or up:
        enh = []
        for i, c in enumerate(clips, 1):
            log(f"Nachbearbeitung Clip {i}/{len(clips)}" + (" · Hochskalieren" if up else "") + (f" · {mult}x Bilder" if mult > 1 else ""), cb)
            d = job_dir / (Path(c).stem + "_hq.mp4"); enhance_clip(c, d, mult, up, cb); enh.append(d)
        clips = enh
    n, fps, w, h = probe(clips[0])
    tmp = job_dir / "final_raw.mp4"
    sc.concat_clips(clips, str(tmp), fps=round(fps), width=w, height=h)
    subs = opts.get("subs") or "aus"
    srt = None
    if subs != "aus":
        words = transcribe_words(tmp, job_dir, cb, segments=opts.get("segments"))
        srt = write_srt(words, job_dir / "untertitel.srt")
        shutil.copy(srt, str(Path(out_mp4).with_suffix(".srt")))
        if subs in ("einbrennen", "beides"):
            log("Untertitel werden eingebrannt", cb)
            burn_tiktok(tmp, words, out_mp4, cb)
        else:
            shutil.copy(tmp, out_mp4)
    else:
        shutil.copy(tmp, out_mp4)
    if opts.get("capcut"):
        try:
            capcut_export(clips, Path(out_mp4).stem, w, h, fps, srt if subs in ("capcut", "beides") else None, cb)
        except Exception as e:
            log(f"CapCut-Export fehlgeschlagen (MP4 ist trotzdem fertig): {e}", cb)
    return out_mp4
