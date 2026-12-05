# -*- coding: utf-8 -*-
"""Kurzfilm- und Erklaervideo-Modus: TTS -> Wan 2.2 I2V / Ken-Burns / Lippensync -> Schnitt."""
import math, os, random, re, shutil, time, json
from pathlib import Path
import studio_core as sc
from studio_core import log, ff, COMFY_IN, WORK

FPS = 24
NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，"
       "多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走, "
       "morphing, warped faces, subtitle, text overlay, watermark")
SIZES = {"9:16": (576, 1024), "16:9": (1024, 576), "1:1": (768, 768)}

def r4(n): return max(5, ((max(1, n) - 1 + 3) // 4) * 4 + 1)

# ---------- Wan 2.2 I2V (start frame only) ----------
def i2v_prompt(image, text, length, seed, width, height, shift=8.0, prefix="filmstudio/i2v"):
    return {
        "38": {"class_type": "CLIPLoader", "inputs": {"clip_name": sc.TEXT_ENC, "type": "wan", "device": "default"}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": text, "clip": ["38", 0]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG, "clip": ["38", 0]}},
        "39": {"class_type": "VAELoader", "inputs": {"vae_name": "wan_2.1_vae.safetensors"}},
        "80": {"class_type": "LoadImage", "inputs": {"image": image}},
        "81": {"class_type": "WanImageToVideo", "inputs": {"positive": ["6", 0], "negative": ["7", 0], "vae": ["39", 0],
               "width": width, "height": height, "length": length, "batch_size": 1, "start_image": ["80", 0]}},
        "76": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "77": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors", "weight_dtype": "default"}},
        "91": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["76", 0], "lora_name": "wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", "strength_model": 1.0}},
        "92": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["77", 0], "lora_name": "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors", "strength_model": 1.0}},
        "54": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["91", 0], "shift": shift}},
        "55": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["92", 0], "shift": shift}},
        "57": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["54", 0], "add_noise": "enable", "noise_seed": seed, "steps": 4, "cfg": 1.0,
               "sampler_name": "euler", "scheduler": "simple", "positive": ["81", 0], "negative": ["81", 1], "latent_image": ["81", 2],
               "start_at_step": 0, "end_at_step": 2, "return_with_leftover_noise": "enable"}},
        "58": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["55", 0], "add_noise": "disable", "noise_seed": 0, "steps": 4, "cfg": 1.0,
               "sampler_name": "euler", "scheduler": "simple", "positive": ["81", 0], "negative": ["81", 1], "latent_image": ["57", 0],
               "start_at_step": 2, "end_at_step": 10000, "return_with_leftover_noise": "disable"}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["58", 0], "vae": ["39", 0]}},
        "90": {"class_type": "VHS_VideoCombine", "inputs": {"images": ["8", 0], "frame_rate": FPS, "loop_count": 0, "filename_prefix": prefix,
               "format": "video/h264-mp4", "pix_fmt": "yuv420p", "crf": 12, "save_metadata": False, "trim_to_audio": False,
               "pingpong": False, "save_output": True}},
    }

def t2i_prompt(text, seed, width, height, prefix="filmstudio/bild"):
    """Bild aus Text mit Wan 2.2 TI2V 5B (1 Frame)"""
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8.0}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": sc.TEXT_ENC, "type": "wan", "device": "default"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"text": text, "clip": ["3", 0]}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": NEG + ", blurry, lowres", "clip": ["3", 0]}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
        "7": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["6", 0], "width": width, "height": height, "length": 1, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "seed": seed, "steps": 30, "cfg": 5.0, "sampler_name": "uni_pc",
              "scheduler": "simple", "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["7", 0], "denoise": 1.0}},
        "9": {"class_type": "VAEDecode", "inputs": {"samples": ["8", 0], "vae": ["6", 0]}},
        "10": {"class_type": "SaveImage", "inputs": {"images": ["9", 0], "filename_prefix": prefix}},
    }

def gen_image(text, seed, aspect, dst, progress=None):
    w, h = {"9:16": (704, 1248), "16:9": (1248, 704), "1:1": (960, 960)}[aspect]
    e = sc.comfy_run(t2i_prompt(text, seed, w, h), progress=progress, label="Bild")
    imgs = [p for p in sc.find_outputs(e, (".png",))]
    if not imgs: raise RuntimeError("Kein Bild erzeugt")
    shutil.copy(imgs[0], dst)
    return dst

