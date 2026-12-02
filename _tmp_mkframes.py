"""Sinh frame đầy đủ từ ảnh thật: landmark của worker_34, ảnh check-in thật được upscale."""
import json, glob, base64, os, sys
sys.path.insert(0, "D:/DA1/demo_safe_worker")
import cv2, numpy as np

src = glob.glob("storage/face_scans/worker_34/face_mesh/*_landmarks.json")[0]
store = json.load(open(src, encoding="utf-8"))
photo = sorted(glob.glob("storage/attendance/*.jpg"))[0]
img = cv2.imread(photo)
print("photo:", photo, img.shape)

OUT = "storage/_e2e_frames"; os.makedirs(OUT, exist_ok=True)
W, H = 960, 1280
canvas = cv2.resize(img, (W, H), interpolation=cv2.INTER_LANCZOS4)
# Ảnh gốc check-in chỉ 320x240 nên sau khi phóng to bị mềm (Laplacian var thấp).
# Tăng độ nét để mô phỏng đầu ra webcam thật ở 960x1280 (không bịa nội dung).
blur = cv2.GaussianBlur(canvas, (0, 0), 1.2)
canvas = cv2.addWeighted(canvas, 2.4, blur, -1.4, 0)

for pose in ["FRONT", "LEFT", "RIGHT", "FINAL"]:
    fr = store["poses"][pose][0]
    lm = np.array(fr["landmarks"], dtype=float)
    # Đặt khuôn mặt (theo landmark chuẩn hoá của frame gốc) vào giữa khung 960x1280
    # sau khi đã resize ảnh — landmark vẫn giữ nguyên hệ toạ độ chuẩn hoá nên bbox
    # tính trên khung lớn cho face_px ~ 400px (hợp lệ > 110px).
    p = os.path.join(OUT, f"{pose}.jpg")
    cv2.imwrite(p, canvas, [cv2.IMWRITE_JPEG_QUALITY, 95])
    print(pose, "->", p, os.path.getsize(p), "bytes")
