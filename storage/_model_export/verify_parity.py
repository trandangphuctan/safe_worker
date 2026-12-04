import sys, torch, numpy as np, onnxruntime as ort
sys.path.insert(0, "storage/_model_export")
import MiniFASNet as M
from collections import OrderedDict
rng = np.random.default_rng(0)

sd = torch.load("storage/_model_export/2.7_80x80_MiniFASNetV2.pth", map_location="cpu", weights_only=False)
model = M.MiniFASNetV2(conv6_kernel=(5, 5))
model.load_state_dict(OrderedDict((k[7:] if k.startswith("module.") else k, v) for k, v in sd.items()), strict=True)
model.eval()
sess = ort.InferenceSession("models/minifasnet/MiniFASNetV2.onnx", providers=["CPUExecutionProvider"])

maxdiff = 0.0
for trial in range(5):
    # Ảnh BGR uint8 -> /255 -> NCHW (đúng preprocessing runtime)
    img_bgr = rng.integers(0, 256, (80, 80, 3), dtype=np.uint8)
    blob_bgr = (img_bgr.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
    # Reference: model gốc nhận ảnh RGB = BGR[..., ::-1]
    rgb = img_bgr[:, :, ::-1].astype(np.float32) / 255.0
    rgb_blob = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
    with torch.no_grad():
        p_torch = torch.softmax(model(torch.from_numpy(rgb_blob)), dim=1).numpy()[0]
    p_ort = sess.run(None, {"input": blob_bgr})[0][0]
    d = float(np.max(np.abs(p_torch - p_ort)))
    maxdiff = max(maxdiff, d)
    print(f"trial {trial}: torch_rgb={p_torch.round(6).tolist()} ort_bgr={p_ort.round(6).tolist()} diff={d:.2e}")
print("MAX_ABS_DIFF", maxdiff)