def last_frame(video, dst_png):
    import av
    from PIL import Image
    c = av.open(str(video)); last = None
    for f in c.decode(video=0): last = f
    c.close()
    last.to_image().save(dst_png)
    return dst_png

def read_frames(video):
    import av
    c = av.open(str(video)); fr = [f.to_ndarray(format="rgb24") for f in c.decode(video=0)]; c.close()
    return fr

def write_video(frames, path, fps=FPS):
    import av
    h, w = frames[0].shape[:2]
    out = av.open(str(path), "w"); st = out.add_stream("libx264", rate=fps)
    st.width, st.height, st.pix_fmt = w, h, "yuv420p"; st.options = {"crf": "17", "preset": "veryfast"}
    st.thread_type = "AUTO"
    for a in frames:
        for p in st.encode(av.VideoFrame.from_ndarray(a, format="rgb24")): out.mux(p)
    for p in st.encode(): out.mux(p)
    out.close()

def i2v_long(image_path, text, n_frames, seed, width, height, job_dir, tag, progress=None):
    """Wan 2.2 I2V; laengere Szenen werden aus mehreren Stuecken verkettet (letztes Bild = naechster Start)"""
    frames = []; start = Path(image_path); k = 0
    while len(frames) < n_frames:
        need = n_frames - len(frames) + (1 if frames else 0)
        L = min(121, r4(max(need, 33)))
        name = f"fs_{job_dir.name}_{tag}_s{k}.png"
        shutil.copy(start, COMFY_IN / name)
        e = sc.comfy_run(i2v_prompt(name, text, L, seed + k, width, height, prefix=f"filmstudio/{job_dir.name}_{tag}_{k}"),
                         progress=progress, label=f"{tag} Teil {k+1}")
        vids = [p for p in sc.find_outputs(e) if p.suffix == ".mp4"]
        if not vids: raise RuntimeError("Kein Video von ComfyUI")
        fr = read_frames(vids[0])
        frames += fr if not frames else fr[1:]
        start = job_dir / f"{tag}_last{k}.png"; last_frame(vids[0], start); k += 1
    return frames[:n_frames]

# ---------- Ken Burns ----------
class LazyFrames:
    """Bilder werden erst beim Schreiben berechnet (spart Arbeitsspeicher: 1 statt ~1000 Bilder im RAM)"""
    def __init__(self, gen, n): self.gen, self.n = gen, n
    def __len__(self): return self.n
    def __iter__(self): return self.gen()
    def __getitem__(self, i):
        if i == 0: return next(iter(self.gen()))
        raise IndexError

def ken_burns(image_path, n_frames, width, height, variant=0):
    import numpy as np
    from PIL import Image
    im = Image.open(image_path).convert("RGB")
    sw, sh = im.size; ta = width / height
    if sw / sh > ta:
        nw = int(sh * ta); im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw / ta); im = im.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
    big = im.resize((int(width * 1.25), int(height * 1.25)), Image.Resampling.LANCZOS)
    BW, BH = big.size
    z0, z1 = (1.02, 1.18) if variant % 2 == 0 else (1.18, 1.02)
    dirs = [(0.5, 0.5, 0.5, 0.5), (0.3, 0.5, 0.7, 0.5), (0.5, 0.3, 0.5, 0.7), (0.7, 0.6, 0.3, 0.4)]
    cx0, cy0, cx1, cy1 = dirs[variant % len(dirs)]
    def gen():
        for i in range(n_frames):
            t = i / max(1, n_frames - 1); t = t * t * (3 - 2 * t)
            z = z0 + (z1 - z0) * t
            cw, ch = BW / z, BH / z
            cx = (cx0 + (cx1 - cx0) * t) * BW; cy = (cy0 + (cy1 - cy0) * t) * BH
            x0 = min(max(0, cx - cw / 2), BW - cw); y0 = min(max(0, cy - ch / 2), BH - ch)
            yield np.asarray(big.transform((width, height), Image.Transform.EXTENT, (x0, y0, x0 + cw, y0 + ch), Image.Resampling.BILINEAR))
    return LazyFrames(gen, n_frames)

