#!/usr/bin/env python3
"""Draws assets/hero.svg: a slowly turning wireframe, no scripts, just SMIL.

Run it again after changing colours or speed:  python scripts/hero.py
Pass a frame number to dump a single still:    python scripts/hero.py --still 12 out.svg
"""
import math
import pathlib
import sys

W, H = 960, 356
CX, CY = 480, 148
FRAMES = 60
LOOP_SECONDS = 40
PHI = (1 + 5 ** 0.5) / 2
CAMERA = 5.5

OUT = pathlib.Path(__file__).resolve().parent.parent / "assets" / "hero.svg"


def normalise(points):
    r = max(math.dist((0, 0, 0), p) for p in points)
    return [(x / r, y / r, z / r) for x, y, z in points]


def icosahedron():
    pts = []
    for a in (-1, 1):
        for b in (-PHI, PHI):
            pts += [(0, a, b), (a, b, 0), (b, 0, a)]
    return normalise(pts)


def octahedron():
    return normalise([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)])


def edges_of(points):
    shortest = min(
        math.dist(points[i], points[j])
        for i in range(len(points))
        for j in range(i + 1, len(points))
    )
    return [
        (i, j)
        for i in range(len(points))
        for j in range(i + 1, len(points))
        if abs(math.dist(points[i], points[j]) - shortest) < 1e-6
    ]


def rotate(p, yaw, pitch, roll):
    x, y, z = p
    x, z = x * math.cos(yaw) + z * math.sin(yaw), -x * math.sin(yaw) + z * math.cos(yaw)
    y, z = y * math.cos(pitch) - z * math.sin(pitch), y * math.sin(pitch) + z * math.cos(pitch)
    x, y = x * math.cos(roll) - y * math.sin(roll), x * math.sin(roll) + y * math.cos(roll)
    return x, y, z


def project(p, scale):
    x, y, z = p
    f = CAMERA / (CAMERA - z)
    return CX + scale * x * f, CY - scale * y * f, z


def pose(points, frame, scale, direction, pitch, roll):
    yaw = direction * 2 * math.pi * frame / FRAMES
    return [project(rotate(p, yaw, pitch, roll), scale) for p in points]


def depth_opacity(z, low=0.16, high=0.95):
    return low + (high - low) * (z + 1) / 2


def fmt(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


def animate(attr, values):
    return (
        f'<animate attributeName="{attr}" dur="{LOOP_SECONDS}s" repeatCount="indefinite" '
        f'values="{";".join(values)}"/>'
    )


def build(still=None):
    ico, octa = icosahedron(), octahedron()
    ico_edges, octa_edges = edges_of(ico), edges_of(octa)
    shapes = [
        ("outer", ico, ico_edges, 122, 1, math.radians(24), math.radians(9)),
        ("inner", octa, octa_edges, 62, -1, math.radians(24), math.radians(33)),
    ]
    frames = [still] if still is not None else range(FRAMES + 1)

    body = []
    for cls, pts, edges, scale, direction, pitch, roll in shapes:
        poses = {f: pose(pts, f, scale, direction, pitch, roll) for f in frames}
        for i, j in edges:
            ds, ops = [], []
            for f in frames:
                a, b = poses[f][i], poses[f][j]
                ds.append(f"M{fmt(a[0])} {fmt(a[1])}L{fmt(b[0])} {fmt(b[1])}")
                ops.append(f"{depth_opacity((a[2] + b[2]) / 2):.2f}")
            anim = "" if still is not None else animate("d", ds) + animate("stroke-opacity", ops)
            body.append(
                f'<path class="{cls}" d="{ds[0]}" stroke-opacity="{ops[0]}">{anim}</path>'
            )
        if cls == "outer":
            for k in range(len(pts)):
                xs = [fmt(poses[f][k][0]) for f in frames]
                ys = [fmt(poses[f][k][1]) for f in frames]
                os_ = [f"{depth_opacity(poses[f][k][2], 0.25, 1):.2f}" for f in frames]
                anim = "" if still is not None else (
                    animate("cx", xs) + animate("cy", ys) + animate("opacity", os_)
                )
                body.append(f'<circle class="node" cx="{xs[0]}" cy="{ys[0]}" r="2.4" opacity="{os_[0]}">{anim}</circle>')

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Richo Alifian Nokie">
<style>
  .outer {{ fill: none; stroke: #5b7cfa; stroke-width: 1; stroke-linecap: round; }}
  .inner {{ fill: none; stroke: #8590a2; stroke-width: 1; stroke-linecap: round; }}
  .node {{ fill: #5b7cfa; }}
  .name {{ fill: #7d889b; font: 600 19px ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif; letter-spacing: 1.5px; }}
  .role {{ fill: #7d889b; font: 400 12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: 2.4px; }}
</style>
<defs>
  <radialGradient id="halo" cx="50%" cy="50%" r="50%">
    <stop offset="0" stop-color="#5b7cfa" stop-opacity="0.10"/>
    <stop offset="1" stop-color="#5b7cfa" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="rule" x1="0" x2="1">
    <stop offset="0" stop-color="#8b95a7" stop-opacity="0"/>
    <stop offset="0.5" stop-color="#8b95a7" stop-opacity="0.55"/>
    <stop offset="1" stop-color="#8b95a7" stop-opacity="0"/>
  </linearGradient>
</defs>
<circle cx="{CX}" cy="{CY}" r="170" fill="url(#halo)"/>
{chr(10).join(body)}
<rect x="230" y="291" width="500" height="1" fill="url(#rule)"/>
<text class="name" x="{CX}" y="318" text-anchor="middle">RICHO ALIFIAN NOKIE</text>
<text class="role" x="{CX}" y="340" text-anchor="middle">TELECOMMUNICATIONS  /  MACHINE LEARNING  /  EMBEDDED</text>
</svg>
"""


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--still":
        pathlib.Path(sys.argv[3]).write_text(build(int(sys.argv[2])))
    else:
        OUT.parent.mkdir(exist_ok=True)
        OUT.write_text(build())
        print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")
