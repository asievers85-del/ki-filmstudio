# -*- coding: utf-8 -*-
"""MMAudio: passende Geräusche zu einem Video erzeugen. Aufruf: mmaudio_run.py video.mp4 out.wav [prompt]
Längere Videos werden in 8-Sekunden-Stücken vertont und weich zusammengefügt."""
import os, subprocess, sys, tempfile
from pathlib import Path
os.chdir(r"C:\AI\filmstudio\tools\MMAudio")
sys.path.insert(0, r"C:\AI\filmstudio\tools\MMAudio")
import torch, torchaudio
from mmaudio.eval_utils import all_model_cfg, generate, load_video
from mmaudio.model.flow_matching import FlowMatching
from mmaudio.model.networks import get_my_mmaudio
from mmaudio.model.utils.features_utils import FeaturesUtils

FF = r"C:\AI\tools\ffmpeg.exe"
VARIANT = os.environ.get("MMAUDIO_VARIANT", "small_44k")
NEG = "speech, talking, voice, singing, music"

def dur_of(p):
    out = subprocess.run([FF, "-i", str(p)], capture_output=True, text=True, errors="ignore").stderr
    import re
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0

@torch.inference_mode()
def main(video, out_wav, prompt=""):
    cfg = all_model_cfg[VARIANT]; cfg.download_if_needed(); seq = cfg.seq_cfg
    dev = "cuda"; dt = torch.bfloat16
    net = get_my_mmaudio(cfg.model_name).to(dev, dt).eval()
    net.load_weights(torch.load(cfg.model_path, map_location=dev, weights_only=True))
    fu = FeaturesUtils(tod_vae_ckpt=cfg.vae_path, synchformer_ckpt=cfg.synchformer_ckpt, enable_conditions=True, mode=cfg.mode,
                       bigvgan_vocoder_ckpt=cfg.bigvgan_16k_path, need_vae_encoder=False).to(dev, dt).eval()
    fm = FlowMatching(min_sigma=0, inference_mode="euler", num_steps=25)
    import math
    total = dur_of(video); n_seg = max(1, math.ceil(total / 8.0)); step = total / n_seg + 0.001; parts = []  # gleich lange Stücke (kein Mini-Rest)
    tmpd = Path(tempfile.mkdtemp(prefix="mma_"))
    t = 0.0; k = 0
    while t < total - 0.3:
        d = min(step, total - t)
        seg = tmpd / f"seg{k}.mp4"
        subprocess.run([FF, "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-t", f"{d:.3f}", "-i", str(video), "-an", "-c:v", "libx264", "-crf", "18", str(seg)], check=True)
        w = tmpd / f"seg{k}.wav"
        try:
            vi = load_video(seg, d)
            seq.duration = vi.duration_sec
            net.update_seq_lengths(seq.latent_seq_len, seq.clip_seq_len, seq.sync_seq_len)
            rng = torch.Generator(device=dev); rng.manual_seed(42 + k)
            a = generate(vi.clip_frames.unsqueeze(0), vi.sync_frames.unsqueeze(0), [prompt], negative_text=[NEG], feature_utils=fu, net=net,
                         fm=fm, rng=rng, cfg_strength=4.5)
            torchaudio.save(str(w), a.float().cpu()[0], seq.sampling_rate)
        except Exception as e:   # ein Stück schlägt fehl -> Stille statt Abbruch
            print("Teil übersprungen:", str(e)[:120], flush=True)
            subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{d:.3f}", str(w)], check=True)
        parts.append(w)
        print(f"Teil {k+1}: {d:.1f} s", flush=True)
        t += d; k += 1
    lst = tmpd / "list.txt"; lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-ar", "48000", "-ac", "2", str(out_wav)], check=True)
    print("OK", out_wav, flush=True)

@torch.inference_mode()
def text_only(out_wav, prompt, seconds):
    cfg = all_model_cfg[VARIANT]; cfg.download_if_needed(); seq = cfg.seq_cfg
    dev = "cuda"; dt = torch.bfloat16
    net = get_my_mmaudio(cfg.model_name).to(dev, dt).eval()
    net.load_weights(torch.load(cfg.model_path, map_location=dev, weights_only=True))
    fu = FeaturesUtils(tod_vae_ckpt=cfg.vae_path, synchformer_ckpt=cfg.synchformer_ckpt, enable_conditions=True, mode=cfg.mode,
                       bigvgan_vocoder_ckpt=cfg.bigvgan_16k_path, need_vae_encoder=False).to(dev, dt).eval()
    fm = FlowMatching(min_sigma=0, inference_mode="euler", num_steps=25)
    seq.duration = float(seconds)
    net.update_seq_lengths(seq.latent_seq_len, seq.clip_seq_len, seq.sync_seq_len)
    rng = torch.Generator(device=dev); rng.manual_seed(42)
    a = generate(None, None, [prompt], negative_text=["speech, talking, music"], feature_utils=fu, net=net, fm=fm, rng=rng, cfg_strength=4.5)
    tmp = str(out_wav) + ".raw.wav"
    torchaudio.save(tmp, a.float().cpu()[0], seq.sampling_rate)
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", tmp, "-ar", "48000", "-ac", "2", str(out_wav)], check=True)
    os.remove(tmp); print("OK", out_wav, flush=True)

if __name__ == "__main__":
    if sys.argv[1] == "--text":
        text_only(sys.argv[2], sys.argv[3], sys.argv[4]); sys.exit(0)
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "")
