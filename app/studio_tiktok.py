# -*- coding: utf-8 -*-
"""TikTok-60s: Idee -> Skript -> Sprecher -> 10-12 Bilder mit Einblendungen -> Zoom-Diashow -> Untertitel -> 1080x1920."""
import json, random, time
from pathlib import Path
import studio_core as sc
import studio_modes as sm
from studio_core import log, WORK

def make(p, out_mp4, job_name, seed=None, progress=None, opts=None):
    import images, figuren, postfx
    jd = WORK / job_name; jd.mkdir(parents=True, exist_ok=True)
    seed = seed if seed is not None else random.randint(1, 2**30)
    style = p.get("style") or "Comic"; aspect = p.get("aspect") or "9:16"
    fig_names = p.get("figuren") or []
    figs = [figuren.get(n) for n in fig_names]; figs = [f for f in figs if f]
    n_img = max(4, min(16, int(p.get("n_bilder") or 10)))
    script = p.get("script")
    if not script or not script.get("abschnitte"):
        import llm
        log("Skript-Assistent schreibt das Skript…", progress)
        script = llm.tiktok(p.get("idee") or p.get("title") or "Ein lustiges Video", n_img, int(p.get("sekunden") or 45),
                            figuren.text_for(fig_names), p.get("ton") or "trocken-dokumentarisch, witzig")
        log(f"Skript fertig: „{script.get('titel','')}“ ({len(script['abschnitte'])} Abschnitte)", progress)
    json.dump(script, open(jd / "skript.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    secs = script["abschnitte"]
    voice = p.get("voice") or (figs[0].get("voice") if figs and figs[0].get("voice") else None)
    # 1) Sprecher
    if not str(voice or "").startswith("cb:") and not sc.vs_start(): raise RuntimeError("VoiceStudio nicht erreichbar")
    wavs, durs = [], []
    for i, a in enumerate(secs, 1):
        log(f"Sprecher {i}/{len(secs)}", progress)
        w = jd / f"vo_{i:02d}.wav"
        d = sc.tts(a["text"], voice, w, seed=seed, speed=float(p.get("speed") or 1.0)); wavs.append(w); durs.append(d + 0.25)
    sc.vs_unload(progress); sc.comfy_free()
    # 2) Bilder
    imgs = []
    for i, a in enumerate(secs, 1):
        log(f"Bild {i}/{len(secs)}: {a.get('einblendung') or a['text'][:40]}", progress)
        raw = jd / f"bild_{i:02d}.png"
        fig = figs[(i - 1) % len(figs)] if figs else None
        if not raw.exists():
            images.gen_image(a.get("bild") or a["text"], raw, style, aspect, seed + i, fig, face_fix=bool(p.get("face_fix")), cb=progress,
                             tag=f"{job_name}_b{i:02d}")
        final = jd / f"bild_{i:02d}_txt.png"
        if a.get("einblendung") and p.get("overlays", True):
            images.overlay_text(raw, final, a["einblendung"], pos="oben")
        else:
            final = raw
        imgs.append(final)
    # 3) Diashow mit Zoom
    log("Diashow wird geschnitten", progress)
    W, H = images.SIZES.get(aspect, images.SIZES["9:16"])[2:]
    fps = 30; clips = []
    for i, (im, d) in enumerate(zip(imgs, durs), 1):
        n = max(8, int(round(d * fps)))
        log(f"Diashow: Szene {i}/{len(imgs)} wird geschnitten", progress)
        frames = sm.ken_burns(str(im), n, W, H, variant=i)
        c = jd / f"clip_{i:02d}.mp4"
        sm.mux(frames, str(wavs[i - 1]), str(c), fps=fps); clips.append(str(c))
    o = dict(opts or {}); o.setdefault("subs", "einbrennen")
    t0 = 0.0; segs = []
    for a, d in zip(secs, durs):
        segs.append((a["text"], t0, d - 0.25)); t0 += max(8, int(round(d * fps))) / fps
    o["segments"] = segs
    postfx.finish(clips, out_mp4, o, jd, progress, title=Path(out_mp4).stem)
    script_text = " ".join(a["text"] for a in secs)
    (Path(out_mp4).with_name(Path(out_mp4).stem + "_skript.txt")).write_text(
        f"{script.get('titel','')}\n\n" + "\n".join(a["text"] for a in secs), encoding="utf-8")
    return {"titel": script.get("titel", ""), "text": script_text, "cover_src": str(imgs[0])}

def bilder(p, out_dir, job_name, seed=None, progress=None):
    """Bild-Studio: Einzelbild oder Serie"""
    import images, figuren
    seed = seed if seed is not None else random.randint(1, 2**30)
    style = p.get("style") or "Comic"; aspect = p.get("aspect") or "9:16"; n = max(1, min(24, int(p.get("anzahl") or 4)))
    prompts = [x.strip() for x in (p.get("prompts") or "").split("\n") if x.strip()]
    if not prompts:
        idee = p.get("idee") or p.get("title") or ""
        if n > 1 and idee:
            try:
                import llm
                log("Skript-Assistent erfindet Bildideen…", progress)
                prompts = llm.bild_prompts(idee, n, f"Stil: {style}")
            except Exception as e:
                log(f"Ideen-Assistent nicht verfügbar ({str(e)[:80]}) – nutze die Beschreibung", progress)
        prompts = prompts or [idee] * n
    figs = [figuren.get(x) for x in (p.get("figuren") or [])]; figs = [f for f in figs if f]
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    res = []
    for i in range(n):
        pr = prompts[i % len(prompts)]
        log(f"Bild {i+1}/{n}", progress)
        dst = out_dir / f"bild_{i+1:02d}.png"
        images.gen_image(pr, dst, style, aspect, seed + i, figs[i % len(figs)] if figs else None, face_fix=bool(p.get("face_fix")),
                         cb=progress, tag=f"{job_name}_{i}")
        if p.get("text"):
            images.overlay_text(dst, dst, p["text"])
        res.append(str(dst))
    sheet = images.contact_sheet(res, str(out_dir / "uebersicht.jpg"))
    return res, sheet
