"""Render the "knowledge constellation" bitmaps used by the UI (see docs/DESIGN.md, media strategy).

    pip install cairocffi numpy pillow scipy
    python scripts/render_media.py            # writes frontend/public/img/*.png|webp

hero-constellation (2400x800): a 3D-projected point cloud of SOP knowledge
(mint / cool-white nodes, hairline edges) with dark VOIDS ringed by amber
dashed circles - the knowledge gaps. copilot-orb (1200x1200): a spherical
constellation with one highlighted void. Deterministic (fixed seeds).
"""
from __future__ import annotations

import math
from pathlib import Path

import cairocffi as cairo
import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "img"
BG = (7 / 255, 9 / 255, 12 / 255)
MINT = (0x38 / 255, 0xF5 / 255, 0xC8 / 255)
WHITE = (0.86, 0.91, 0.96)
AMBER = (0xF5 / 255, 0xB8 / 255, 0x3D / 255)


def rot(yaw: float, pitch: float) -> np.ndarray:
    cy, sy, cp, sp = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return rx @ ry


def project(p3: np.ndarray, w: int, h: int, scale: float, cx: float, cy: float, cam: float = 4.2):
    z = p3[:, 2] + cam
    f = cam / z
    x = cx + p3[:, 0] * f * scale
    y = cy + p3[:, 1] * f * scale
    return np.stack([x, y], 1), f, p3[:, 2]


def background(ctx, w, h, grid=48, grid_alpha=0.035):
    ctx.set_source_rgb(*BG)
    ctx.paint()
    ctx.set_line_width(1)
    ctx.set_source_rgba(1, 1, 1, grid_alpha)
    for x in range(0, w + 1, grid):
        ctx.move_to(x + 0.5, 0); ctx.line_to(x + 0.5, h)
    for y in range(0, h + 1, grid):
        ctx.move_to(0, y + 0.5); ctx.line_to(w, y + 0.5)
    ctx.stroke()


def draw_edges(ctx, xy, depth_alpha, max_d, k=3, alpha=0.10, width=0.6):
    tree = cKDTree(xy)
    d, idx = tree.query(xy, k=k + 1)
    ctx.set_line_width(width)
    seen = set()
    for i in range(len(xy)):
        for j in range(1, k + 1):
            n = idx[i, j]
            if d[i, j] > max_d or (n, i) in seen:
                continue
            seen.add((i, n))
            a = alpha * min(depth_alpha[i], depth_alpha[n]) * (1 - d[i, j] / max_d)
            if a < 0.008:
                continue
            ctx.set_source_rgba(*WHITE, a)
            ctx.move_to(*xy[i]); ctx.line_to(*xy[n])
            ctx.stroke()


def draw_nodes(ctx, glow_ctx, gscale, xy, sizes, alphas, colors):
    order = np.argsort(sizes)
    for i in order:
        x, y = xy[i]
        r, a, c = sizes[i], alphas[i], colors[i]
        # glow on the quarter-size layer (upscaled later)
        gx, gy, gr = x * gscale, y * gscale, max(1.2, r * 4.2 * gscale)
        g = cairo.RadialGradient(gx, gy, 0, gx, gy, gr)
        g.add_color_stop_rgba(0, *c, a * 0.55)
        g.add_color_stop_rgba(1, *c, 0)
        glow_ctx.set_source(g)
        glow_ctx.arc(gx, gy, gr, 0, 2 * math.pi)
        glow_ctx.fill()
        ctx.set_source_rgba(*c, a)
        ctx.arc(x, y, r, 0, 2 * math.pi)
        ctx.fill()


def composite_glow(ctx, glow_surf, gscale):
    ctx.save()
    ctx.scale(1 / gscale, 1 / gscale)
    pat = cairo.SurfacePattern(glow_surf)
    pat.set_filter(cairo.FILTER_GOOD)
    ctx.set_source(pat)
    ctx.set_operator(cairo.OPERATOR_ADD)
    ctx.paint()
    ctx.restore()


