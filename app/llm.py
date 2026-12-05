# -*- coding: utf-8 -*-
"""KI-Skript-Assistent über die lokale OmniRoute (Combo hermes-free). Der Schlüssel wird nie ausgegeben."""
import json, os, re, time, urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:20128/v1"
MODEL = "hermes-free"
_KEY = None

def _key():
    global _KEY
    if _KEY: return _KEY
    k = os.environ.get("OMNIROUTE_API_KEY")
    if not k:
        for p in (Path(r"C:\AI\filmstudio\secrets\omniroute.key"), Path(os.environ.get("LOCALAPPDATA", "")) / "hermes" / ".env"):
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if p.suffix == ".key":
                k = txt.strip()
            else:
                m = re.search(r"^\s*OMNIROUTE_API_KEY\s*=\s*['\"]?([^'\"\r\n]+)", txt, re.M)
                k = m.group(1).strip() if m else None
            if k: break
    _KEY = k
    return k

def available():
    try:
        req = urllib.request.Request(BASE + "/models", headers={"Authorization": f"Bearer {_key() or ''}"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False

def chat(prompt, system="Du bist ein hilfreicher deutscher Drehbuchautor.", temperature=0.8, max_tokens=2500, retries=3):
    body = {"model": MODEL, "temperature": temperature, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    last = None
    for a in range(retries):
        try:
            req = urllib.request.Request(BASE + "/chat/completions", data=json.dumps(body).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {_key() or ''}"})
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.loads(r.read().decode("utf-8"))
            txt = d["choices"][0]["message"].get("content") or ""
            txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S).strip()
            if txt: return txt
            last = "leere Antwort"
        except Exception as e:
            last = str(e)[:200]
        time.sleep(2 + 3 * a)
    raise RuntimeError(f"Skript-Assistent nicht erreichbar ({last})")

def chat_json(prompt, system=None, retries=3):
    sysmsg = (system or "Du bist ein deutscher Drehbuchautor.") + " Antworte ausschließlich mit gültigem JSON, ohne Erklärungen, ohne Markdown."
    err = None
    for a in range(retries):
        txt = chat(prompt, sysmsg, temperature=0.7 if a == 0 else 0.4)
        m = re.search(r"\{.*\}|\[.*\]", txt, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception as e:
                err = e
        else:
            err = "kein JSON"
    raise RuntimeError(f"Skript-Assistent lieferte kein gültiges Ergebnis ({err})")

# ---------- konkrete Helfer ----------
def dialog(idee, left="Uwe", right="Horst", n=6, ton="witzig"):
    d = chat_json(f"""Schreibe einen kurzen {ton}en Dialog auf Deutsch zwischen zwei Filzpuppen: {left} (links) und {right} (rechts).
Thema/Idee: {idee}
Genau {n} Zeilen, abwechselnd, jede Zeile höchstens 15 Wörter, natürlich gesprochen, mit Pointe am Ende.
Format: {{"titel": "...", "zeilen": [{{"seite": "left", "text": "..."}}, {{"seite": "right", "text": "..."}}]}}""")
    lines = [{"side": "left" if str(z.get("seite", "left")).startswith("l") else "right", "text": str(z.get("text", "")).strip()}
             for z in d.get("zeilen", []) if str(z.get("text", "")).strip()]
    return {"titel": d.get("titel", idee[:40]), "lines": lines}

def tiktok(idee, n_bilder=10, sekunden=45, figuren_text="", ton="trocken-dokumentarisch, witzig"):
    d = chat_json(f"""Erstelle ein TikTok-Video (Hochformat, ca. {sekunden} Sekunden) auf Deutsch.
Idee: {idee}
Ton des Sprechers: {ton}. Familienfreundlich, keine echten Personen.
{('Wiederkehrende Figuren: ' + figuren_text) if figuren_text else ''}
Teile den Sprechertext in genau {n_bilder} Abschnitte (je 1-2 kurze Sätze). Zu jedem Abschnitt:
- "text": der gesprochene Satz (Deutsch)
- "bild": eine englische Bildbeschreibung für einen Bildgenerator (nur sichtbare Dinge, keine Schrift im Bild)
- "einblendung": kurzer Text-Overlay auf Deutsch, max. 6 Wörter
Format: {{"titel": "...", "hook": "...", "abschnitte": [{{"text": "...", "bild": "...", "einblendung": "..."}}], "hashtags": ["#..."]}}""")
    ab = [a for a in d.get("abschnitte", []) if a.get("text")]
    if not ab: raise RuntimeError("Skript-Assistent lieferte keine Abschnitte")
    return {"titel": d.get("titel", idee[:40]), "hook": d.get("hook", ""), "abschnitte": ab, "hashtags": d.get("hashtags", [])}

def kurzfilm(idee, n=4):
    d = chat_json(f"""Erstelle einen Kurzfilm mit genau {n} Szenen auf Deutsch. Idee: {idee}
Pro Szene: "text" = Sprechertext (1-2 Sätze, Deutsch), "bild" = englische Bildbeschreibung (filmisch, keine Schrift), "bewegung" = englische Kamera-/Bewegungsbeschreibung.
Format: {{"titel": "...", "szenen": [{{"text": "...", "bild": "...", "bewegung": "..."}}]}}""")
    return {"titel": d.get("titel", idee[:40]), "szenen": [s for s in d.get("szenen", []) if s.get("text")]}

def erklaer(idee, n=4):
    d = chat_json(f"""Erstelle ein Erklärvideo auf Deutsch zum Thema: {idee}
Genau {n} Absätze Sprechertext (je 2-3 einfache Sätze) und zu jedem Absatz eine englische Bildbeschreibung (klar, illustrativ, keine Schrift).
Format: {{"titel": "...", "absaetze": [{{"text": "...", "bild": "..."}}]}}""")
    return {"titel": d.get("titel", idee[:40]), "absaetze": [a for a in d.get("absaetze", []) if a.get("text")]}

def titel_hashtags(text, plattform="TikTok"):
    d = chat_json(f"""Schlage für dieses {plattform}-Video einen kurzen, klickstarken deutschen Titel (max. 60 Zeichen), eine Beschreibung (1-2 Sätze) und 8 passende Hashtags vor.
Inhalt: {text[:1500]}
Format: {{"titel": "...", "beschreibung": "...", "hashtags": ["#..."]}}""")
    return d

def bild_prompts(idee, n=4, stil=""):
    d = chat_json(f"""Erzeuge {n} abwechslungsreiche englische Bildbeschreibungen für einen Bildgenerator zum Thema: {idee}. {stil}
Nur sichtbare Dinge, keine Schrift im Bild. Format: {{"bilder": ["...", "..."]}}""")
    return [str(x) for x in d.get("bilder", [])][:n]
