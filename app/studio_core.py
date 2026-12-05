# -*- coding: utf-8 -*-
"""KI-Filmstudio core: TTS (VoiceStudio), lip-sync (InfiniteTalk in ComfyUI), I2V (Wan 2.2), assembly (ffmpeg)."""
import json, math, os, random, shutil, subprocess, time, uuid, wave
from pathlib import Path
from urllib.request import Request, urlopen

COMFY = "http://127.0.0.1:8188"
VS = "http://127.0.0.1:3900"
COMFY_ROOT = Path(r"C:\AI\ComfyUI_windows_portable\ComfyUI")
COMFY_IN = COMFY_ROOT / "input"
COMFY_OUT = COMFY_ROOT / "output"
STUDIO = Path(r"C:\AI\filmstudio")
WORK = STUDIO / "work"
OUT_DIR = Path(os.environ.get("FILMSTUDIO_OUT") or (Path.home() / "Videos" / "Filmstudio"))
FFMPEG = r"C:\AI\tools\ffmpeg.exe"
PUPPET_STILL = COMFY_IN / "puppets_base.png"
FPS_TALK = 25
NO_WIN = 0x08000000 if os.name == "nt" else 0

def log(msg, cb=None):
    line = time.strftime("%H:%M:%S ") + str(msg)
    print(line, flush=True)
    if cb:
        try: cb(line)
        except Exception: pass

# ---------------- HTTP helpers ----------------
def http(method, url, data=None, timeout=600, raw=False, headers=None):
    body = None
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=body, method=method)
    if body is not None:
        req.add_header("Content-Type", "application/json; charset=utf-8")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urlopen(req, timeout=timeout) as r:
        b = r.read()
    return b if raw else (json.loads(b.decode("utf-8")) if b else {})

def ff(*args):
    cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)]
    p = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WIN)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg: " + p.stderr[-1500:])

def wav_duration(path):
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())

def media_duration(path):
    p = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True, creationflags=NO_WIN)
    for line in p.stderr.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            h, m, s = line.split(",")[0].split()[1].split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    return 0.0

class JobCancelled(BaseException):
    """Auftrag wurde vom Nutzer abgebrochen (BaseException, damit kein 'except Exception' ihn verschluckt)"""

# ---------------- Hintergrund-Programme (vom Studio gestartet) ----------------
OWNED = STUDIO / "backends_owned.json"
def _owned():
    try: return json.load(open(OWNED, encoding="utf-8"))
    except Exception: return {}
def _own(name, pid):
    d = _owned(); d[name] = pid
    json.dump(d, open(OWNED, "w", encoding="utf-8"))
def backend_stop(names=("comfy", "voicestudio")):
    """beendet nur Programme, die das Studio selbst gestartet hat"""
    d = _owned(); stopped = []
    for n in names:
        pid = d.pop(n, None)
        if pid:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WIN); stopped.append(n)
    json.dump(d, open(OWNED, "w", encoding="utf-8")); return stopped
def backends_owned(): return _owned()

def comfy_launch():
    """ComfyUI unsichtbar starten (ohne zu warten)"""
    root = COMFY_ROOT.parent
    logs = STUDIO / "logs"; logs.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen([str(root / "python_embeded" / "python.exe"), "-s", r"ComfyUI\main.py", "--windows-standalone-build"],
                         cwd=str(root), stdout=open(logs / "comfyui.log", "a"), stderr=subprocess.STDOUT, creationflags=NO_WIN)
    _own("comfy", p.pid); return p

# ---------------- VoiceStudio ----------------
def vs_alive():
    try:
        http("GET", VS + "/v1/models", timeout=5); return True
    except Exception:
        return False

def vs_start(wait=90):
    if vs_alive(): return True
    exe = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Programs" / "VoiceStudio" / "VoiceStudio.exe"
    if exe.exists():
        _own("voicestudio", subprocess.Popen([str(exe)], creationflags=NO_WIN).pid)
    t0 = time.time()
    while time.time() - t0 < wait:
        if vs_alive(): return True
        time.sleep(3)
    return False

