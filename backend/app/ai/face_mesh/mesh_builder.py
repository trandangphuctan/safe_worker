"""
Dựng mô hình khuôn mặt 3D ƯỚC LƯỢNG từ chuỗi frame webcam RGB.

QUAN TRỌNG — giới hạn kỹ thuật (được ghi thẳng vào metadata của mọi mô hình):
    Webcam RGB không đo được chiều sâu thật. Module này dựng **lưới ước lượng**
    (estimated mesh) bằng cách:
        1. Nhận 478 landmark + ma trận biến đổi đầu (head pose) cho mỗi góc quét
           do MediaPipe Face Landmarker (chạy trong trình duyệt) cung cấp.
        2. Back-project landmark về không gian camera với giả định tiêu cự của webcam.
        3. Dùng ma trận quay của từng góc để đưa về không gian đầu (head space),
           rồi hợp nhất đa góc có trọng số theo độ "hướng về camera" của từng đỉnh.
    Đây KHÔNG phải point cloud từ cảm biến depth và KHÔNG phải bản tái tạo hình học
    chính xác về mặt đo lường. Chỉ khi `scan_type == "DEPTH_SENSOR_MESH"` (có depth
    camera thật) mới được ghi nhận là mô hình có chiều sâu thực.

Không có bước nào tạo dữ liệu giả: nếu thiếu landmark/ma trận, hàm sẽ báo lỗi rõ ràng
thay vì tự sinh hình học.
"""

from __future__ import annotations

import logging
import math
import struct
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

logger = logging.getLogger(__name__)

# Giả định trường nhìn ngang của webcam phổ thông (~63°). Chỉ dùng để quy đổi
# toạ độ chuẩn hoá sang không gian camera; không ảnh hưởng tới topology.
ASSUMED_HFOV_DEG = 63.0
# Khoảng cách giả định tới mặt (đơn vị tuỳ ý) — chỉ tạo tỉ lệ nhất quán.
ASSUMED_FACE_DISTANCE = 2.0


class MeshBuildError(RuntimeError):
    """Không thể dựng lưới từ dữ liệu landmark hiện có."""


# ──────────────────────────────────────────────────────────────────────
# Ma trận / pose
# ──────────────────────────────────────────────────────────────────────

def matrix_to_rotation(matrix: Optional[Sequence[float]]) -> Optional[np.ndarray]:
    """Chuyển ma trận 4x4 (column-major, MediaPipe) sang ma trận quay 3x3."""
    if not matrix or len(matrix) < 16:
        return None
    m = np.asarray(matrix, dtype=np.float64).reshape(4, 4, order="F")
    r = m[:3, :3]
    # Trực giao hoá Gram-Schmidt để bù sai số số học.
    try:
        u, _, vt = np.linalg.svd(r)
        r = u @ vt
        if np.linalg.det(r) < 0:
            u[:, -1] *= -1
            r = u @ vt
    except np.linalg.LinAlgError:
        return None
    return r


def rotation_to_euler(r: np.ndarray) -> Tuple[float, float, float]:
    """Trả về (yaw, pitch, roll) theo độ từ ma trận quay head->camera."""
    sy = math.sqrt(r[0, 0] ** 2 + r[1, 0] ** 2)
    if sy > 1e-6:
        rx = math.atan2(r[2, 1], r[2, 2])
        ry = math.atan2(-r[2, 0], sy)
        rz = math.atan2(r[1, 0], r[0, 0])
    else:
        rx = math.atan2(-r[1, 2], r[1, 1])
        ry = math.atan2(-r[2, 0], sy)
        rz = 0.0
    return math.degrees(ry), math.degrees(rx), math.degrees(rz)


# ──────────────────────────────────────────────────────────────────────
# Topology: từ danh sách cạnh tam giác của MediaPipe -> bộ mặt tam giác
# ──────────────────────────────────────────────────────────────────────

def triangles_from_edges(edges: Iterable[Sequence[int]], vertex_count: int) -> np.ndarray:
    """
    MediaPipe chỉ cung cấp danh sách CẠNH của lưới tesselation. Ta khôi phục các
    mặt tam giác bằng cách tìm 3-chu trình (3-cycle) trong đồ thị cạnh.
    """
    adj: Dict[int, set] = {i: set() for i in range(vertex_count)}
    for e in edges:
        if len(e) != 2:
            continue
        a, b = int(e[0]), int(e[1])
        if a == b or not (0 <= a < vertex_count) or not (0 <= b < vertex_count):
            continue
        adj[a].add(b)
        adj[b].add(a)

    faces = set()
    for a in range(vertex_count):
        na = adj[a]
        if len(na) < 2:
            continue
        for b in na:
            if b <= a:
                continue
            for c in adj[b]:
                if c <= b:
                    continue
                if c in na:
                    faces.add((a, b, c))
    if not faces:
        return np.empty((0, 3), dtype=np.int32)
    return np.asarray(sorted(faces), dtype=np.int32)


