# -*- coding: utf-8 -*-
"""Bild-Studio: SDXL (Arthemy Comics XL) mit Stil-Vorlagen, optional IPAdapter (Figur aus Referenzbild) und PuLID (Gesicht fixieren)."""
import os, random, shutil, time
from pathlib import Path
import studio_core as sc
from studio_core import log, COMFY_IN, COMFY_ROOT

CKPT = "arthemyComicsXL_v20.safetensors"
UPSCALE = "RealESRGAN_x2plus.pth"
IPA_FILE = COMFY_ROOT / "models" / "ipadapter" / "ip-adapter-plus_sdxl_vit-h.safetensors"
SAFE_NEG = ("nsfw, nude, naked, sexual, erotic, cleavage, lingerie, underwear, watermark, signature, text, letters, words, "
            "typography, blurry, lowres, bad anatomy, extra fingers, deformed, ugly, jpeg artifacts")
STYLES = {
    "Comic": ("2D European comic book illustration, thick black line art, flat vivid colors, exaggerated expressions, clean shapes, humorous", ""),
    "Anime": ("anime style illustration, cel shading, clean line art, vibrant colors, expressive eyes, anime key visual", "photo, 3d render"),
    "Realistisch": ("photorealistic cinematic photo, natural lighting, highly detailed, 35mm film still, realistic skin and materials",
                    "cartoon, comic, anime, drawing, illustration, line art"),
    "Pixar-artig": ("3D animated family movie still, cute stylized characters, soft global illumination, subsurface scattering, big expressive eyes, polished CGI",
                    "2d, flat, line art, photo"),
    "Puppen": ("handmade felt puppets, furry muppet-style puppets with big eyes, soft fabric and fur texture, small puppet theater stage, warm studio lighting",
               "human, real person, photo of people"),
}
SIZES = {"9:16": (768, 1344, 1080, 1920), "16:9": (1344, 768, 1920, 1080), "1:1": (1024, 1024, 1080, 1080)}

_ipa = None
def ipadapter_available():
    global _ipa
    if _ipa is None or _ipa is False:
        try:
            oi = sc.http("GET", sc.COMFY + "/object_info/IPAdapterUnifiedLoader", timeout=10)
            _ipa = bool(oi) and IPA_FILE.exists()
        except Exception:
            _ipa = False
    return _ipa

def ipadapter_installed():
    """ohne laufendes ComfyUI: Dateien vorhanden?"""
    return IPA_FILE.exists() and (COMFY_ROOT / "custom_nodes" / "ComfyUI_IPAdapter_plus").exists()

def style_prompt(prompt, style, figur_text=""):
    pre, neg = STYLES.get(style or "Comic", STYLES["Comic"])
    pos = ", ".join(x for x in [pre, figur_text, prompt] if x)
    return pos, ", ".join(x for x in [neg, SAFE_NEG] if x)

def workflow(pos, neg, seed, w, h, tw, th, prefix, ref_name=None, ref_weight=0.75, steps=28):
    P = {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CKPT}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": pos, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["4", 1]}},
        "3": {"class_type": "KSampler", "inputs": {"seed": int(seed), "steps": steps, "cfg": 6.0, "sampler_name": "euler",
              "scheduler": "normal", "denoise": 1.0, "model": ["4", 0], "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "10": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALE}},
        "9": {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["10", 0], "image": ["8", 0]}},
        "11": {"class_type": "ImageScale", "inputs": {"upscale_method": "lanczos", "width": tw, "height": th, "crop": "center", "image": ["9", 0]}},
        "12": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["11", 0]}},
    }
    if ref_name:
        P["20"] = {"class_type": "LoadImage", "inputs": {"image": ref_name}}
        P["21"] = {"class_type": "IPAdapterUnifiedLoader", "inputs": {"model": ["4", 0], "preset": "PLUS (high strength)"}}
        P["22"] = {"class_type": "IPAdapterAdvanced", "inputs": {"model": ["21", 0], "ipadapter": ["21", 1], "image": ["20", 0],
                   "weight": float(ref_weight), "weight_type": "linear", "combine_embeds": "concat", "start_at": 0.0, "end_at": 1.0,
                   "embeds_scaling": "V only"}}
        P["3"]["inputs"]["model"] = ["22", 0]
    return P