def vs_voices():
    """list of (name, id) of VoiceStudio profiles"""
    try:
        profs = http("GET", VS + "/profiles", timeout=10)
        return [(p["name"], p["id"]) for p in profs]
    except Exception:
        return []

def tts(text, voice, out_wav, seed=None, speed=1.0, language="de", instruct=None):
    """Stimme erzeugen: 'cb:<name>' = Chatterbox (kommerziell nutzbar), sonst VoiceStudio-Profil"""
    if voice and str(voice).startswith("cb:"):
        import engines
        return engines.cb_tts(text, voice, out_wav, seed=seed, speed=speed)
    if voice and str(voice).startswith("vs:"): voice = voice[3:]
    return _vs_tts(text, voice, out_wav, seed, speed, language, instruct)

def _vs_tts(text, voice, out_wav, seed=None, speed=1.0, language="de", instruct=None):
    data = {"model": "omnivoice", "input": text, "voice": voice or "default", "language": language,
            "response_format": "wav", "speed": float(speed)}
    if seed is not None: data["seed"] = int(seed)
    if instruct: data["instruct"] = instruct
    b = http("POST", VS + "/v1/audio/speech", data, timeout=900, raw=True)
    Path(out_wav).parent.mkdir(parents=True, exist_ok=True)
    tmp = str(out_wav) + ".raw.wav"
    open(tmp, "wb").write(b)
    # normalise: mono 16 kHz pcm16, light loudness normalisation
    ff("-i", tmp, "-ac", "1", "-ar", "16000", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "pcm_s16le", out_wav)
    os.remove(tmp)
    return wav_duration(out_wav)

def vs_unload(cb=None):
    """free VoiceStudio VRAM before video rendering"""
    try:
        import engines; engines.cb_unload()
    except Exception: pass
    if not vs_alive(): return True
    for attempt in range(3):
        try:
            loaded = http("GET", VS + "/model/loaded", timeout=10)
            models = [m for m in (loaded.get("models") or []) if isinstance(m, dict) and m.get("unloadable", True)]
            if not models: return True
            for m in models:
                r = http("POST", f"{VS}/model/unload/{m['id']}", {}, timeout=60)
                log(f"VoiceStudio-Modell entladen: {m['id']} {r}", cb)
        except Exception as e:
            log(f"VoiceStudio entladen fehlgeschlagen: {e}", cb)
        time.sleep(2)
    return False

# ---------------- ComfyUI ----------------
def comfy_alive():
    try:
        http("GET", COMFY + "/system_stats", timeout=5); return True
    except Exception:
        return False

def comfy_ensure(cb=None, wait=180):
    """startet ComfyUI unsichtbar neu, falls es nicht läuft"""
    if comfy_alive(): return True
    log("Bilder-KI wird im Hintergrund gestartet…", cb)
    comfy_launch()
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(3)
        if comfy_alive(): return True
    raise RuntimeError("ComfyUI konnte nicht gestartet werden")

def comfy_free():
    try: http("POST", COMFY + "/free", {"unload_models": True, "free_memory": True}, timeout=30)
    except Exception: pass

