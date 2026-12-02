"""E2E thật: đăng ký công nhân + Face ID qua API sống (pipeline ArcFace thật, không mock)."""
import sys, os, json, time, glob, base64
sys.path.insert(0, "D:/DA1/demo_safe_worker")
import requests

BASE = "http://127.0.0.1:8021"
S = requests.Session(); S.trust_env = False
def jpost(p, **kw): return S.post(BASE + p, timeout=180, **kw)
def jput(p, **kw): return S.put(BASE + p, timeout=180, **kw)

r = jpost("/api/auth/login", json={"username": "hr_demo", "password": "hr123"})
tok = r.json()["access_token"]; H = {"Authorization": f"Bearer {tok}"}
print("login:", r.status_code)

code = "E2E" + str(int(time.time()) % 100000)
r = jpost("/api/workers/", headers=H, json={
    "worker_code": code, "full_name": "Nguyen Van E2E", "phone": "0901234567",
    "gender": "MALE", "status": "ACTIVE"})
print("create worker:", r.status_code)
if r.status_code not in (200, 201): print(r.text[:600]); sys.exit(1)
w = r.json().get("data", r.json()); wid = w["id"]
print("worker id:", wid, code, "| face:", w.get("face_registration_status"))

r = jpost(f"/api/workers/{wid}/face-consent", headers=H, json={"consent_granted": True, "notes": "E2E"})
print("consent:", r.status_code, r.text[:150])

r = jpost(f"/api/workers/{wid}/face-scan/sessions", headers=H,
          json={"consent_ack": True, "is_re_register": False})
print("start session:", r.status_code, r.text[:250])
if r.status_code not in (200, 201): sys.exit(1)
sid = r.json()["session"]["scan_id"]
print("scan_id:", sid)

# Nạp landmark THẬT từ phiên quét trước đó (worker_34) cho đủ 4 góc
srcs = glob.glob("storage/face_scans/worker_34/face_mesh/*_landmarks.json")
store = json.load(open(srcs[0], encoding="utf-8"))
poses_src = store.get("poses", {})
print("poses available:", {k: len(v) for k, v in poses_src.items()})
topo = store.get("topology")

for i, pose in enumerate(["FRONT", "LEFT", "RIGHT", "FINAL"]):
    fr = poses_src.get(pose) or []
    if not fr: print("MISSING", pose); continue
    frames = []
    for f in fr[:2]:
        fp = os.path.join("storage/_e2e_frames", f"{pose}.jpg")
        b64 = base64.b64encode(open(fp, "rb").read()).decode() if os.path.exists(fp) else ""
        frames.append({
            "image_base64": b64,
            "landmarks": f["landmarks"],
            "keypoints5": f.get("keypoints5") or [],
            "transform_matrix": f.get("transform"),
            "yaw": f.get("yaw", 0.0),
            "pitch": f.get("pitch", 0.0),
            "roll": f.get("roll", 0.0),
            "quality_hint": f.get("quality", 0.9),
            "face_count": 1,
        })
    body = {"pose": pose, "frames": frames}
    if i == 0 and topo: body["topology_edges"] = topo
    r = jput(f"/api/workers/{wid}/face-scan/sessions/{sid}/poses", headers=H, json=body)
    print(f"pose {pose} ({len(frames)} frames):", r.status_code, r.text[:180])

r = jpost(f"/api/workers/{wid}/face-scan/sessions/{sid}/complete", headers=H)
print("complete:", r.status_code)
print(r.text[:900])
if r.status_code >= 400: sys.exit(2)
out = r.json()
print("=> embeddings_created:", out.get("embeddings_created"), "| face_status:", out.get("face_status"))

# Đọc lại hồ sơ
r = S.get(BASE + f"/api/workers/{wid}", headers=H, timeout=60)
d = r.json().get("data", r.json())
print("verify worker:", d.get("worker_code"), d.get("face_registration_status"), d.get("face_registered_at"))
print("WID=", wid)
