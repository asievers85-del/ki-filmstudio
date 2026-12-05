# -*- coding: utf-8 -*-
"""CapCut-Entwurf aus einem Manifest erzeugen (laeuft im capcut_venv mit pycapcut 0.0.4).
Aufruf: python capcut_export.py manifest.json
manifest: {name, width, height, fps, clips:[{path}], srt: optional, drafts_dir: optional}"""
import json, os, sys
import pycapcut as cc
from pycapcut import trange
from pymediainfo import MediaInfo

def dur_us(path):
    mi = MediaInfo.parse(path)
    for t in mi.tracks:
        if t.track_type in ("General", "Video") and t.duration:
            return int(float(t.duration) * 1000)
    raise RuntimeError("Dauer unbekannt: " + path)

def main():
    m = json.load(open(sys.argv[1], encoding="utf-8"))
    drafts = m.get("drafts_dir") or os.path.join(os.environ["LOCALAPPDATA"], "CapCut", "User Data", "Projects", "com.lveditor.draft")
    folder = cc.DraftFolder(drafts)
    name = m["name"]
    # nie bestehende Entwuerfe ueberschreiben
    base, i = name, 2
    while os.path.exists(os.path.join(drafts, name)):
        name = f"{base}_{i}"; i += 1
    script = folder.create_draft(name, int(m["width"]), int(m["height"]), int(m.get("fps", 30)))
    script.add_track(cc.TrackType.video)
    t = 0
    for c in m["clips"]:
        mat = cc.VideoMaterial(c["path"])
        d = mat.duration
        seg = cc.VideoSegment(mat, trange(t, d))
        script.add_segment(seg)
        t += d
    if m.get("srt") and os.path.exists(m["srt"]):
        script.import_srt(m["srt"], track_name="Untertitel",
                          text_style=cc.TextStyle(size=7, bold=True, align=1, auto_wrapping=True),
                          clip_settings=cc.ClipSettings(transform_y=-0.6))
    script.save()
    # Projektliste: Dauer + Vorschaubild setzen
    dpath = os.path.join(drafts, name)
    try:
        mp = os.path.join(dpath, "draft_meta_info.json")
        meta = json.load(open(mp, encoding="utf-8"))
        meta["tm_duration"] = int(t); meta["draft_name"] = name
        meta["draft_fold_path"] = dpath.replace("\\", "/"); meta["draft_root_path"] = drafts.replace("\\", "/")
        json.dump(meta, open(mp, "w", encoding="utf-8"), ensure_ascii=False)
        if m.get("cover") and os.path.exists(m["cover"]):
            from PIL import Image
            im = Image.open(m["cover"]).convert("RGB"); im.thumbnail((540, 960)); im.save(os.path.join(dpath, "draft_cover.jpg"), quality=88)
    except Exception as e:
        print("meta warn", e, file=sys.stderr)
    print(json.dumps({"draft": name, "path": os.path.join(drafts, name), "duration_s": t / 1e6}))

if __name__ == "__main__":
    main()