def void_ring(ctx, x, y, r, label, label_alpha=0.55):
    # darken the void interior a touch more
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, *BG, 0.85)
    g.add_color_stop_rgba(0.85, *BG, 0.55)
    g.add_color_stop_rgba(1, *BG, 0)
    ctx.set_source(g)
    ctx.arc(x, y, r, 0, 2 * math.pi)
    ctx.fill()
    ctx.set_line_width(1.25)
    ctx.set_dash([5, 6])
    ctx.set_source_rgba(*AMBER, 0.75)
    ctx.arc(x, y, r, 0, 2 * math.pi)
    ctx.stroke()
    ctx.set_dash([])
    ctx.set_source_rgba(*AMBER, 0.18)
    ctx.set_line_width(6)
    ctx.arc(x, y, r, 0, 2 * math.pi)
    ctx.stroke()
    # tick + label
    ang = -math.pi / 4
    tx, ty = x + r * math.cos(ang), y + r * math.sin(ang)
    ctx.set_line_width(1)
    ctx.set_source_rgba(*AMBER, 0.6)
    ctx.move_to(tx, ty); ctx.line_to(tx + 18, ty - 18); ctx.line_to(tx + 70, ty - 18)
    ctx.stroke()
    ctx.select_font_face("DejaVu Sans Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(12)
    ctx.set_source_rgba(*AMBER, label_alpha)
    ctx.move_to(tx + 22, ty - 24)
    ctx.show_text(label)


def finish(surf, w, h, name, grain=4.0, vignette_left=False, radial_vignette=False):
    buf = np.frombuffer(surf.get_data(), np.uint8).reshape(h, surf.get_stride() // 4, 4)[:, :w, :]
    rgb = buf[:, :, [2, 1, 0]].astype(np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    if vignette_left:
        t = np.clip((xx - w * 0.05) / (w * 0.42), 0, 1)
        shade = 0.10 + 0.90 * (t ** 1.8)
        rgb = rgb * shade[..., None] + np.array([7, 9, 12]) * (1 - shade[..., None])
        tb = 1 - 0.35 * (np.abs(yy - h / 2) / (h / 2)) ** 3
        rgb *= tb[..., None]
    if radial_vignette:
        d = np.sqrt((xx - w / 2) ** 2 + (yy - h / 2) ** 2) / (w / 2)
        shade = np.clip(1.15 - 0.6 * d ** 2, 0.25, 1)
        rgb = rgb * shade[..., None] + np.array([7, 9, 12]) * (1 - shade[..., None])
    rng = np.random.default_rng(7)
    rgb += rng.normal(0, grain, (h, w, 1))
    img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB")
    img.save(OUT / f"{name}.png")
    img.save(OUT / f"{name}.webp", quality=84, method=6)
    return img


def haze(ctx, x, y, r, color, a):
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, *color, a)
    g.add_color_stop_rgba(0.5, *color, a * 0.35)
    g.add_color_stop_rgba(1, *color, 0)
    ctx.set_source(g)
    ctx.arc(x, y, r, 0, 2 * math.pi)
    ctx.fill()


def hero(w=2400, h=800):
    rng = np.random.default_rng(11)
    # SOP "nebulae": (center xyz, count, spread xyz). Most mass sits right of the headline area.
    nebulae = [
        ([-0.35, 0.05, 0.1], 150, [0.22, 0.14, 0.2]),
        ([0.25, -0.12, -0.2], 330, [0.20, 0.16, 0.22]),   # void GAP-003 inside
        ([0.75, 0.18, 0.15], 420, [0.24, 0.17, 0.24]),    # void GAP-002 inside
        ([1.25, -0.2, -0.1], 380, [0.22, 0.15, 0.2]),     # void GAP-004 inside
        ([1.7, 0.12, 0.3], 330, [0.2, 0.16, 0.22]),       # void GAP-001 inside
        ([1.0, 0.52, 0.5], 170, [0.18, 0.1, 0.18]),
        ([0.5, -0.5, 0.4], 150, [0.2, 0.09, 0.18]),
        ([2.05, -0.38, -0.4], 160, [0.16, 0.12, 0.16]),
    ]
    pts, cidx = [], []
    for k, (c, n, sp) in enumerate(nebulae):
        n = int(n * 1.35)
        r = rng.normal(0, 1, (n, 3)) * np.array(sp) * 0.72
        # filamentary: stretch along a random direction for part of the points
        d = rng.normal(0, 1, 3); d /= np.linalg.norm(d)
        fil = rng.random(n) < 0.4
        r[fil] += np.outer(rng.normal(0, 0.28, fil.sum()), d)
        pts.append(np.array(c) + r); cidx += [k] * n
    nf = 260
    field = np.column_stack([rng.uniform(-1.2, 2.4, nf), rng.uniform(-0.8, 0.8, nf), rng.uniform(-1.2, 1.2, nf)])
    pts.append(field); cidx += [-1] * nf
    R = rot(0.28, 0.12)
    p3 = np.vstack(pts) @ R.T
    cidx = np.array(cidx)
    proj = lambda a: project(a, w, h, scale=720, cx=w * 0.40, cy=h * 0.5)
    xy, f, z = proj(p3)
    centers2d, _, _ = proj(np.array([c for c, _, _ in nebulae]) @ R.T)
    keep = (xy[:, 0] > -20) & (xy[:, 0] < w + 20) & (xy[:, 1] > -20) & (xy[:, 1] < h + 20)
    xy, f, z, cidx = xy[keep], f[keep], z[keep], cidx[keep]

    vdef = [(2, 26, -10, 84, "GAP-002"), (3, -12, 18, 64, "GAP-004"), (4, 14, -6, 56, "GAP-001"), (1, -6, 10, 46, "GAP-003")]
    voids = [(centers2d[k][0] + dx, centers2d[k][1] + dy, r, lab) for k, dx, dy, r, lab in vdef]
    mask = np.ones(len(xy), bool)
    for vx, vy, r, _ in voids:
        mask &= np.hypot(xy[:, 0] - vx, xy[:, 1] - vy) > r * 1.1
    xy, f, z, cidx = xy[mask], f[mask], z[mask], cidx[mask]
    depth = np.clip((f - f.min()) / (f.max() - f.min() + 1e-9), 0, 1)
    print("hero nodes:", len(xy))

    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h)
    ctx = cairo.Context(surf)
    background(ctx, w, h)
    for k, (cx, cy) in enumerate(centers2d):
        haze(ctx, cx, cy, 260, MINT if k % 3 else WHITE, 0.05)
    gscale = 0.25
    glow = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(w * gscale), int(h * gscale))
    gctx = cairo.Context(glow)
    draw_edges(ctx, xy, 0.35 + 0.65 * depth, max_d=30, k=3, alpha=0.26, width=0.55)
    sizes = (0.45 + 1.35 * depth ** 2.0) * rng.uniform(0.6, 1.2, len(xy))
    hubs = rng.random(len(xy)) < 0.025
    sizes[hubs] = sizes[hubs] * 1.6 + 1.2
    alphas = np.clip(0.34 + 0.6 * depth ** 1.3 * rng.uniform(0.6, 1.0, len(xy)), 0, 0.95)
    alphas[hubs] = 0.95
    alphas[cidx == -1] *= 0.55
    is_mint = rng.random(len(xy)) < 0.6
    colors = [MINT if m else WHITE for m in is_mint]
    draw_nodes(ctx, gctx, gscale, xy, sizes, alphas, colors)
    composite_glow(ctx, glow, gscale)
    for vx, vy, r, label in voids:
        void_ring(ctx, vx, vy, r, label)
    surf.flush()
    finish(surf, w, h, "hero-constellation", grain=3.0, vignette_left=True)