def comfy_run(prompt, timeout=7200, progress=None, label=""):
    cid = str(uuid.uuid4())
    resp = http("POST", COMFY + "/prompt", {"prompt": prompt, "client_id": cid}, timeout=60)
    if resp.get("node_errors"):
        raise RuntimeError("ComfyUI node_errors: " + json.dumps(resp["node_errors"], ensure_ascii=False)[:2000])
    pid = resp["prompt_id"]
    t0 = time.time(); last = 0; down_since = None; lastq = time.time()
    while time.time() - t0 < timeout:
        try:
            h = http("GET", f"{COMFY}/history/{pid}", timeout=30); down_since = None
        except Exception:
            down_since = down_since or time.time()
            if time.time() - down_since > 90:
                raise RuntimeError("ComfyUI ist nicht mehr erreichbar (beendet oder abgestürzt) – bitte Studio neu starten")
            time.sleep(3); continue
        if pid not in h and time.time() - lastq > 30:
            lastq = time.time()
            try:
                q = http("GET", f"{COMFY}/queue", timeout=30)
                ids = [x[1] for x in (q.get("queue_running") or []) + (q.get("queue_pending") or [])]
                if pid not in ids:
                    time.sleep(2)
                    if pid not in http("GET", f"{COMFY}/history/{pid}", timeout=30):
                        raise RuntimeError("ComfyUI hat den Auftrag verloren (Neustart?)")
            except RuntimeError: raise
            except Exception: pass
        if pid in h:
            st = h[pid].get("status") or {}
            msgs = st.get("messages") or []
            for m in msgs:
                if m and m[0] == "execution_error":
                    d = m[1]
                    raise RuntimeError(f"ComfyUI Fehler in {d.get('node_type')}: {d.get('exception_message')}")
                if m and m[0] == "execution_interrupted":
                    raise RuntimeError("ComfyUI-Auftrag wurde abgebrochen")
            if st.get("status_str") == "error":
                raise RuntimeError("ComfyUI meldet Fehler")
            if st.get("completed") or h[pid].get("outputs"):
                return h[pid]
        if progress and time.time() - last > 15:
            last = time.time(); progress(f"{label} rendert... {int(time.time()-t0)} s")
        time.sleep(3)
    raise TimeoutError("ComfyUI timeout")

def find_outputs(entry, exts=(".mp4", ".webm", ".mkv", ".png")):
    res = []
    for nid, o in (entry.get("outputs") or {}).items():
        for key in ("images", "gifs", "videos", "video"):
            for it in o.get(key) or []:
                fn = it.get("filename")
                if not fn: continue
                p = COMFY_ROOT / (it.get("type") or "output") / (it.get("subfolder") or "") / fn
                if p.suffix.lower() in exts and p.exists():
                    res.append(p)
    return res

# ---------------- lip-sync (InfiniteTalk) ----------------
IT_MODEL = "Wan2_1-I2V-14B-480p_fp8_e4m3fn_scaled_KJ.safetensors"
IT_PATCH = "wan2.1_infiniteTalk_multi_fp16.safetensors"
IT_AUDIO_ENC = "wav2vec2-chinese-base_fp16.safetensors"
IT_LORA = "lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
TEXT_ENC = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
VAE21 = "Wan2_1_VAE_bf16.safetensors"
MOTION = 9
SEG = 81

