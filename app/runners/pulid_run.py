# -*- coding: utf-8 -*-
"""PuLID v1.1 (SDXL) mit dem lokalen Arthemy-Checkpoint: Gesicht aus Referenzbild fixieren.
Aufruf: pulid_run.py gesicht.png "prompt" "negativ" out.png breite hoehe seed id_scale"""
import os, sys, types
os.chdir(r"C:\AI\filmstudio\tools\PuLID")
sys.path.insert(0, r"C:\AI\filmstudio\tools\PuLID")
import numpy as np, torch
# basicsr wird nur für zwei Hilfsfunktionen gebraucht -> kleiner Ersatz statt Installation
bs = types.ModuleType("basicsr"); bsu = types.ModuleType("basicsr.utils")
def img2tensor(img, bgr2rgb=True, float32=True):
    import cv2
    if bgr2rgb: img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    t = torch.from_numpy(img.transpose(2, 0, 1).copy())
    return t.float() if float32 else t
def tensor2img(t, rgb2bgr=True, min_max=(0, 1)):
    import cv2
    a = t.squeeze(0).float().detach().cpu().clamp_(*min_max)
    a = ((a - min_max[0]) / (min_max[1] - min_max[0])).numpy().transpose(1, 2, 0)
    a = (a * 255.0).round().astype(np.uint8)
    return cv2.cvtColor(a, cv2.COLOR_RGB2BGR) if rgb2bgr else a
bsu.img2tensor = img2tensor; bsu.tensor2img = tensor2img; bs.utils = bsu
sys.modules["basicsr"] = bs; sys.modules["basicsr.utils"] = bsu
import diffusers
CKPT = r"C:\AI\ComfyUI_windows_portable\ComfyUI\models\checkpoints\arthemyComicsXL_v20.safetensors"
_orig = diffusers.StableDiffusionXLPipeline.from_pretrained
def _single(*a, **k):
    p = diffusers.StableDiffusionXLPipeline.from_single_file(CKPT, torch_dtype=torch.float16)
    p.to(dtype=torch.float16)   # diffusers 0.25 ignoriert torch_dtype teilweise bei Einzeldateien
    print("dtype unet", p.unet.dtype, flush=True)
    return p
diffusers.StableDiffusionXLPipeline.from_pretrained = _single
from PIL import Image
from pulid import pipeline_v1_1
pipeline_v1_1.StableDiffusionXLPipeline.from_pretrained = _single
# Gewichte liegen schon lokal (per curl geladen) -> keine erneute Hub-Abfrage
_snap, _hfd = pipeline_v1_1.snapshot_download, pipeline_v1_1.hf_hub_download
def _snap_local(repo, local_dir=None, **k):
    if local_dir and os.path.exists(os.path.join(local_dir, "glintr100.onnx")): return local_dir
    return _snap(repo, local_dir=local_dir, **k)
def _hfd_local(repo, filename, local_dir=None, **k):
    p = os.path.join(local_dir or "", filename)
    if local_dir and os.path.exists(p): return p
    return _hfd(repo, filename, local_dir=local_dir, **k)
pipeline_v1_1.snapshot_download = _snap_local; pipeline_v1_1.hf_hub_download = _hfd_local

@torch.inference_mode()
def main(face, prompt, neg, out, w, h, seed, id_scale):
    pipe = pipeline_v1_1.PuLIDPipeline(sampler="dpmpp_2m")
    pipe.pipe.vae.to(torch.float32)
    img = np.array(Image.open(face).convert("RGB"))
    try:
        unc, emb = pipe.get_id_embedding([img])
    except Exception as e:
        print("KEIN_GESICHT", e, flush=True); sys.exit(3)
    # Speicher sparen: Gesichts-/CLIP-Modelle von der Grafikkarte, VAE gekachelt dekodieren
    for m in ("clip_vision_model",):
        try: getattr(pipe, m).to("cpu")
        except Exception: pass
    try: pipe.face_helper.face_parse.to("cpu"); pipe.face_helper.face_det.to("cpu")
    except Exception: pass
    v = pipe.pipe.vae; v.enable_tiling(); v.enable_slicing(); v.tile_sample_min_size = 512; v.tile_latent_min_size = 64
    import gc; gc.collect(); torch.cuda.empty_cache()
    res = pipe.inference(prompt, (1, int(h), int(w)), neg, emb, unc, float(id_scale), 6.0, 25, int(seed))
    res = res[0] if isinstance(res, (list, tuple)) else res
    (res if isinstance(res, Image.Image) else Image.fromarray(np.array(res))).save(out)
    print("OK", out, flush=True)

if __name__ == "__main__":
    main(*sys.argv[1:9])
