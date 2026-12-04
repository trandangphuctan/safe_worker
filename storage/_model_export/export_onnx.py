"""Export 2.7_80x80_MiniFASNetV2.pth -> MiniFASNetV2.onnx (có đóng gói chuyển BGR->RGB).

Model gốc train trên ảnh RGB (cv2 BGR -> torchvision ToTensor trên PIL RGB).
Runtime của Safe Worker sẽ đưa vào BGR đã chia 255. Để tránh phải đổi kênh thủ công
(một thao tác dễ sai), graph ONNX đóng gói một Conv 1x1 hoán vị kênh ở tầng đầu.
"""
import sys, torch
sys.path.insert(0, "storage/_model_export")
import MiniFASNet as M
from collections import OrderedDict

sd = torch.load("storage/_model_export/2.7_80x80_MiniFASNetV2.pth", map_location="cpu", weights_only=False)
clean = OrderedDict((k[7:] if k.startswith("module.") else k, v) for k, v in sd.items())
model = M.MiniFASNetV2(conv6_kernel=(5, 5))
model.load_state_dict(clean, strict=True)
model.eval()


class Wrapper(torch.nn.Module):
    def __init__(self, m, perm):
        super().__init__()
        self.m = m
        conv = torch.nn.Conv2d(3, 3, 1, bias=False)
        with torch.no_grad():
            conv.weight.copy_(perm.reshape(3, 3, 1, 1))
        self.ch = conv

    def forward(self, x):
        # x: BGR [0,1] -> ch(): RGB [0,1] -> model gốc (đã train trên RGB)
        return torch.softmax(self.m(self.ch(x)), dim=1)


# out_c = sum_in perm[c, in] * x[in];  RGB = [BGR[2], BGR[1], BGR[0]]
perm = torch.tensor([[0., 0., 1.],
                     [0., 1., 0.],
                     [1., 0., 0.]])
wrap = Wrapper(model, perm).eval()

torch.manual_seed(0)
with torch.no_grad():
    bgr = torch.rand(1, 3, 80, 80)
    ref = torch.softmax(model(bgr[:, [2, 1, 0]]), dim=1)  # đổi BGR -> RGB
    out = wrap(bgr)
print("wrapper vs manual RGB max diff:", float((ref - out).abs().max()))
assert torch.allclose(ref, out, atol=1e-6)

with torch.no_grad():
    logits = model(torch.zeros(1, 3, 80, 80))
    print("torch logits (black RGB):", logits.tolist())

torch.onnx.export(
    wrap, torch.zeros(1, 3, 80, 80),
    "models/minifasnet/MiniFASNetV2.onnx",
    input_names=["input"], output_names=["probs"],
    opset_version=17, do_constant_folding=True,
    dynamo=False,
)
print("exported")
