# -*- coding: utf-8 -*-
"""LatentSync 1.6 Lippensync. Aufruf: latentsync_run.py video.mp4 audio.wav out.mp4 [steps]"""
import os, sys
LS = r"C:\AI\filmstudio\tools\LatentSync"
os.chdir(LS); sys.path.insert(0, LS)
os.environ["PATH"] = r"C:\AI\tools;" + os.environ.get("PATH", "")
from huggingface_hub import hf_hub_download
for f in ("whisper/tiny.pt", "latentsync_unet.pt"):
    if not os.path.exists(os.path.join(LS, "checkpoints", f)):
        hf_hub_download("ByteDance/LatentSync-1.6", f, local_dir=os.path.join(LS, "checkpoints"))
import argparse
from omegaconf import OmegaConf
import diffusers
_VAE = os.path.join(LS, "checkpoints", "sd-vae-ft-mse")
_orig_vae = diffusers.AutoencoderKL.from_pretrained.__func__
def _vae(cls, name, *a, **k):
    if name == "stabilityai/sd-vae-ft-mse" and os.path.exists(os.path.join(_VAE, "config.json")): name = _VAE
    return _orig_vae(cls, name, *a, **k)
diffusers.AutoencoderKL.from_pretrained = classmethod(_vae)
from scripts.inference import main as ls_main

if __name__ == "__main__":
    video, audio, out = sys.argv[1:4]
    steps = int(sys.argv[4]) if len(sys.argv) > 4 else 20
    args = argparse.Namespace(unet_config_path="configs/unet/stage2_512.yaml", inference_ckpt_path="checkpoints/latentsync_unet.pt",
                              video_path=video, audio_path=audio, video_out_path=out, inference_steps=steps, guidance_scale=1.5,
                              temp_dir=os.path.join(os.environ.get("TEMP", "."), "latentsync_tmp"), seed=1247, enable_deepcache=True)
    ls_main(OmegaConf.load(args.unet_config_path), args)
    print("OK", out, flush=True)
