"""python3 tools/tripo/multiview.py art/raw/walker-tripo.glb

The walker's 3D source from Tripo's multiview-to-model (docs/superpowers/specs/blender-3d-twitter.md §3.2): uploads
art/references/view_{front,right,back}.png (split from character_sheet.png), each in the slot of the side it shows,
waits for the model and saves the GLB, its preview and the task's JSON next to it. Reads TRIPO_API_KEY from .env.
Each run is a paid task (about 100 credits with these settings); a failed one isn't charged.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
API = "https://openapi.tripo3d.ai/v3"  # the international platform; its keys are refused on the .com one (China)
NEEDS = 100  # credits a run takes with the settings below
VIEWS = ("front", "right", "back")  # the left slot stays empty: a mirrored right view would swap his parting


def key():
    for line in open(os.path.join(ROOT, ".env")):
        if line.startswith("TRIPO_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    sys.exit("TRIPO_API_KEY is not in .env")


def call(method, path, body=None, headers=None):
    req = urllib.request.Request(API + path, data=body, method=method,
                                 headers={"Authorization": f"Bearer {KEY}", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"{method} {path}: HTTP {e.code} {e.read().decode(errors='replace')[:500]}")
    if out.get("code") != 0:
        sys.exit(f"{method} {path}: {out}")
    return out["data"]


def upload(path):
    """POST /files as multipart/form-data, field "file"; returns its file token."""
    b = uuid.uuid4().hex
    head = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{os.path.basename(path)}"\r\n'
            "Content-Type: image/png\r\n\r\n").encode()
    body = head + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    return call("POST", "/files", body, {"Content-Type": f"multipart/form-data; boundary={b}"})["file_token"]


if __name__ == "__main__":
    out_path = os.path.abspath(sys.argv[1])
    stem = os.path.splitext(out_path)[0]
    KEY = key()
    balance = call("GET", "/account/balance")["balance"]
    if balance < NEEDS:
        sys.exit(f"Tripo API balance is {balance} credits; a run needs about {NEEDS}. Top up at platform.tripo3d.ai.")
    inputs = [{v: upload(os.path.join(ROOT, "art", "references", f"view_{v}.png"))} for v in VIEWS]
    print("uploaded", ", ".join(VIEWS), flush=True)
    task = call("POST", "/generation/multiview-to-model", json.dumps({
        "inputs": inputs,
        "model": "v3.1-20260211",
        "texture": True, "pbr": True,  # the colours and a normal map, to bake onto the web copy (spec §3.3.4)
        "texture_quality": "detailed",
        "texture_version": "v3.5-20260815", "delight": True,  # take any light baked into the sheet out of the colours
        "face_limit": 100000,  # the detailed source; the web copy is decimated from it in Blender
    }).encode(), {"Content-Type": "application/json"})["task_id"]
    print("task", task, flush=True)
    while True:
        t = call("GET", f"/tasks/{task}")
        if t["status"] == "success":
            break
        if t["status"] in ("failed", "cancelled", "banned", "expired"):
            sys.exit(f"task {task} {t['status']}: {t}")
        print(t["status"], t.get("progress"), flush=True)
        time.sleep(10)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    json.dump(t, open(stem + "-task.json", "w"), indent=2)  # first, so the paid result is never lost
    urllib.request.urlretrieve(t["output"]["model_url"], out_path)
    preview = t["output"].get("rendered_image_url")
    if preview:
        urllib.request.urlretrieve(preview, stem + "-preview" + os.path.splitext(preview.split("?")[0])[1])
    print("wrote", out_path, "credits", t.get("credits_consumed"), flush=True)