def _vertex_normals(vertices: np.ndarray, faces: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(vertices, dtype=np.float64)
    if len(faces) == 0:
        return normals
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    for k in range(3):
        np.add.at(normals, faces[:, k], fn)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    lengths[lengths < 1e-12] = 1.0
    return normals / lengths


# ──────────────────────────────────────────────────────────────────────
# Hợp nhất đa góc
# ──────────────────────────────────────────────────────────────────────

def _backproject(landmarks: np.ndarray) -> np.ndarray:
    """
    Back-project landmark chuẩn hoá (x, y, z) về không gian camera.

    MediaPipe trả x, y theo biên ảnh [0, 1] và z là độ sâu tương đối (âm = gần camera),
    cùng thang đo với x. Ta dùng z để tạo biên dạng theo góc nhìn; đây là ước lượng,
    không phải depth thật.
    """
    x = landmarks[:, 0] - 0.5
    y = landmarks[:, 1] - 0.5
    z = landmarks[:, 2]
    focal_n = 0.5 / math.tan(math.radians(ASSUMED_HFOV_DEG) / 2.0)
    depth = ASSUMED_FACE_DISTANCE - z
    depth = np.clip(depth, ASSUMED_FACE_DISTANCE * 0.4, ASSUMED_FACE_DISTANCE * 2.5)
    px = x * depth / focal_n
    py = y * depth / focal_n
    return np.stack([px, py, depth], axis=1)


def fuse_views(views: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Hợp nhất nhiều góc quét thành một lưới ước lượng duy nhất.

    Args:
        views: mỗi phần tử gồm
            - landmarks: (N, 3) float, toạ độ chuẩn hoá
            - transform: 16 float (column-major) hoặc None
            - pose: FRONT/LEFT/RIGHT/FINAL
            - quality: float 0..1

    Returns:
        dict: vertices (N,3), faces (F,3), normals (N,3), stats
    """
    usable = []
    for v in views:
        lm = v.get("landmarks")
        if not lm:
            continue
        arr = np.asarray(lm, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] < 3 or arr.shape[0] < 100:
            continue
        rot = matrix_to_rotation(v.get("transform"))
        if rot is None:
            # Không có ma trận pose -> không thể đưa về head space một cách nhất quán.
            logger.debug("[MeshBuilder] Bỏ qua view %s vì thiếu ma trận biến đổi.", v.get("pose"))
            continue
        usable.append(
            {
                "pose": str(v.get("pose") or "UNKNOWN").upper(),
                "landmarks": arr[:, :3],
                "rotation": rot,
                "quality": float(v.get("quality") or 0.5),
                "yaw": float(v.get("yaw") or 0.0),
            }
        )

    if not usable:
        raise MeshBuildError(
            "Không có góc quét nào kèm ma trận biến đổi đầu hợp lệ để dựng lưới 3D."
        )

    n_vertices = min(int(u["landmarks"].shape[0]) for u in usable)
    reference_index = 0
    for idx, u in enumerate(usable):
        if u["pose"] == "FRONT":
            reference_index = idx
            break

    # 1) Chuyển từng view về head space của view tham chiếu (chỉ dùng phép quay +
    #    căn tâm, không dùng translation thô vì đơn vị khác nhau).
    ref_rot = usable[reference_index]["rotation"]
    clouds = []
    for u in usable:
        cam = _backproject(u["landmarks"][:n_vertices])
        cam_centered = cam - cam.mean(axis=0)
        # p_head_view = R_v^T * p_cam   (dạng hàng: p @ R_v)
        head = cam_centered @ u["rotation"]
        # p_head_ref = R_ref^T * R_v * p_head_view
        #            (dạng hàng: p @ R_v^T @ R_ref)
        head = head @ u["rotation"].T @ ref_rot
        clouds.append(head)

    stack = np.stack(clouds, axis=0)  # (V, N, 3)

    # 2) Trọng số theo hướng nhìn: view nào "nhìn thấy" đỉnh thì đóng góp nhiều hơn.
    weights = np.zeros(len(usable), dtype=np.float64)
    for i, u in enumerate(usable):
        yaw = u["yaw"]
        # View càng lệch thì càng ít tin cậy ở vùng biên; vẫn giữ tối thiểu 0.2.
        weights[i] = max(0.2, math.cos(math.radians(min(abs(yaw), 75.0)))) * (0.5 + 0.5 * u["quality"])
    weights = weights / weights.sum()

    fused = np.tensordot(weights, stack, axes=(0, 0))

    # 3) Chuẩn hoá tỉ lệ để dễ hiển thị (chiều cao lớn nhất = 1.0).
    extent = fused.max(axis=0) - fused.min(axis=0)
    scale = float(np.max(extent)) if np.max(extent) > 1e-9 else 1.0
    fused = fused / scale
    fused = fused - fused.mean(axis=0)

    yaw_values = [u["yaw"] for u in usable]
    return {
        "vertices": fused.astype(np.float64),
        "views_used": [u["pose"] for u in usable],
        "yaw_span": float(max(yaw_values) - min(yaw_values)) if yaw_values else 0.0,
        "view_weights": {u["pose"]: float(w) for u, w in zip(usable, weights)},
        "scale_factor": scale,
    }


def build_face_mesh(
    views: Sequence[Dict[str, Any]],
    edges: Optional[Sequence[Sequence[int]]] = None,
) -> Dict[str, Any]:
    """Dựng lưới hoàn chỉnh (đỉnh + mặt + pháp tuyến + thống kê) từ các góc quét."""
    fused = fuse_views(views)
    vertices = fused["vertices"]
    n = vertices.shape[0]

    faces = triangles_from_edges(edges or [], n)
    if len(faces) == 0:
        # Fallback: lưới Delaunay 2.5D trên mặt phẳng trước (x, y).
        faces = delaunay_2d(vertices)
        topology_source = "delaunay_2d_fallback"
    else:
        topology_source = "mediapipe_tesselation"

    if len(faces):
        # Loại mặt suy biến và mặt có cạnh quá dài (rách lưới ở vùng thiếu dữ liệu).
        v0, v1, v2 = vertices[faces[:, 0]], vertices[faces[:, 1]], vertices[faces[:, 2]]
        edge_len = np.max(
            [
                np.linalg.norm(v1 - v0, axis=1),
                np.linalg.norm(v2 - v1, axis=1),
                np.linalg.norm(v0 - v2, axis=1),
            ],
            axis=0,
        )
        area = 0.5 * np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)
        keep = (edge_len < 0.35) & (area > 1e-9)
        faces = faces[keep]

    normals = _vertex_normals(vertices, faces)

    return {
        "vertices": vertices,
        "faces": faces,
        "normals": normals,
        "vertex_count": int(vertices.shape[0]),
        "triangle_count": int(faces.shape[0]),
        "topology_source": topology_source,
        "views_used": fused["views_used"],
        "yaw_span": fused["yaw_span"],
        "view_weights": fused["view_weights"],
        "scale_factor": fused["scale_factor"],
        "mesh_type": "RGB_ESTIMATED_MESH",
    }


def delaunay_2d(vertices: np.ndarray) -> np.ndarray:
    """Bowyer–Watson Delaunay trên hình chiếu trước (x, y). Fallback khi thiếu topology."""
    pts = vertices[:, :2]
    n = len(pts)
    if n < 3:
        return np.empty((0, 3), dtype=np.int32)

    min_x, min_y = pts.min(axis=0)
    max_x, max_y = pts.max(axis=0)
    dx, dy = max(max_x - min_x, 1e-6), max(max_y - min_y, 1e-6)
    dmax = max(dx, dy) * 20.0
    mid_x, mid_y = (min_x + max_x) / 2.0, (min_y + max_y) / 2.0

    all_pts = np.vstack(
        [pts, [[mid_x - dmax, mid_y - dmax], [mid_x, mid_y + dmax], [mid_x + dmax, mid_y - dmax]]]
    )
    triangles = [(n, n + 1, n + 2)]

    def circumcircle(t: Tuple[int, int, int]):
        ax, ay = all_pts[t[0]]
        bx, by = all_pts[t[1]]
        cx, cy = all_pts[t[2]]
        d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if abs(d) < 1e-12:
            return 0.0, 0.0, float("inf")
        ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
        uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
        r2 = (ax - ux) ** 2 + (ay - uy) ** 2
        return ux, uy, r2

    circles = {t: circumcircle(t) for t in triangles}
    for i in range(n):
        px, py = all_pts[i]
        bad = []
        for t in triangles:
            ux, uy, r2 = circles[t]
            if (px - ux) ** 2 + (py - uy) ** 2 < r2 - 1e-12:
                bad.append(t)
        if not bad:
            continue
        edge_count: Dict[Tuple[int, int], int] = {}
        for t in bad:
            for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                key = (a, b) if a < b else (b, a)
                edge_count[key] = edge_count.get(key, 0) + 1
        for t in bad:
            triangles.remove(t)
            circles.pop(t, None)
        for (a, b), cnt in edge_count.items():
            if cnt == 1:
                nt = (a, b, i)
                triangles.append(nt)
                circles[nt] = circumcircle(nt)

    out = [t for t in triangles if max(t) < n]
    if not out:
        return np.empty((0, 3), dtype=np.int32)
    return np.asarray(sorted(out), dtype=np.int32)


# ──────────────────────────────────────────────────────────────────────
# Exporters
# ──────────────────────────────────────────────────────────────────────

def export_obj(vertices: np.ndarray, faces: np.ndarray, normals: Optional[np.ndarray] = None) -> bytes:
    lines: List[str] = ["# Safe Worker - estimated 3D face mesh (RGB webcam, not metric depth)"]
    lines.append(f"# vertices: {len(vertices)}  faces: {len(faces)}")
    for v in vertices:
        lines.append(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
    if normals is not None and len(normals) == len(vertices):
        for nrm in normals:
            lines.append(f"vn {nrm[0]:.6f} {nrm[1]:.6f} {nrm[2]:.6f}")
        for f in faces:
            a, b, c = int(f[0]) + 1, int(f[1]) + 1, int(f[2]) + 1
            lines.append(f"f {a}//{a} {b}//{b} {c}//{c}")
    else:
        for f in faces:
            lines.append(f"f {int(f[0]) + 1} {int(f[1]) + 1} {int(f[2]) + 1}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def export_ply(vertices: np.ndarray, faces: Optional[np.ndarray] = None) -> bytes:
    has_faces = faces is not None and len(faces) > 0
    header = [
        "ply",
        "format ascii 1.0",
        "comment Safe Worker estimated face mesh (RGB webcam, not metric depth)",
        f"element vertex {len(vertices)}",
        "property float x",
        "property float y",
        "property float z",
    ]
    if has_faces:
        header += [f"element face {len(faces)}", "property list uchar int vertex_indices"]
    header.append("end_header")
    lines = list(header)
    for v in vertices:
        lines.append(f"{v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
    if has_faces:
        for f in faces:
            lines.append(f"3 {int(f[0])} {int(f[1])} {int(f[2])}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def export_glb(
    vertices: np.ndarray,
    faces: np.ndarray,
    normals: Optional[np.ndarray] = None,
    name: str = "face_mesh",
) -> bytes:
    """
    Xuất GLB (glTF 2.0 binary) tối giản: 1 mesh, POSITION + NORMAL + indices.
    Không phụ thuộc thư viện ngoài.
    """
    verts = np.asarray(vertices, dtype=np.float32)
    if normals is None or len(normals) != len(verts):
        normals = _vertex_normals(np.asarray(vertices, dtype=np.float64), faces).astype(np.float32)
    else:
        normals = np.asarray(normals, dtype=np.float32)
    idx = np.asarray(faces, dtype=np.uint32).reshape(-1)

    pos_bytes = verts.tobytes(order="C")
    nrm_bytes = normals.tobytes(order="C")
    idx_bytes = idx.tobytes(order="C")

    def _pad4(b: bytes) -> bytes:
        return b + b"\x00" * ((4 - len(b) % 4) % 4)

    pos_bytes_p = _pad4(pos_bytes)
    nrm_bytes_p = _pad4(nrm_bytes)
    idx_bytes_p = _pad4(idx_bytes)

    buffer = pos_bytes_p + nrm_bytes_p + idx_bytes_p
    if len(buffer) % 4:
        buffer += b"\x00" * ((4 - len(buffer) % 4) % 4)

    min_v = verts.min(axis=0).tolist()
    max_v = verts.max(axis=0).tolist()

    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "Safe Worker 3D Face Scan (estimated mesh)",
        },
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [
            {
                "name": name,
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1},
                        "indices": 2,
                        "mode": 4,
                    }
                ],
            }
        ],
        "buffers": [{"byteLength": len(buffer)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {
                "buffer": 0,
                "byteOffset": len(pos_bytes_p),
                "byteLength": len(nrm_bytes),
                "target": 34962,
            },
            {
                "buffer": 0,
                "byteOffset": len(pos_bytes_p) + len(nrm_bytes_p),
                "byteLength": len(idx_bytes),
                "target": 34963,
            },
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": int(len(verts)),
                "type": "VEC3",
                "min": [float(x) for x in min_v],
                "max": [float(x) for x in max_v],
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": int(len(normals)),
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5125,
                "count": int(len(idx)),
                "type": "SCALAR",
            },
        ],
    }

    import json

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)

    # Tổng độ dài = header (12) + chunk JSON (8 + data) + chunk BIN (8 + data)
    total_len = 12 + 8 + len(json_bytes) + 8 + len(buffer)

    out = bytearray()
    out += struct.pack("<4sII", b"glTF", 2, total_len)
    out += struct.pack("<I4s", len(json_bytes), b"JSON")
    out += json_bytes
    out += struct.pack("<I4s", len(buffer), b"BIN\x00")
    out += buffer
    return bytes(out)
