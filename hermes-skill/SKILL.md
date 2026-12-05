---
name: filmstudio
description: "Videos und Bilder mit André's lokalem KI-Filmstudio machen (TikTok 60s, Uwe & Horst, Kurzfilm, Erklärvideo, Bilder) und Werkzeuge (Foto→Video, Video umstylen/verbessern/verlängern, Lippensync, Untertitel, Sprachaufnahme, Geräusche, Abschrift) – 'mach ein Video über X'."
version: 1.1.0
author: André / Grok Bot
license: MIT
platforms: [windows]
prerequisites:
  commands: [python]
metadata:
  hermes:
    tags: [Video, Media, TikTok, Filmstudio, ComfyUI, Local]
---

# KI-Filmstudio (lokal)

Erstellt komplette Videos auf diesem PC: Skript (über OmniRoute), Stimme, Bilder, Untertitel, Musik, Export.
Läuft nur lokal auf http://127.0.0.1:7870 – keine Anmeldung, kein Internet-Port.

## Wann benutzen

Wenn André sagt: „mach ein Video über …“, „TikTok über …“, „Uwe und Horst sollen über … reden“,
„Erklärvideo zu …“, „mach Bilder von …“.

## So geht's (CLI – bevorzugt)

Python des Filmstudios (startet den Server bei Bedarf selbst):

```
C:\AI\ComfyUI_windows_portable\python_embeded\python.exe C:\AI\filmstudio\app\filmstudio.py make --mode tiktok60 --idee "THEMA" --wait
```

Modi (`--mode`):
- `tiktok60` – 60-s-Hochkantvideo mit 10 Cartoon-Bildern, Stimme, Einblendungen, Untertiteln (Standard, ~10–15 Min.)
- `dialog` – Uwe & Horst (Puppen) reden über das Thema, mit Lippensync (~20–40 Min.)
- `film` – Kurzfilm mit bewegten Szenen (~30–60 Min.)
- `erklaervideo` – Erklärvideo 16:9 mit Bildern und Sprecher (~8–15 Min.)
- `bild` – Bilderserie (`--anzahl 4`)

Nützliche Optionen: `--preset tiktok|shorts|reels|youtube`, `--stil Comic|Anime|Realistisch|Pixar-artig|Puppen`,
`--figuren "Uwe,Horst"` (Namen aus der Figuren-Bibliothek, `filmstudio.py figuren` listet sie),
`--musik zufall`, `--sfx` (Soundeffekte), `--intro --outro --wasserzeichen`, `--ohne-untertitel`, `--lipsync schnell`.

Ohne `--wait` kommt sofort eine Job-ID zurück; dann später:
```
...\filmstudio.py status <id>     # Status + Restzeit
...\filmstudio.py wait <id>       # warten bis fertig
...\filmstudio.py list            # letzte Aufträge
```

Am Ende steht im JSON: `output` (MP4-Pfad), `cover` (Vorschaubild), `titel_vorschlag`, `hashtags`.
Videos liegen in `%USERPROFILE%\Videos\Filmstudio\`.

## Werkzeuge (eigene Dateien / Einzel-Funktionen)

```
...\filmstudio.py tool <aktion> [Optionen] --wait
```

| Aktion | Was | Wichtige Optionen | Dauer ca. |
|---|---|---|---|
| `foto_video` | Foto bewegt sich (Wan 2.2) | `--bild`, `--beschreibung`, `--kamera`, `--sekunden 5`, `--endbild` (Übergang, max 5 s) | 5 Min / 5 s |
| `text_video` | Szene aus Text → Bild → Video | `--idee`, `--stil`, `--format 9:16`, `--kamera`, `--sekunden` | 6 Min / 5 s |
| `foto_spricht` | Foto spricht Text oder Audio | `--bild`, `--text` + `--stimme` oder `--audio`, `--engine schnell\|qualitaet` | 2–8 Min |
| `video_stil` | eigenes Video als Comic/Anime/… (Bewegung bleibt) | `--video`, `--stil`, `--beschreibung`, `--max-sekunden 5`, `--stilbild` | 4 Min / 5 s |
| `video_besser` | 1080p + flüssiger (RIFE) | `--video`, `--flussiger 2`, `--ohne-hochskalieren` | 2–5 Min |
| `video_laenger` | Video weiterdrehen | `--video`, `--beschreibung`, `--sekunden` | 5 Min / 5 s |
| `lipsync` | eigenes Video + neuer Text/Ton | `--video`, `--text`/`--audio` | 2–4 Min |
| `untertitel` | Untertitel einbrennen + .srt | `--video`, `--art einbrennen\|datei` | 1–2 Min |
| `fertig` | Export-Format, Musik, Soundeffekte, Logo | `--video`, `--preset tiktok`, `--musik zufall`, `--sfx`, `--wasserzeichen` | 1–3 Min |
| `bild_besser` | Bild 2× vergrößern | `--bild` | 30 s |
| `bild_stil` | Foto als Comic/Anime/… | `--bild`, `--stil`, `--anzahl 2`, `--gesicht` | 1–2 Min |
| `sprache` | Text → MP3 | `--text`, `--stimme` | 30 s |
| `geraeusch` | Geräusch aus Beschreibung (MMAudio) | `--beschreibung "Donner"`, `--sekunden 6` | 1–2 Min |
| `transkript` | Audio/Video → Text + .srt | `--datei`, `--sprache de\|en\|auto` | 1 Min |

Kamera: `ruhig, zoom_rein, zoom_raus, links, rechts, kreisen, hoch, hand`. Dateipfade müssen auf diesem PC existieren.
Ergebnisse: Videos in `Videos\Filmstudio\`, Bilder in `...\Bilder\`, Ton in `...\Ton\`, Texte in `...\Texte\`.
HTTP: `POST /api/v1/make {"mode":"foto_video","bild":"C:\\pfad\\foto.jpg","kamera":"zoom_rein"}`.

## Alternative: HTTP (nur 127.0.0.1)

```
POST http://127.0.0.1:7870/api/v1/make   {"mode":"tiktok60","idee":"THEMA","preset":"tiktok","music":"zufall"}
→ {"id": "...", "eta_sekunden": 700, "status_url": ".../api/v1/status/<id>"}
GET  http://127.0.0.1:7870/api/v1/status/<id>   → status: wartet | läuft | fertig | Fehler, step, output
GET  http://127.0.0.1:7870/api/v1/jobs
```

## Regeln

- Lange Jobs: mit `--wait` laufen lassen oder alle paar Minuten `status` abfragen; nicht parallel viele starten (eine Grafikkarte – Jobs warten automatisch in der Schlange).
- André das Ergebnis mit Pfad, Titel-Vorschlag und Hashtags melden.
- Keine Inhalte posten/hochladen – nur erstellen.
