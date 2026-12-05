# -*- coding: utf-8 -*-
"""Wort-genaue Untertitel mit faster-whisper (large-v3-turbo). Aufruf: whisper_run.py audio.wav out.json [sprache]"""
import json, os, sys
try:
    import torch  # bringt CUDA/cuDNN-DLLs mit
    for p in (os.path.join(os.path.dirname(torch.__file__), "lib"),):
        if os.path.isdir(p): os.add_dll_directory(p); os.environ["PATH"] = p + ";" + os.environ["PATH"]
except Exception:
    pass
from faster_whisper import WhisperModel
MODEL = r"C:\AI\filmstudio\models\whisper-turbo"

def run(device, ctype, wav, lang):
    m = WhisperModel(MODEL, device=device, compute_type=ctype)
    segs, _ = m.transcribe(wav, language=None if lang in ("auto", "", None) else lang, word_timestamps=True, vad_filter=False, beam_size=5)
    return [{"word": w.word, "start": w.start, "end": w.end} for s in segs for w in (s.words or [])]

if __name__ == "__main__":
    wav, out = sys.argv[1], sys.argv[2]; lang = sys.argv[3] if len(sys.argv) > 3 else "de"
    try:
        words = run("cuda", "float16", wav, lang); dev = "cuda"
    except Exception as e:
        print("GPU nicht nutzbar, nehme CPU:", str(e)[:200], flush=True)
        words = run("cpu", "int8", wav, lang); dev = "cpu"
    json.dump({"words": words, "device": dev}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    print("OK", len(words), dev, flush=True)
