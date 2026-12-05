# -*- coding: utf-8 -*-
"""Schneller Lippensync mit LatentSync (ByteDance) – braucht ein erkennbares Gesicht.
Bei Filzpuppen wird der Ausschnitt der sprechenden Puppe bearbeitet und zurück ins Bild gesetzt;
wird kein Gesicht erkannt, fällt das Studio automatisch auf den Qualitäts-Lippensync zurück."""
import math, time
from pathlib import Path
import numpy as np
import studio_core as sc
from studio_core import ff, log

FPS = 25

def _fit(img_path, w, h):
    from PIL import Image
    im = Image.open(img_path).convert("RGB"); sw, sh = im.size; ta = w / h
    if sw / sh > ta:
        nw = int(sh * ta); im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw / ta); im = im.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
    return im.resize((w, h), Image.Resampling.LANCZOS)

def _still_video(pil_img, secs, out):
    tmp = str(out) + ".png"; pil_img.save(tmp)
    ff("-loop", "1", "-framerate", str(FPS), "-i", tmp, "-t", f"{secs:.3f}", "-vf", "format=yuv420p", "-c:v", "libx264", "-crf", "14", str(out))
    return out

def still_talk(img, audio, out, W, H, cb=None):
    import engines
    secs = sc.wav_duration(audio)
    jd = Path(out).parent
    W2, H2 = W - W % 2, H - H % 2
    v = _still_video(_fit(img, W2, H2), secs, jd / (Path(out).stem + "_still.mp4"))
    engines.latentsync(v, audio, out, cb)
    return out

def puppet_line(idx, side, wav, job_dir, width, height, cb=None):
    import engines
    from PIL import Image
    from studio_modes import read_frames
    job_dir = Path(job_dir)
    padded = job_dir / f"ls_line{idx:02d}.wav"
    dur = sc.pad_audio(wav, padded)
    needed = int(math.ceil(dur * FPS)) + 1
    still = _fit(sc.PUPPET_STILL, width, height)
    x0, y0, x1, y1 = sc.MASK_BOXES[side]
    cx, cy = (x0 + x1) / 2 * width, (y0 + y1) / 2 * height
    side_px = int(max((x1 - x0) * width, (y1 - y0) * height) * 1.25)
    side_px = max(256, min(side_px, width, height)); side_px -= side_px % 2
    bx = int(min(max(0, cx - side_px / 2), width - side_px)); by = int(min(max(0, cy - side_px / 2), height - side_px))
    crop = still.crop((bx, by, bx + side_px, by + side_px))
    t0 = time.time()
    cv = _still_video(crop, needed / FPS, job_dir / f"ls_crop{idx:02d}.mp4")
    out_c = job_dir / f"ls_crop{idx:02d}_sync.mp4"
    engines.latentsync(cv, padded, out_c, cb)
    cf = read_frames(out_c)
    base = np.array(still)
    frames = []
    for i in range(needed):
        f = base.copy()
        c = cf[min(i, len(cf) - 1)]
        if c.shape[:2] != (side_px, side_px):
            c = np.array(Image.fromarray(c).resize((side_px, side_px)))
        f[by:by + side_px, bx:bx + side_px] = c
        frames.append(f)
    from studio_modes import write_video
    raw = job_dir / f"ls_line{idx:02d}_raw.mp4"
    write_video(frames, raw, FPS)
    clip = job_dir / f"line{idx:02d}.mp4"
    sc.finalize_clip(raw, sc.PUPPET_STILL, padded, clip, needed, bridge=0, tag=f"{job_dir.name}_ls{idx:02d}")
    return clip, time.time() - t0, needed, None
