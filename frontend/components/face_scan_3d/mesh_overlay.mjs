/**
 * Renderer giao diện Face ID (lấy cảm hứng Apple Face ID) cho quét khuôn mặt.
 *
 * Nguyên tắc:
 *  - CHỈ dùng landmark thật từ MediaPipe (478 điểm). Không sinh điểm giả.
 *  - Không vẽ lưới tam giác dày đặc: chỉ các điểm sáng nhỏ bám theo đường nét
 *    khuôn mặt + nét mắt/mũi/môi/viền mặt + dải sáng quét dọc.
 *  - Toạ độ luôn tính theo kích thước canvas thực tế (CSS px) nên không lệch tỷ lệ
 *    khi resize. Video hiển thị đã lật ngang nên trục x được đảo: x' = (1 - x) * W.
 */

import { FaceLandmarker } from "./vendor/vision_bundle.mjs";

export const KP = {
  eyeR: 33, eyeRi: 133, eyeL: 362, eyeLi: 263,
  nose: 1, mouthL: 61, mouthR: 291, chin: 152,
};

export const CONN = {
  tesselation: FaceLandmarker.FACE_LANDMARKS_TESSELATION || [],
  oval: FaceLandmarker.FACE_LANDMARKS_FACE_OVAL || [],
  lips: FaceLandmarker.FACE_LANDMARKS_LIPS || [],
  leftEye: FaceLandmarker.FACE_LANDMARKS_LEFT_EYE || [],
  rightEye: FaceLandmarker.FACE_LANDMARKS_RIGHT_EYE || [],
  leftBrow: FaceLandmarker.FACE_LANDMARKS_LEFT_EYEBROW || [],
  rightBrow: FaceLandmarker.FACE_LANDMARKS_RIGHT_EYEBROW || [],
  leftIris: FaceLandmarker.FACE_LANDMARKS_LEFT_IRIS || [],
  rightIris: FaceLandmarker.FACE_LANDMARKS_RIGHT_IRIS || [],
};

/** 5 điểm cho ArcFace: mắt trái, mắt phải, mũi, khoé miệng trái, khoé miệng phải. */
export function keypoints5(lm, W, H) {
  const c = (a, b) => [((a.x + b.x) / 2) * W, ((a.y + b.y) / 2) * H];
  return [
    c(lm[KP.eyeR], lm[KP.eyeRi]),
    c(lm[KP.eyeL], lm[KP.eyeLi]),
    [lm[KP.nose].x * W, lm[KP.nose].y * H],
    [lm[KP.mouthL].x * W, lm[KP.mouthL].y * H],
    [lm[KP.mouthR].x * W, lm[KP.mouthR].y * H],
  ];
}

/** Yaw hình học: dấu dương = mũi lệch sang phải ảnh = công nhân quay sang TRÁI của họ. */
export function geomYaw(lm) {
  const ex = (lm[KP.eyeR].x + lm[KP.eyeL].x) / 2;
  const eyeDist =
    Math.hypot(lm[KP.eyeL].x - lm[KP.eyeR].x, lm[KP.eyeL].y - lm[KP.eyeR].y) || 1e-6;
  return (Math.atan2(lm[KP.nose].x - ex, Math.max(eyeDist * 0.62, 1e-6)) * 180) / Math.PI;
}

/** Euler (yaw, pitch, roll) từ ma trận 4x4 column-major của MediaPipe. */
export function eulerFromMatrix(m16) {
  if (!m16 || m16.length < 16) return [0, 0, 0];
  const r = (row, col) => m16[col * 4 + row];
  const sy = Math.hypot(r(0, 0), r(1, 0));
  return [
    (Math.atan2(-r(2, 0), sy) * 180) / Math.PI,
    (Math.atan2(r(2, 1), r(2, 2)) * 180) / Math.PI,
    (Math.atan2(r(1, 0), r(0, 0)) * 180) / Math.PI,
  ];
}