def r4(n):  # round up to 4k+1
    return max(5, ((max(1, n) - 1 + 3) // 4) * 4 + 1)

def segment_plan(needed):
    """list of segment lengths; first one starts from the still, rest extend with MOTION overlap"""
    if needed <= SEG: return [r4(needed)]
    plan = [SEG]; have = SEG
    while have < needed:
        L = min(SEG, r4(needed - have + MOTION)); plan.append(L); have += L - MOTION
    return plan

def build_talk_prompt(image, audio_speaker, audio_other, mask_speaker, mask_other, text, width, height,
                      plan, seed, steps=6, prefix="filmstudio/talk", audio_scale=1.0, two_speakers=True):
    P = {}
    def n(i, cls, **inp): P[str(i)] = {"class_type": cls, "inputs": inp}
    n(1, "UNETLoader", unet_name=IT_MODEL, weight_dtype="default")
    n(2, "LoraLoaderModelOnly", model=["1", 0], lora_name=IT_LORA, strength_model=1.0)
    n(3, "ModelPatchLoader", name=IT_PATCH)
    n(4, "CLIPLoader", clip_name=TEXT_ENC, type="wan", device="default")
    n(5, "CLIPTextEncode", clip=["4", 0], text=text)
    n(6, "ConditioningZeroOut", conditioning=["5", 0])
    n(7, "VAELoader", vae_name=VAE21)
    n(8, "AudioEncoderLoader", audio_encoder_name=IT_AUDIO_ENC)
    n(9, "LoadAudio", audio=audio_speaker)
    n(11, "AudioEncoderEncode", audio_encoder=["8", 0], audio=["9", 0])
    n(13, "LoadImage", image=image)
    if two_speakers:
        n(10, "LoadAudio", audio=audio_other)
        n(12, "AudioEncoderEncode", audio_encoder=["8", 0], audio=["10", 0])
        n(14, "LoadImageMask", image=mask_speaker, channel="red")
        n(15, "LoadImageMask", image=mask_other, channel="red")
    n(16, "KSamplerSelect", sampler_name="euler")
    prev = None
    base = 100
    for k, L in enumerate(plan):
        b = base + k * 10
        it = dict(model=["2", 0], model_patch=["3", 0], positive=["5", 0], negative=["6", 0], vae=["7", 0],
                  width=width, height=height, length=L, start_image=["13", 0],
                  audio_encoder_output_1=["11", 0], motion_frame_count=MOTION, audio_scale=audio_scale)
        if two_speakers:
            it.update({"mode": "two_speakers", "mode.audio_encoder_output_2": ["12", 0],
                       "mode.mask_1": ["14", 0], "mode.mask_2": ["15", 0]})
        else:
            it["mode"] = "single_speaker"
        if prev is not None:
            it["previous_frames"] = prev
        n(b, "WanInfiniteTalkToVideo", **it)
        n(b + 1, "BasicScheduler", model=[str(b), 0], scheduler="normal", steps=steps, denoise=1.0)
        n(b + 2, "CFGGuider", model=[str(b), 0], positive=[str(b), 1], negative=[str(b), 2], cfg=1.0)
        n(b + 3, "RandomNoise", noise_seed=seed + k)
        n(b + 4, "SamplerCustomAdvanced", noise=[str(b + 3), 0], guider=[str(b + 2), 0], sampler=["16", 0],
          sigmas=[str(b + 1), 0], latent_image=[str(b), 3])
        n(b + 5, "VAEDecode", samples=[str(b + 4), 0], vae=["7", 0])
        if prev is None:
            prev = [str(b + 5), 0]
        else:
            n(b + 6, "ImageFromBatch", image=[str(b + 5), 0], batch_index=MOTION, length=4096)
            n(b + 7, "ImageBatch", image1=prev, image2=[str(b + 6), 0])
            prev = [str(b + 7), 0]
    n(900, "VHS_VideoCombine", images=prev, frame_rate=FPS_TALK, loop_count=0, filename_prefix=prefix,
      format="video/h264-mp4", pix_fmt="yuv420p", crf=12, save_metadata=False, trim_to_audio=False,
      pingpong=False, save_output=True)
    return P

def rife_bridge(img_a, img_b, steps, tag="bridge"):
    """bewegungsbasierter Uebergang A -> B mit RIFE (liefert steps+1 Bilder inkl. A und B) oder None"""
    import numpy as np
    from PIL import Image
    try:
        na, nb = f"fs_{tag}_a.png", f"fs_{tag}_b.png"
        Image.fromarray(img_a).save(COMFY_IN / na); Image.fromarray(img_b).save(COMFY_IN / nb)
        P = {"1": {"class_type": "LoadImage", "inputs": {"image": na}},
             "2": {"class_type": "LoadImage", "inputs": {"image": nb}},
             "3": {"class_type": "ImageBatch", "inputs": {"image1": ["1", 0], "image2": ["2", 0]}},
             "4": {"class_type": "RIFE VFI", "inputs": {"ckpt_name": "rife49.pth", "frames": ["3", 0], "clear_cache_after_n_frames": 10,
                   "multiplier": int(steps), "fast_mode": False, "ensemble": True, "scale_factor": 0.5, "dtype": "float32",
                   "torch_compile": False, "batch_size": 1}},
             "5": {"class_type": "SaveImage", "inputs": {"images": ["4", 0], "filename_prefix": f"filmstudio/{tag}"}}}
        e = comfy_run(P, timeout=600)
        outs = sorted(find_outputs(e, (".png",)), key=lambda p: p.name)
        fr = [np.array(Image.open(p).convert("RGB")) for p in outs]
        for p in outs:
            try: os.remove(p)
            except Exception: pass
        return fr if len(fr) >= 3 else None
    except Exception as ex:
        log(f"RIFE-Uebergang nicht moeglich ({ex}), nutze Ueberblendung")
        return None

def _smooth(t):
    return t * t * (3 - 2 * t)

def finalize_clip(raw_video, still_path, audio_wav, out_mp4, n_frames, fps=FPS_TALK, crossfade=3,
                  width=None, height=None, lock_first=True, lock_last=True, bridge=8, ease_in=3, tag="clip"):
    """Clip beginnt und endet exakt auf dem Standbild:
    - Anfang: Bild 0 = Standbild, weiche Einblendung ueber ease_in Bilder
    - Ende: bewegungsbasierter RIFE-Uebergang (bridge Bilder) zur Ausgangspose, danach ~3 Bilder Ueberblendung,
      letztes Bild = Standbild. Ton bekommt kurze Ein-/Ausblendung (keine Knackser)."""
    import av, numpy as np
    from PIL import Image
    inp = av.open(str(raw_video))
    frames = [f.to_ndarray(format="rgb24") for f in inp.decode(video=0)]
    inp.close()
    h0, w0 = frames[0].shape[:2]
    W, H = width or w0, height or h0
    frames = frames[:n_frames]
    while len(frames) < n_frames:
        frames.append(frames[-1])
    still = None
    if still_path and (lock_first or lock_last):
        im = Image.open(still_path).convert("RGB")
        sw, sh = im.size; ta = w0 / h0
        if sw / sh > ta:
            nw = int(sh * ta); im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
        else:
            nh = int(sw / ta); im = im.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
        still = np.array(im.resize((w0, h0), Image.Resampling.LANCZOS))
    n = len(frames)
    sf = still.astype(np.float32) if still is not None else None
    if still is not None and lock_first:
        frames[0] = still.copy()
        for i in range(1, min(ease_in + 1, n)):
            t = _smooth(i / (ease_in + 1))
            frames[i] = np.clip(sf * (1 - t) + frames[i].astype(np.float32) * t, 0, 255).astype(np.uint8)
    if still is not None and lock_last:
        done = False
        if bridge and n > bridge + 4:
            br = rife_bridge(frames[n - 1 - bridge], still, bridge, tag=tag)
            if br is not None:
                br = [np.array(Image.fromarray(x).resize((w0, h0), Image.Resampling.LANCZOS)) if x.shape[:2] != (h0, w0) else x for x in br]
                # br[0] ~ frames[n-1-bridge], br[-1] ~ still
                for k in range(1, bridge + 1):
                    frames[n - 1 - bridge + k] = br[min(k, len(br) - 1)]
                done = True
        cf = max(crossfade, 1) if done else max(10, crossfade)
        cf = min(cf, n - 1)
        for i in range(cf):
            idx = n - cf + i; t = _smooth((i + 1) / cf)
            frames[idx] = np.clip(frames[idx].astype(np.float32) * (1 - t) + sf * t, 0, 255).astype(np.uint8)
        frames[-1] = still.copy()
    tmp = str(out_mp4) + ".v.mp4"
    out = av.open(tmp, "w")
    st = out.add_stream("libx264", rate=fps)
    st.width, st.height, st.pix_fmt = W, H, "yuv420p"
    st.options = {"crf": "15", "preset": "medium"}
    for arr in frames:
        if (W, H) != (w0, h0):
            arr = np.array(Image.fromarray(arr).resize((W, H), Image.Resampling.LANCZOS))
        for p in st.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")):
            out.mux(p)
    for p in st.encode(): out.mux(p)
    out.close()
    dur = n / float(fps)
    Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
    if audio_wav:
        ff("-i", tmp, "-i", audio_wav, "-filter_complex",
           f"[1:a]aresample=48000,apad,atrim=0:{dur:.3f},afade=t=in:st=0:d=0.015,afade=t=out:st={max(0, dur-0.04):.3f}:d=0.04[a]",
           "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ac", "2", out_mp4)
    else:
        ff("-i", tmp, "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
           "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", out_mp4)
    os.remove(tmp)
    return out_mp4

def concat_clips(clips, out_mp4, fps=FPS_TALK, width=None, height=None):
    """re-encode concat (robust against slight differences)"""
    args = []
    for c in clips: args += ["-i", str(c)]
    parts = []
    for i in range(len(clips)):
        vf = f"[{i}:v]fps={fps},format=yuv420p"
        if width and height:
            vf += f",scale={width}:{height}:flags=lanczos,setsar=1"
        parts.append(vf + f"[v{i}];[{i}:a]aresample=48000,aformat=channel_layouts=stereo[a{i}]")
    fc = ";".join(parts) + ";" + "".join(f"[v{i}][a{i}]" for i in range(len(clips))) + f"concat=n={len(clips)}:v=1:a=1[v][a]"
    ff(*args, "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-crf", "17",
       "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out_mp4)
    return out_mp4

def make_silence(path, seconds=0.4):
    ff("-f", "lavfi", "-t", f"{seconds:.3f}", "-i", "anullsrc=r=16000:cl=mono", "-c:a", "pcm_s16le", path)

def pad_audio(src, dst, lead=0.16, tail=0.6):
    ff("-i", src, "-af", f"adelay={int(lead*1000)},apad=pad_dur={tail}", "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", dst)
    return wav_duration(dst)

PUPPET_PROMPT = {
    "left": ("Two felt puppets sit side by side on a small puppet theatre stage, static camera, no zoom. "
             "The brown furry puppet on the left is talking: its mouth opens and closes clearly in sync with the speech, "
             "its body sways and its head bobs gently while it keeps facing forward, and it returns to its starting pose at the end. The pink furry puppet on the right listens quietly, "
             "mouth closed, only breathing and blinking slightly. Handmade felt texture, painted backdrop stays still."),
    "right": ("Two felt puppets sit side by side on a small puppet theatre stage, static camera, no zoom. "
              "The pink furry puppet on the right is talking: its mouth opens and closes clearly in sync with the speech, "
              "its body sways and its head bobs gently while it keeps facing forward, and it returns to its starting pose at the end. The brown furry puppet on the left listens quietly, "
              "mouth closed, only breathing and blinking slightly. Handmade felt texture, painted backdrop stays still."),
}

def puppet_line(idx, side, wav, job_dir, seed, width=576, height=1024, progress=None, steps=6,
                still=PUPPET_STILL, prompt_extra=""):
    """render one lip-synced puppet line -> finished clip mp4 with audio"""
    job_dir = Path(job_dir); job_dir.mkdir(parents=True, exist_ok=True)
    tag = f"fs_{job_dir.name}"
    padded = COMFY_IN / f"{tag}_line{idx:02d}.wav"
    dur = pad_audio(wav, padded)
    sil = COMFY_IN / "fs_silence.wav"
    if not sil.exists(): make_silence(sil)
    still_rel = f"{tag}_still.png"
    if not (COMFY_IN / still_rel).exists(): shutil.copy(still, COMFY_IN / still_rel)
    masks = ensure_puppet_masks()
    m_spk, m_oth = (masks["left"], masks["right"]) if side == "left" else (masks["right"], masks["left"])
    needed = int(math.ceil(dur * FPS_TALK)) + 1
    plan = segment_plan(needed)
    text = PUPPET_PROMPT[side] + (" " + prompt_extra if prompt_extra else "")
    P = build_talk_prompt(still_rel, padded.name, sil.name, m_spk, m_oth, text,
                          width, height, plan, seed, steps=steps, prefix=f"filmstudio/{job_dir.name}_l{idx:02d}")
    t0 = time.time()
    entry = comfy_run(P, progress=progress, label=f"Zeile {idx}")
    vids = [p for p in find_outputs(entry) if p.suffix == ".mp4"]
    if not vids: raise RuntimeError("Kein Video von ComfyUI erhalten")
    clip = job_dir / f"line{idx:02d}.mp4"
    finalize_clip(vids[0], still, padded, clip, needed, tag=f"{job_dir.name}_l{idx:02d}")
    return clip, time.time() - t0, needed, plan

MASK_BOXES = {  # normalized (x0, y0, x1, y1) on puppets_base.png
    "left": (0.11, 0.43, 0.49, 0.76),
    "right": (0.49, 0.47, 0.92, 0.76),
}

def ensure_puppet_masks():
    from PIL import Image, ImageDraw
    d = COMFY_IN
    W, H = Image.open(PUPPET_STILL).size
    res = {}
    for side, (x0, y0, x1, y1) in MASK_BOXES.items():
        p = d / f"fs_mask_{side}.png"
        if not p.exists():
            im = Image.new("RGB", (W, H), (0, 0, 0))
            ImageDraw.Draw(im).rectangle([int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)], fill=(255, 255, 255))
            im.save(p)
        res[side] = f"fs_mask_{side}.png"
    return res

def puppet_dialog(lines, voices, out_mp4, job_name=None, seed=None, width=576, height=1024, progress=None,
                  speed=1.0, steps=6, opts=None, engine="infinitetalk"):
    """lines: [(side, text)], voices: {'left': id, 'right': id}"""
    job_name = job_name or time.strftime("dialog_%Y%m%d_%H%M%S")
    job_dir = WORK / job_name; job_dir.mkdir(parents=True, exist_ok=True)
    seed = seed if seed is not None else random.randint(1, 10**9)
    cb = progress
    if any(not str(v).startswith("cb:") for v in voices.values()) and not vs_start():
        raise RuntimeError("VoiceStudio API nicht erreichbar (App starten)")
    wavs = []
    for i, (side, text) in enumerate(lines, 1):
        log(f"Sprache {i}/{len(lines)} ({'links' if side=='left' else 'rechts'}): {text}", cb)
        w = job_dir / f"tts{i:02d}.wav"
        tts(text, voices[side], w, seed=seed % 100000 + i, speed=speed)
        wavs.append(w)
    vs_unload(cb)
    if not comfy_alive(): raise RuntimeError("ComfyUI nicht erreichbar (127.0.0.1:8188)")
    comfy_free(); time.sleep(2)
    clips = []; stats = []
    for i, ((side, text), w) in enumerate(zip(lines, wavs), 1):
        clip = None
        if engine == "latentsync":
            try:
                import lipsync_fast
                log(f"Lippensync {i}/{len(lines)} (Schnell, LatentSync)...", cb)
                clip, secs, nfr, plan = lipsync_fast.puppet_line(i, side, w, job_dir, width, height, cb)
            except Exception as e:
                log(f"LatentSync nicht möglich ({str(e)[:160]}) – nehme Qualitäts-Lippensync", cb); clip = None
        if clip is None:
            log(f"Lippensync-Video {i}/{len(lines)}...", cb)
            clip, secs, nfr, plan = puppet_line(i, side, w, job_dir, seed + i * 101, width, height, progress=cb, steps=steps)
        log(f"Zeile {i} fertig: {nfr} Frames, {secs:.0f} s Renderzeit", cb)
        clips.append(clip); stats.append({"line": i, "frames": nfr, "plan": plan, "seconds": round(secs, 1)})
    Path(out_mp4).parent.mkdir(parents=True, exist_ok=True)
    import postfx
    postfx.finish(clips, out_mp4, opts, job_dir, cb)
    json.dump({"lines": lines, "stats": stats, "seed": seed}, open(job_dir / "job.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    log(f"Fertig: {out_mp4}", cb)
    return out_mp4, stats
