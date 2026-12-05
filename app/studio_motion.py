# -*- coding: utf-8 -*-
"""Bewegung übertragen (Motion-Capture): ein eigenes Handyvideo steuert eine Figur im Referenzbild.
Nutzt das native Wan-Animate-2-Modell in ComfyUI (statt LivePortrait, das Filzpuppen nicht als Gesicht erkennt)."""
import json, os, random, subprocess, time
from pathlib import Path
import studio_core as sc
from studio_core import log, ff, COMFY_IN, WORK

FPS = 25
CHUNK = 81
UNET = "wan_animate_2_distill_int8_convrot.safetensors"
NEG = ("色调艳丽，过曝，静态，细节模糊不清，字幕，风格，作品，画作，画面，静止，整体发灰，最差质量，低质量，JPEG压缩残留，丑陋的，残缺的，"
       "多余的手指，画得不好的手部，画得不好的脸部，畸形的，毁容的，形态畸形的肢体，手指融合，静止不动的画面，杂乱的背景，三条腿，背景人很多，倒着走")

def _probe_frames(p):
    out = subprocess.run([sc.FFMPEG, "-i", str(p), "-map", "0:v:0", "-f", "null", "-"], capture_output=True, text=True,
                         creationflags=0x08000000).stderr
    import re
    m = re.findall(r"frame=\s*(\d+)", out)
    return int(m[-1]) if m else 0

def _fit_image(src, dst, w, h):
    from PIL import Image
    im = Image.open(src).convert("RGB"); sw, sh = im.size; ta = w / h
    if sw / sh > ta:
        nw = int(sh * ta); im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw / ta); im = im.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
    im.resize((w, h), Image.Resampling.LANCZOS).save(dst)

def build_prompt(ref_name, pose_path, w, h, length, offset, skip, seed, char_text, motion_text, cont_name=None, prefix="filmstudio/motion", cache=True):
    P = {
        "unet": {"class_type": "UNETLoader", "inputs": {"unet_name": UNET, "weight_dtype": "default"}},
        "clip": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan", "device": "default"}},
        "vae": {"class_type": "VAELoader", "inputs": {"vae_name": "Wan2_1_VAE_bf16.safetensors"}},
        "cvl": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "clip_vision_h.safetensors"}},
        "pos": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": char_text}},
        "neg": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": NEG}},
        "posp": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": motion_text}},
        "ref": {"class_type": "LoadImage", "inputs": {"image": ref_name}},
        "pose": {"class_type": "VHS_LoadVideoPath", "inputs": {"video": str(pose_path), "force_rate": 0, "custom_width": 0, "custom_height": 0,
                 "frame_load_cap": length, "skip_first_frames": skip, "select_every_nth": 1, "format": "None"}},
        "pose0": {"class_type": "ImageFromBatch", "inputs": {"image": ["pose", 0], "batch_index": 0, "length": 1}},
        "cvr": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["cvl", 0], "image": ["ref", 0], "crop": "none"}},
        "cvp": {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["cvl", 0], "image": ["pose0", 0], "crop": "none"}},
        "anim": {"class_type": "WanAnimate2ToVideo", "inputs": {
            "positive": ["pos", 0], "negative": ["neg", 0], "vae": ["vae", 0], "width": w, "height": h, "length": length,
            "batch_size": 1, "video_frame_offset": offset, "pose_strength": 1.0, "pose_start_percent": 0.0, "pose_end_percent": 1.0,
            "reference_image_strength": 1.0, "reference_image": ["ref", 0], "pose_video": ["pose", 0],
            "clip_vision_output": ["cvr", 0], "positive_pose": ["posp", 0], "clip_vision_output_pose": ["cvp", 0]}},
        "ms": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["cache", 0] if cache else ["unet", 0], "shift": 5.0}},
        "sch": {"class_type": "BasicScheduler", "inputs": {"model": ["cache", 0] if cache else ["unet", 0], "scheduler": "simple", "steps": 10, "denoise": 1.0}},
        "smp": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "lcm"}},
        "sc": {"class_type": "SamplerCustom", "inputs": {"model": ["ms", 0], "add_noise": True, "noise_seed": seed, "cfg": 1.0,
               "positive": ["anim", 0], "negative": ["anim", 1], "sampler": ["smp", 0], "sigmas": ["sch", 0], "latent_image": ["anim", 2]}},
        "trim": {"class_type": "TrimVideoLatent", "inputs": {"samples": ["sc", 0], "trim_amount": ["anim", 3]}},
        "dec": {"class_type": "VAEDecode", "inputs": {"samples": ["trim", 0], "vae": ["vae", 0]}},
        "save": {"class_type": "VHS_VideoCombine", "inputs": {"images": ["dec", 0], "frame_rate": FPS, "loop_count": 0, "filename_prefix": prefix,
                 "format": "video/h264-mp4", "pix_fmt": "yuv420p", "crf": 14, "save_metadata": False, "trim_to_audio": False,
                 "pingpong": False, "save_output": True}},
    }
    if cache:
        P["cache"] = {"class_type": "WanAnimate2Cache", "inputs": {"model": ["unet", 0], "device": "gpu", "dtype": "int8"}}
    if cont_name:
        P["cont"] = {"class_type": "LoadImage", "inputs": {"image": cont_name}}
        P["anim"]["inputs"]["continue_motion"] = ["cont", 0]
    return P