/* ── Tập điểm sáng: điểm giải phẫu + mẫu thưa trên má/trán (không thành lưới) ── */
function buildDotIndices() {
  const set = new Set();
  const addFrom = (conns) => conns.forEach((c) => { set.add(c.start); set.add(c.end); });
  addFrom(CONN.oval);
  addFrom(CONN.leftEye); addFrom(CONN.rightEye);
  addFrom(CONN.leftBrow); addFrom(CONN.rightBrow);
  addFrom(CONN.lips); addFrom(CONN.leftIris); addFrom(CONN.rightIris);

  const all = new Set();
  CONN.tesselation.forEach((c) => { all.add(c.start); all.add(c.end); });
  const sparse = Array.from(all).sort((a, b) => a - b);
  for (let i = 0; i < sparse.length; i += 5) set.add(sparse[i]);

  [6, 8, 9, 10, 151, 168, 1, 2, 152, 175, 199, 234, 454, 127, 356].forEach((i) => set.add(i));
  return Array.from(set).sort((a, b) => a - b);
}

const DOT_IDX = buildDotIndices();

function ovalPath(ctx, lm, px, py) {
  const pts = CONN.oval.map((c) => lm[c.start]).filter(Boolean);
  if (pts.length < 8) return null;
  const path = new Path2D();
  path.moveTo(px(pts[0]), py(pts[0]));
  for (let i = 1; i < pts.length; i++) path.lineTo(px(pts[i]), py(pts[i]));
  path.closePath();
  return path;
}

function strokeConn(ctx, conns, lm, px, py, color, width, blur) {
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.shadowColor = color;
  ctx.shadowBlur = blur || 0;
  ctx.beginPath();
  for (const c of conns) {
    const a = lm[c.start], b = lm[c.end];
    if (!a || !b) continue;
    ctx.moveTo(px(a), py(a));
    ctx.lineTo(px(b), py(b));
  }
  ctx.stroke();
  ctx.restore();
}

/**
 * Vẽ overlay Face ID.
 * @param {CanvasRenderingContext2D} ctx
 * @param {Array} lm 478 landmark (null để xoá)
 * @param {number} W,H kích thước CSS của canvas
 * @param {number} time ms (animation dải quét + nhịp sáng)
 * @param {number} yawDeg
 * @param {{active?:boolean, tone?:'cyan'|'ok'|'warn'}} opts
 */