def orb(s=1200):
    rng = np.random.default_rng(5)
    n = 2100
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    shell = np.column_stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)])
    shell *= (1 + rng.normal(0, 0.035, (n, 1)))
    inner = rng.normal(0, 1, (520, 3))
    inner = inner / np.linalg.norm(inner, axis=1, keepdims=True) * rng.uniform(0.25, 0.92, (520, 1)) ** 0.6
    p3 = np.vstack([shell, inner]) @ rot(0.6, -0.35).T
    xy, f, z = project(p3, s, s, scale=400, cx=s / 2, cy=s / 2, cam=3.6)
    vx, vy, vr = s * 0.60, s * 0.40, 105
    mask = np.hypot(xy[:, 0] - vx, xy[:, 1] - vy) > vr * 1.15
    xy, f, z = xy[mask], f[mask], z[mask]
    depth = np.clip((f - f.min()) / (f.max() - f.min() + 1e-9), 0, 1)
    print("orb nodes:", len(xy))
    surf = cairo.ImageSurface(cairo.FORMAT_RGB24, s, s)
    ctx = cairo.Context(surf)
    background(ctx, s, s, grid=40, grid_alpha=0.03)
    gscale = 0.25
    glow = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(s * gscale), int(s * gscale))
    gctx = cairo.Context(glow)
    draw_edges(ctx, xy, 0.25 + 0.75 * depth, max_d=34, k=3, alpha=0.15, width=0.55)
    sizes = (0.45 + 1.5 * depth ** 2.0) * rng.uniform(0.6, 1.2, len(xy))
    hubs = rng.random(len(xy)) < 0.02
    sizes[hubs] = sizes[hubs] * 1.5 + 1.2
    alphas = np.clip(0.12 + 0.8 * depth ** 1.4 * rng.uniform(0.6, 1.0, len(xy)), 0, 0.95)
    colors = [MINT if m else WHITE for m in rng.random(len(xy)) < 0.6]
    draw_nodes(ctx, gctx, gscale, xy, sizes, alphas, colors)
    composite_glow(ctx, glow, gscale)
    void_ring(ctx, vx, vy, vr, "GAP-002 · ROUTED")
    surf.flush()
    finish(surf, s, s, "copilot-orb", grain=3.0, radial_vignette=True)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    hero()
    orb()
    for p in sorted(OUT.iterdir()):
        print(p.name, p.stat().st_size // 1024, "KB")