def motion_transfer(ref_image, drive_video, out_mp4, char_text="", motion_text="", quality="standard", keep_audio=True,
                    max_seconds=20, job_name=None, seed=None, progress=None, opts=None, prepared_pose=None):
    import numpy as np
    from studio_modes import read_frames
    job = job_name or time.strftime("%m%d_%H%M%S")
    jd = WORK / job; jd.mkdir(parents=True, exist_ok=True)
    w, h = (480, 848) if quality == "schnell" else (576, 1024)
    seed = seed if seed is not None else random.randint(1, 2**31)
    sc.vs_unload(progress); sc.comfy_free()
    # Fahrvideo vorbereiten: 25 fps, Mittelausschnitt auf Zielformat, max. Länge
    pose = jd / "pose.mp4"
    log("Video vorbereiten (25 fps, Zuschnitt)", progress)
    ff("-i", str(drive_video), "-t", str(max_seconds), "-vf",
       f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1", "-an", "-c:v", "libx264", "-crf", "14", str(pose))
    audio = None
    if keep_audio:
        a = jd / "audio.wav"
        try:
            ff("-i", str(drive_video), "-t", str(max_seconds), "-vn", "-ac", "2", "-ar", "48000", str(a)); audio = a
        except Exception:
            audio = None
    total = _probe_frames(pose)
    if total < 5: raise ValueError("Das Video ist zu kurz oder konnte nicht gelesen werden")
    ref_name = f"fs_{job}_motion_ref.png"; _fit_image(ref_image, COMFY_IN / ref_name, w, h)
    char = (char_text.strip() or "Two furry felt puppets on a small puppet stage, handmade felt texture, soft fur.") + \
           "\nBackground description: keep the background of the reference image."
    motion = motion_text.strip() or "A person talking and moving the head expressively."
    frames_all = []; produced = 0; k = 0; t0 = time.time()
    use_cache = True
    while produced < total:
        k += 1
        cont = None
        if produced:
            cont = f"fs_{job}_motion_cont.png"
            from PIL import Image
            Image.fromarray(frames_all[-1]).save(COMFY_IN / cont)
        nchunks = 1 + max(0, -(-(total - CHUNK) // (CHUNK - 1)))
        log(f"Bewegung übertragen, Teil {k}/{nchunks}", progress)
        P = build_prompt(ref_name, pose, w, h, CHUNK, 1 if produced else 0, max(0, produced - 1), seed, char, motion, cont, prefix=f"filmstudio/{job}_m{k:02d}", cache=use_cache)
        try:
            e = sc.comfy_run(P, progress=progress, label=f"Teil {k}")
        except RuntimeError as ex:
            if use_cache and ("memory" in str(ex).lower() or "allocation" in str(ex).lower()):
                log("Zu wenig Speicher für den Cache, versuche ohne", progress); use_cache = False; sc.comfy_free(); k -= 1; continue
            raise
        vids = sc.find_outputs(e, (".mp4",))
        fr = read_frames(vids[0])
        if produced: fr = fr[1:]   # erstes Bild = Fortsetzungsbild
        need = total - produced
        frames_all += list(fr[:need]); produced = len(frames_all)
    log(f"Animation fertig ({produced} Bilder, {int(time.time()-t0)} s)", progress)
    from studio_modes import mux
    clip = jd / "motion.mp4"
    mux(frames_all, str(audio) if audio else None, str(clip), fps=FPS)
    import postfx
    postfx.finish([str(clip)], out_mp4, opts or {}, jd, progress, title=Path(out_mp4).stem)
    log(f"Fertig: {out_mp4}", progress)
    return out_mp4
