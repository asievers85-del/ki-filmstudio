# -*- coding: utf-8 -*-
"""Chatterbox-TTS (MIT, kommerziell nutzbar) als kleiner lokaler Dienst auf 127.0.0.1:7871.
Läuft im eigenen venv (C:\\AI\\filmstudio\\venvs\\chatterbox). Beendet sich nach 10 Minuten Leerlauf."""
import json, os, sys, threading, time, traceback
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
os.environ.setdefault("HF_HOME", r"C:\AI\filmstudio\hf_cache")
PORT = 7871
IDLE = 600
model = None; last = time.time(); lock = threading.Lock()

def get_model():
    global model
    if model is None:
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        model = ChatterboxMultilingualTTS.from_pretrained(device="cuda" if torch.cuda.is_available() else "cpu")
    return model

def unload():
    global model
    if model is not None:
        model = None
        import gc, torch; gc.collect(); torch.cuda.empty_cache()

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, obj, code=200):
        b = json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        self.reply({"ok": True, "loaded": model is not None})
    def do_POST(self):
        global last
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n) or b"{}")
        last = time.time()
        try:
            if self.path == "/unload":
                with lock: unload()
                return self.reply({"ok": True})
            if self.path == "/tts":
                import torch, torchaudio
                with lock:
                    m = get_model()
                    if d.get("seed") is not None: torch.manual_seed(int(d["seed"]))
                    kw = {"language_id": d.get("language", "de"), "exaggeration": float(d.get("exaggeration", 0.5)),
                          "cfg_weight": float(d.get("cfg_weight", 0.5))}
                    if d.get("ref"): kw["audio_prompt_path"] = d["ref"]
                    wav = m.generate(d["text"], **kw)
                    torchaudio.save(d["out"], wav.cpu(), m.sr)
                last = time.time()
                return self.reply({"ok": True, "out": d["out"]})
            self.reply({"error": "unbekannt"}, 404)
        except Exception as e:
            traceback.print_exc(); self.reply({"error": str(e)[:500]}, 500)

def idle_watch(srv):
    while True:
        time.sleep(20)
        if time.time() - last > IDLE:
            srv.shutdown(); return

if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    threading.Thread(target=idle_watch, args=(srv,), daemon=True).start()
    print("chatterbox bereit", flush=True)
    srv.serve_forever()
