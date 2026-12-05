# -*- coding: utf-8 -*-
"""Startet ComfyUI (falls noetig), VoiceStudio (falls noetig) und das KI-Filmstudio."""
import os, subprocess, sys, time
from pathlib import Path
APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))
import studio_core as sc

LOGS = Path(r"C:\AI\filmstudio\logs"); LOGS.mkdir(parents=True, exist_ok=True)
NO_WIN = 0x08000000
# Hintergrund-Programme startet das Studio selbst, sobald ein Auftrag sie braucht
# (und beendet sie wieder, wenn eine Weile nichts zu tun ist).
if not sc.comfy_alive():
    sc.comfy_launch()
sys.argv.append("--wait-backends")
import server
server.main()