export function drawFaceId(ctx, lm, W, H, time, yawDeg, opts = {}) {
  ctx.clearRect(0, 0, W, H);
  if (!lm) return;

  const tone = opts.tone || "cyan";
  const palette = {
    cyan: { main: "34,211,238", soft: "165,243,252" },
    ok: { main: "52,211,153", soft: "167,243,208" },
    warn: { main: "251,191,36", soft: "253,230,138" },
  }[tone] || { main: "34,211,238", soft: "165,243,252" };

  // Thị sai nhẹ theo hướng quay đầu để các điểm "nổi" khỏi mặt phẳng ảnh.
  const par = Math.sin((yawDeg * Math.PI) / 180) * W * 0.05;
  const px = (p) => (1 - p.x) * W + (p.z || 0) * par;
  const py = (p) => p.y * H;

  const path = ovalPath(ctx, lm, px, py);

  // ── 1. Vùng mặt tối nhẹ để nổi bật đường nét ──
  if (path) {
    ctx.save();
    ctx.fillStyle = "rgba(6,14,24,0.18)";
    ctx.fill(path);
    ctx.restore();
  }

  // ── 2. Các điểm sáng nhỏ bám landmark ──
  const pulse = 0.72 + 0.28 * Math.sin(time / 620);
  for (const i of DOT_IDX) {
    const p = lm[i];
    if (!p) continue;
    const z = Math.max(0, Math.min(1, ((p.z || 0) + 0.12) / 0.24));
    const r = 1.05 + 0.75 * (1 - z);
    const a = (0.32 + 0.45 * (1 - z)) * pulse;
    ctx.beginPath();
    ctx.fillStyle = `rgba(${palette.soft},${a.toFixed(3)})`;
    ctx.arc(px(p), py(p), r, 0, Math.PI * 2);
    ctx.fill();
  }

  // ── 3. Nét đặc trưng (mắt, mày, môi, sống mũi) ──
  strokeConn(ctx, CONN.leftEye, lm, px, py, "rgba(235,253,255,0.95)", 1.5, 8);
  strokeConn(ctx, CONN.rightEye, lm, px, py, "rgba(235,253,255,0.95)", 1.5, 8);
  strokeConn(ctx, CONN.leftBrow, lm, px, py, `rgba(${palette.main},0.55)`, 1.1, 6);
  strokeConn(ctx, CONN.rightBrow, lm, px, py, `rgba(${palette.main},0.55)`, 1.1, 6);
  strokeConn(ctx, CONN.lips, lm, px, py, "rgba(244,182,205,0.85)", 1.3, 7);
  strokeConn(ctx, CONN.leftIris, lm, px, py, "rgba(255,255,255,0.55)", 1.0, 4);
  strokeConn(ctx, CONN.rightIris, lm, px, py, "rgba(255,255,255,0.55)", 1.0, 4);

  // Sống mũi mảnh
  if (lm[168] && lm[6] && lm[1]) {
    ctx.save();
    ctx.strokeStyle = `rgba(${palette.main},0.42)`;
    ctx.lineWidth = 1.1;
    ctx.beginPath();
    ctx.moveTo(px(lm[168]), py(lm[168]));
    ctx.lineTo(px(lm[6]), py(lm[6]));
    ctx.lineTo(px(lm[1]), py(lm[1]));
    ctx.stroke();
    ctx.restore();
  }

  // ── 4. Viền khuôn mặt mềm + quầng sáng ──
  if (path) {
    ctx.save();
    ctx.strokeStyle = `rgba(${palette.main},0.9)`;
    ctx.lineWidth = 2;
    ctx.shadowColor = `rgba(${palette.main},0.9)`;
    ctx.shadowBlur = 16;
    ctx.stroke(path);
    ctx.restore();

    ctx.save();
    ctx.strokeStyle = `rgba(${palette.main},0.16)`;
    ctx.lineWidth = 7;
    ctx.stroke(path);
    ctx.restore();
  }

  // ── 5. Dải sáng quét dọc (chỉ trong vùng mặt) ──
  if (path && opts.active) {
    const ys = [];
    for (const c of CONN.oval) {
      const p = lm[c.start];
      if (p) ys.push(p.y * H);
    }
    const top = Math.min(...ys) - 14;
    const bottom = Math.max(...ys) + 14;
    const span = Math.max(1, bottom - top);
    const y = top + span * ((time % 2600) / 2600);

    ctx.save();
    ctx.clip(path);
    const grad = ctx.createLinearGradient(0, y - 46, 0, y + 12);
    grad.addColorStop(0, `rgba(${palette.main},0)`);
    grad.addColorStop(0.72, `rgba(${palette.main},0.16)`);
    grad.addColorStop(1, `rgba(${palette.soft},0.34)`);
    ctx.fillStyle = grad;
    ctx.fillRect(0, y - 46, W, 58);
    ctx.fillStyle = `rgba(${palette.soft},0.9)`;
    ctx.shadowColor = `rgba(${palette.main},1)`;
    ctx.shadowBlur = 12;
    ctx.fillRect(0, y, W, 1.6);
    ctx.restore();
  }

  // ── 6. Bốn góc khung (phong cách Face ID) ──
  if (path) {
    let minX = W, maxX = 0, minY = H, maxY = 0;
    for (const c of CONN.oval) {
      const p = lm[c.start];
      if (!p) continue;
      minX = Math.min(minX, px(p)); maxX = Math.max(maxX, px(p));
      minY = Math.min(minY, py(p)); maxY = Math.max(maxY, py(p));
    }
    const pad = Math.max(16, (maxX - minX) * 0.12);
    const x0 = Math.max(6, minX - pad), x1 = Math.min(W - 6, maxX + pad);
    const y0 = Math.max(6, minY - pad * 0.9), y1 = Math.min(H - 6, maxY + pad * 1.1);
    const arm = Math.min(x1 - x0, y1 - y0) * 0.16;
    ctx.save();
    ctx.strokeStyle = `rgba(${palette.soft},0.55)`;
    ctx.lineWidth = 2;
    ctx.lineCap = "round";
    const corner = (cx, cy, dx, dy) => {
      ctx.beginPath();
      ctx.moveTo(cx, cy + dy * arm);
      ctx.quadraticCurveTo(cx, cy, cx + dx * arm, cy);
      ctx.stroke();
    };
    corner(x0, y0, 1, 1);
    corner(x1, y0, -1, 1);
    corner(x0, y1, 1, -1);
    corner(x1, y1, -1, -1);
    ctx.restore();
  }
}
