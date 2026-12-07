import json, sys, os

path = sys.argv[1]
with open(path, encoding="utf-8") as f:
    d = json.load(f)

print("top keys:", list(d.keys()))
print("version", d.get("version"), "new_version", d.get("new_version"), "app", d.get("platform", {}).get("app_version"))
print("canvas", d["canvas_config"], "duration", d["duration"], "fps", d.get("fps"))
print()
print("== materials ==")
for k, v in d["materials"].items():
    if isinstance(v, list) and v:
        print(f"  {k}: {len(v)}")
print()
print("== tracks ==")
for t in d["tracks"]:
    print(f"  type={t['type']} attr={t.get('attribute')} flag={t.get('flag')} segs={len(t['segments'])}")
    for s in t["segments"][:3]:
        print(f"     target={s['target_timerange']} src={s.get('source_timerange')} mat={s['material_id'][:8]} refs={len(s.get('extra_material_refs', []))} kf={len(s.get('common_keyframes', []))}")
