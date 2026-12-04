# MiniFASNetV2 Face Anti-Spoofing Model

Model checkpoint được sử dụng: **2.7_80x80_MiniFASNetV2** từ dự án [Silent-Face-Anti-Spoofing](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing).

## File cần có

```text
models/minifasnet/
├── MiniFASNetV2.onnx      <- file model ONNX (không commit lên Git, đã ignored)
├── model_source.json      <- nguồn gốc, checksum, input/output shapes, license
└── README.md              <- file này
```

## SHA256

```text
MiniFASNetV2.onnx:
fc892ba81915fbef51310073648701020be462dec83c6748c4d71977bd576117
```

Kiểm tra nhanh trên Windows (PowerShell):

```powershell
Get-FileHash models/minifasnet/MiniFASNetV2.onnx -Algorithm SHA256
```

Hoặc trên Linux/macOS/WSL:

```bash
sha256sum models/minifasnet/MiniFASNetV2.onnx
```

## Tải model từ nguồn gốc

Bản ONNX này được export từ checkpoint PyTorch chính thức.

1. Tải file `.pth` gốc:

```bash
wget https://raw.githubusercontent.com/minivision-ai/Silent-Face-Anti-Spoofing/b6d5f04ad78778917853b25c778acef6d5626d15/resources/anti_spoof_models/2.7_80x80_MiniFASNetV2.pth
```

2. Kiểm tra SHA256 của file `.pht`:

```text
a5eb02e1843f19b5386b953cc4c9f011c3f985d0ee2bb9819eea9a142099bec0
```

3. Export sang ONNX bằng script trong thư mục `storage/_model_export/`:

```bash
python storage/_model_export/export_onnx.py
```

Script yêu cầu PyTorch + `onnxscript` (chỉ cần trong môi trường export, không cần khi chạy production).

```bash
pip install onnxscript
```

> **Lưu ý:** `MiniFASNetV2.onnx` đã được tích hợp sẵn phép hoán vị BGR→RGB và softmax trong graph, nên runtime chỉ cần đưa vào ảnh BGR đã chia 255 với kích thước `[1, 3, 80, 80]`.

## Nếu model bị xóa / cần tải lại

1. Kiểm tra `model_source.json` để xác minh nguồn gốc và checksum.
2. Tải lại `.pth` từ URL ở trên, export ONNX theo script, và đối chiếu SHA256 với `model_source.json`.
3. **KHÔNG sử dụng** checkpoint không rõ nguồn gốc hoặc checksum không khớp.

## Cấu hình `.env`

```env
LIVENESS_ENABLED=true
LIVENESS_MODEL_PATH=models/minifasnet/MiniFASNetV2.onnx
LIVENESS_MODEL_TYPE=minifasnet_v2
LIVENESS_THRESHOLD=0.5
LIVENESS_REQUIRE_ON_ATTENDANCE=false
```

Ngưỡng `LIVENESS_THRESHOLD` cần được hiệu chỉnh trên dữ liệu kiểm thử thực tế đã gán nhãn trước khi bật `LIVENESS_REQUIRE_ON_ATTENDANCE=true`.

## Input / Output

- Input: `input` float32 `[1, 3, 80, 80]` — ảnh BGR đã crop theo tỷ lệ 2.7 và chia 255.
- Output: `probs` float32 `[1, 3]` — softmax xác suất, thứ tự lớp `[fake, real, fake]`.

## License

Apache-2.0 theo license của repository `minivision-ai/Silent-Face-Anti-Spoofing`.