def gen_image(prompt, out_png, style="Comic", aspect="9:16", seed=None, figur=None, ref_weight=0.75, face_fix=False, cb=None, tag="img"):
    """figur: dict aus der Figuren-Bibliothek (bild, prompt). Gibt Pfad zurück."""
    seed = seed if seed is not None else random.randint(1, 2**31)
    w, h, tw, th = SIZES.get(aspect, SIZES["9:16"])
    pos, neg = style_prompt(prompt, style, (figur or {}).get("prompt", ""))
    ref = (figur or {}).get("bild")
    Path(out_png).parent.mkdir(parents=True, exist_ok=True)
    if face_fix and ref:
        import engines
        if engines.status().get("pulid"):
            tmp = str(out_png) + ".pulid.png"
            try:
                engines.pulid_image(ref, pos, neg, tmp, w, h, seed, cb)
                _upscale_file(tmp, out_png, tw, th); os.remove(tmp)
                return out_png
            except Exception as e:
                log(f"Gesicht fixieren klappt bei diesem Bild nicht (kein echtes Gesicht erkannt?) – nutze Referenzbild", cb)
        log("Gesicht fixieren (PuLID) ist nicht installiert – nutze Referenzbild", cb)
    ref_name = None
    if ref and os.path.exists(ref):
        if ipadapter_available():
            ref_name = f"fs_ref_{Path(ref).stem}{Path(ref).suffix}"
            shutil.copy(ref, COMFY_IN / ref_name)
        else:
            log("IPAdapter noch nicht verfügbar – Figur nur über Beschreibung", cb)
    e = sc.comfy_run(workflow(pos, neg, seed, w, h, tw, th, f"filmstudio/{tag}", ref_name, ref_weight), progress=cb, label="Bild")
    outs = sc.find_outputs(e, (".png",))
    if not outs: raise RuntimeError("Kein Bild von ComfyUI")
    shutil.move(str(outs[0]), str(out_png))
    return out_png

def _upscale_file(src, dst, tw, th):
    name = f"fs_up_{int(time.time()*1000)}.png"; shutil.copy(src, COMFY_IN / name)
    P = {"1": {"class_type": "LoadImage", "inputs": {"image": name}},
         "10": {"class_type": "UpscaleModelLoader", "inputs": {"model_name": UPSCALE}},
         "9": {"class_type": "ImageUpscaleWithModel", "inputs": {"upscale_model": ["10", 0], "image": ["1", 0]}},
         "11": {"class_type": "ImageScale", "inputs": {"upscale_method": "lanczos", "width": tw, "height": th, "crop": "center", "image": ["9", 0]}},
         "12": {"class_type": "SaveImage", "inputs": {"filename_prefix": "filmstudio/up", "images": ["11", 0]}}}
    e = sc.comfy_run(P, label="Hochskalieren"); outs = sc.find_outputs(e, (".png",))
    shutil.move(str(outs[0]), str(dst))

FONTS = [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf"]

def _font(size):
    from PIL import ImageFont
    fp = next((p for p in FONTS if os.path.exists(p)), None)
    return ImageFont.truetype(fp, size) if fp else ImageFont.load_default()

def _wrap(text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.getbbox(t)[2] <= max_w or not cur: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines

def overlay_text(src, dst, text, pos="unten", color=(255, 227, 70)):
    """Text-Einblendung (Banner) auf ein Bild"""
    from PIL import Image, ImageDraw
    im = Image.open(src).convert("RGBA"); W, H = im.size
    size = int(W * 0.085)
    while True:
        font = _font(size); lines = _wrap(text, font, int(W * 0.86))
        lh = font.getbbox("Ag")[3] + 10; th = lh * len(lines)
        if th <= H * 0.22 or size <= 30: break
        size -= 4
    pad = 26; bh = th + 2 * pad
    y0 = int(H * 0.10) if pos == "oben" else H - bh - int(H * 0.20)
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rounded_rectangle([int(W * 0.04), y0, int(W * 0.96), y0 + bh], radius=24, fill=(0, 0, 0, 200))
    y = y0 + pad
    for ln in lines:
        lw = font.getbbox(ln)[2]
        d.text(((W - lw) // 2, y), ln, font=font, fill=color + (255,), stroke_width=max(2, size // 14), stroke_fill=(0, 0, 0, 255))
        y += lh
    Image.alpha_composite(im, lay).convert("RGB").save(dst)
    return dst

def thumbnail(src_img, dst, title):
    """Cover-Bild: großer Titel oben auf einem Standbild"""
    from PIL import Image, ImageDraw, ImageEnhance
    im = Image.open(src_img).convert("RGB"); W, H = im.size
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.25)).enhance(1.1).convert("RGBA")
    size = int(W * 0.12)
    while True:
        font = _font(size); lines = _wrap(title.upper(), font, int(W * 0.9))
        lh = font.getbbox("AG")[3] + 12
        if lh * len(lines) <= H * 0.3 or size <= 36: break
        size -= 4
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    d.rectangle([0, 0, W, int(H * 0.08) + lh * len(lines) + 40], fill=(0, 0, 0, 120))
    y = int(H * 0.06)
    for ln in lines:
        lw = font.getbbox(ln)[2]
        d.text(((W - lw) // 2, y), ln, font=font, fill=(255, 235, 60, 255), stroke_width=max(3, size // 10), stroke_fill=(0, 0, 0, 255))
        y += lh
    Image.alpha_composite(im, lay).convert("RGB").save(dst, quality=92)
    return dst

def contact_sheet(images, dst, cols=4):
    from PIL import Image
    ims = [Image.open(p).convert("RGB") for p in images]
    if not ims: return None
    tw = 270; th = int(tw * ims[0].height / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (20, 20, 20))
    for i, im in enumerate(ims):
        sheet.paste(im.resize((tw, th)), ((i % cols) * tw, (i // cols) * th))
    sheet.save(dst, quality=88); return dst