# ---------- Untertitel ----------
FONT_CANDIDATES = [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf"]

def subtitle_chunks(text, duration, max_words=7):
    words = text.split()
    chunks = [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)] or [""]
    total = sum(len(c) for c in chunks) or 1
    res = []; t = 0.0
    for c in chunks:
        d = duration * len(c) / total; res.append((t, t + d, c)); t += d
    return res

def burn_subs(frames, subs, fps=FPS, offset=0.0):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    if not subs: return frames
    h, w = frames[0].shape[:2]
    fp = next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)
    size = max(22, int(min(w, h) * 0.058))
    font = ImageFont.truetype(fp, size) if fp else ImageFont.load_default()
    out = []
    for i, a in enumerate(frames):
        t = i / fps + offset
        txt = next((c for (s, e, c) in subs if s <= t < e), None)
        if not txt: out.append(a); continue
        im = Image.fromarray(a); d = ImageDraw.Draw(im)
        # Zeilenumbruch
        lines, cur = [], ""
        for wd in txt.split():
            test = (cur + " " + wd).strip()
            if d.textlength(test, font=font) > w * 0.86 and cur: lines.append(cur); cur = wd
            else: cur = test
        lines.append(cur)
        y = int(h * 0.80) - (len(lines) - 1) * int(size * 1.2)
        for ln in lines:
            tw = d.textlength(ln, font=font)
            d.text(((w - tw) / 2, y), ln, font=font, fill=(255, 255, 255), stroke_width=max(2, size // 12), stroke_fill=(0, 0, 0))
            y += int(size * 1.2)
        out.append(np.array(im))
    return out

def mux(frames, audio_wav, out_mp4, fps=FPS):
    tmp = str(out_mp4) + ".v.mp4"; write_video(frames, tmp, fps)
    dur = len(frames) / fps
    if audio_wav:
        ff("-i", tmp, "-i", audio_wav, "-filter_complex", f"[1:a]aresample=48000,apad,atrim=0:{dur:.3f}[a]", "-map", "0:v", "-map", "[a]",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2", out_mp4)
    else:
        ff("-i", tmp, "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a",
           "-c:v", "copy", "-c:a", "aac", "-shortest", out_mp4)
    os.remove(tmp)

# ---------- Kurzfilm ----------
def short_film(scenes, out_mp4, aspect="9:16", job_name=None, seed=None, progress=None, subtitles=False, speed=1.0, opts=None,
               style=None, figuren_names=None):
    """scenes: [{image: path|None, image_prompt, text, voice, motion, lipsync(bool)}]"""
    cb = progress
    job_name = job_name or time.strftime("film_%Y%m%d_%H%M%S")
    job_dir = WORK / job_name; job_dir.mkdir(parents=True, exist_ok=True)
    seed = seed if seed is not None else random.randint(1, 10**9)
    W, H = SIZES[aspect]
    if any(not str(s.get("voice") or "").startswith("cb:") for s in scenes if s.get("text")) and not sc.vs_start():
        raise RuntimeError("VoiceStudio API nicht erreichbar")
    figs = []
    if figuren_names:
        import figuren
        figs = [f for f in (figuren.get(x) for x in figuren_names) if f]
    auds = []
    for i, s in enumerate(scenes, 1):
        if s.get("text", "").strip():
            log(f"Sprache Szene {i}/{len(scenes)}", cb)
            w = job_dir / f"tts{i:02d}.wav"; sc.tts(s["text"], s.get("voice"), w, seed=seed % 100000 + i, speed=speed)
            p = job_dir / f"tts{i:02d}_pad.wav"; d = sc.pad_audio(w, p, lead=0.25, tail=0.5); auds.append((p, d))
        else:
            auds.append((None, float(s.get("seconds") or 4)))
    sc.vs_unload(cb)
    if not sc.comfy_alive(): raise RuntimeError("ComfyUI nicht erreichbar (127.0.0.1:8188)")
    sc.comfy_free(); time.sleep(2)
    clips = []
    for i, (s, (aud, dur)) in enumerate(zip(scenes, auds), 1):
        img = s.get("image")
        if not img:
            log(f"Szene {i}: Bild wird aus Text erzeugt", cb)
            img = str(job_dir / f"scene{i:02d}_bild.png")
            if style or figs:
                import images
                images.gen_image(s.get("image_prompt") or s.get("motion") or "cinematic scene", img, style or "Realistisch", aspect,
                                 seed + i, figs[(i - 1) % len(figs)] if figs else None, cb=cb, tag=f"{job_name}_sc{i}")
            else:
                gen_image(s.get("image_prompt") or s.get("motion") or "cinematic scene", seed + i, aspect, img, cb)
        clip = job_dir / f"scene{i:02d}.mp4"
        fast_done = False
        if s.get("lipsync") and aud and s.get("lipsync_engine") == "latentsync":
            try:
                import lipsync_fast
                log(f"Szene {i}: Lippensync (Schnell, LatentSync)", cb)
                v = lipsync_fast.still_talk(img, aud, job_dir / f"scene{i:02d}_ls.mp4", W, H, cb)
                frames = read_frames(v); fps = sc.FPS_TALK; fast_done = True
            except Exception as e:
                log(f"Szene {i}: LatentSync nicht möglich ({str(e)[:160]}) – nehme Qualitäts-Lippensync", cb)
        if fast_done:
            pass
        elif s.get("lipsync") and aud:
            log(f"Szene {i}: Lippensync-Video", cb)
            name = f"fs_{job_name}_sc{i:02d}.png"; shutil.copy(img, COMFY_IN / name)
            awav = f"fs_{job_name}_sc{i:02d}.wav"; shutil.copy(aud, COMFY_IN / awav)
            needed = int(math.ceil(dur * sc.FPS_TALK)) + 1
            P = sc.build_talk_prompt(name, awav, None, None, None,
                                     (s.get("motion") or "A person talks to the camera, natural lip movement, static camera."),
                                     W - W % 16, H - H % 16, sc.segment_plan(needed), seed + i, prefix=f"filmstudio/{job_name}_{i}",
                                     two_speakers=False)
            e = sc.comfy_run(P, progress=cb, label=f"Szene {i}")
            v = [p for p in sc.find_outputs(e) if p.suffix == ".mp4"][0]
            frames = read_frames(v)[:needed]; fps = sc.FPS_TALK
        else:
            n = int(math.ceil(dur * FPS)) + 1
            mode = s.get("animation", "wan")
            if mode == "kenburns":
                log(f"Szene {i}: Ken-Burns", cb); frames = ken_burns(img, n, W, H, i)
            else:
                log(f"Szene {i}: Wan 2.2 Video ({dur:.1f} s)", cb)
                frames = i2v_long(img, s.get("motion") or "cinematic, gentle natural motion, static camera", n, seed + i * 7,
                                  W, H, job_dir, f"sc{i:02d}", cb)
            fps = FPS
        mux(frames, aud, clip, fps)
        clips.append(clip); log(f"Szene {i} fertig", cb)
    # alle Szenen auf gleiche Bildrate/Groesse bringen (Lippensync-Szenen haben 25 fps)
    norm = []
    for c in clips:
        d = job_dir / (Path(c).stem + "_n.mp4")
        ff("-i", str(c), "-vf", f"fps={FPS},scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p", "-c:v", "libx264", "-crf", "15",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(d))
        norm.append(d)
    opts = dict(opts or {})
    if subtitles and not opts.get("subs"): opts["subs"] = "einbrennen"
    import postfx
    postfx.finish(norm, out_mp4, opts, job_dir, cb)
    log(f"Fertig: {out_mp4}", cb)
    return out_mp4

# ---------- Erklaervideo ----------
def split_paragraphs(text, n_images):
    paras = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if len(paras) == n_images: return paras
    sents = re.split(r"(?<=[.!?])\s+", " ".join(paras))
    per = max(1, math.ceil(len(sents) / max(1, n_images)))
    out = [" ".join(sents[i:i + per]) for i in range(0, len(sents), per)]
    while len(out) < n_images: out.append("")
    return out[:n_images - 1] + [" ".join(out[n_images - 1:])]

def explainer(text, images, voice, out_mp4, aspect="16:9", animation="kenburns", subtitles=True, job_name=None,
              seed=None, progress=None, speed=1.0, motion="", opts=None):
    scenes = []
    for img, para in zip(images, split_paragraphs(text, len(images))):
        scenes.append({"image": img, "text": para, "voice": voice, "animation": animation,
                       "motion": motion or "subtle camera push-in, gentle natural motion, documentary style"})
    return short_film(scenes, out_mp4, aspect=aspect, job_name=job_name or time.strftime("erklaer_%Y%m%d_%H%M%S"),
                      seed=seed, progress=progress, subtitles=subtitles, speed=speed, opts=opts)
