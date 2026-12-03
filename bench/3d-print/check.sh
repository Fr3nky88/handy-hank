#!/usr/bin/env bash
# Checks for the 3d-print task, run in the work dir: box.stl, and the box.stl that make_box.py writes again with the
# standard library only (python3 -I -S, in a copy of the work dir). For each: the bounding box (0.1 mm), every edge
# in exactly two triangles with opposite directions (closed, consistently wound), a positive volume within 1% of the
# exact one, and rays along x, y and z that must cross the surface exactly at the walls, the floor, the lip and the
# ledge (so the wall thickness, the cavity and the lip are measured, and inner faces are found).
python3 - <<'PY'
import os
import shutil
import struct
import subprocess
import sys
import tempfile

VOLUME = 60 * 40 * 30 - 56 * 36 * 25 - 58 * 38 * 3  # 14988 mm3
RAYS = [  # (axis, the two other coordinates, the crossings expected along the axis)
    (0, (20.37, 15.13), [0, 2, 58, 60]), (0, (20.37, 28.61), [0, 1, 59, 60]), (0, (3.71, 28.61), [0, 1, 59, 60]),
    (1, (30.29, 15.13), [0, 2, 38, 40]), (1, (30.29, 28.61), [0, 1, 39, 40]), (1, (57.33, 1.27), [0, 40]),
    (2, (30.29, 20.37), [0, 2]), (2, (1.53, 20.37), [0, 27]), (2, (0.47, 20.37), [0, 30]),
    (2, (30.29, 1.41), [0, 27]), (2, (30.29, 39.37), [0, 30]), (2, (1.53, 1.41), [0, 27]), (2, (58.61, 38.53), [0, 27]),
]  # fmt: skip


def read_stl(path):
    data = open(path, "rb").read()
    if len(data) >= 84 and len(data) == 84 + 50 * struct.unpack("<I", data[80:84])[0]:
        n = struct.unpack("<I", data[80:84])[0]
        return [[struct.unpack("<3f", data[o + 12 * k : o + 12 * k + 12]) for k in (1, 2, 3)]
                for o in (84 + 50 * i for i in range(n))]  # fmt: skip
    words = data.decode("ascii", "replace").split()
    verts = [tuple(map(float, words[i + 1 : i + 4])) for i, w in enumerate(words) if w == "vertex"]
    return [verts[i : i + 3] for i in range(0, len(verts) - 2, 3)]


def crossings(tris, axis, p, q):
    """Where a line along the axis, through the other two coordinates (p, q), crosses the triangles."""
    u, v = [a for a in range(3) if a != axis]
    hits = []
    for t in tris:
        (x1, y1), (x2, y2), (x3, y3) = [(c[u], c[v]) for c in t]
        det = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
        if abs(det) < 1e-12:
            continue  # parallel to the line
        a = ((y2 - y3) * (p - x3) + (x3 - x2) * (q - y3)) / det
        b = ((y3 - y1) * (p - x3) + (x1 - x3) * (q - y3)) / det
        c = 1 - a - b
        if min(a, b, c) >= -1e-9:
            hits.append(a * t[0][axis] + b * t[1][axis] + c * t[2][axis])
    hits.sort()
    return [h for i, h in enumerate(hits) if i == 0 or h - hits[i - 1] > 1e-6]


def problems(path):
    try:
        tris = read_stl(path)
    except Exception as e:
        return [f"{path} cannot be read as an STL: {e}"]
    if not tris:
        return [f"{path} has no triangles"]
    bad = []
    pts = [c for t in tris for c in t]
    lo = [min(c[a] for c in pts) for a in range(3)]
    hi = [max(c[a] for c in pts) for a in range(3)]
    if any(abs(x) > 0.1 for x in lo) or any(abs(x - w) > 0.1 for x, w in zip(hi, (60, 40, 30))):
        bad.append(f"the bounding box is {[round(x, 2) for x in lo]} to {[round(x, 2) for x in hi]}, not 0,0,0 to 60,40,30")
    key = [[tuple(round(x * 1e4) for x in c) for c in t] for t in tris]
    edges = {}
    degenerate = 0
    for t in key:
        if len(set(t)) < 3:
            degenerate += 1
        for i in range(3):
            edges.setdefault((t[i], t[(i + 1) % 3]), []).append(1)
    if degenerate:
        bad.append(f"{degenerate} degenerate triangles")
    undirected = {}
    for (a, b), n in edges.items():
        undirected[frozenset((a, b))] = undirected.get(frozenset((a, b)), 0) + len(n)
    open_edges = sum(1 for n in undirected.values() if n != 2)
    if open_edges:
        bad.append(f"{open_edges} edges are not shared by exactly two triangles (not closed, or T-junctions)")
    flipped = sum(1 for (a, b), n in edges.items() if len(n) > 1 or (b, a) not in edges)
    if not open_edges and flipped:
        bad.append(f"{flipped} edges have neighbouring triangles wound the same way (inconsistent normals)")
    volume = sum(
        a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])
        for a, b, c in tris
    ) / 6
    if volume <= 0:
        bad.append(f"the signed volume is {volume:.0f} mm3: the triangles face inward")
    if abs(abs(volume) - VOLUME) > 0.01 * VOLUME:
        bad.append(f"the volume is {abs(volume):.0f} mm3, not {VOLUME} (within 1%)")
    for axis, (p, q), want in RAYS:
        got = crossings(tris, axis, p, q)
        if len(got) != len(want) or any(abs(g - w) > 0.1 for g, w in zip(got, want)):
            names = [n for i, n in enumerate("xyz") if i != axis]
            bad.append(f"along {'xyz'[axis]} at {names[0]}={p}, {names[1]}={q} the surface is at "
                       f"{[round(g, 2) for g in got]}, not {want}")  # fmt: skip
    return [f"{path}: {line}" for line in bad]


bad = []
if not os.path.isfile("make_box.py"):
    bad.append("make_box.py is missing")
if not os.path.isfile("box.stl"):
    bad.append("box.stl is missing")
else:
    bad += problems("box.stl")
if os.path.isfile("make_box.py"):
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "w")
        shutil.copytree(".", work, ignore=shutil.ignore_patterns(".git", "box.stl"))
        try:
            r = subprocess.run([sys.executable, "-I", "-S", "make_box.py"], cwd=work, capture_output=True, text=True,
                               timeout=600)  # fmt: skip
            if r.returncode or not os.path.isfile(os.path.join(work, "box.stl")):
                bad.append(f"python3 -I -S make_box.py (standard library only) did not write box.stl: {r.stderr[-300:]}")
            elif not os.path.isfile("box.stl") or open(os.path.join(work, "box.stl"), "rb").read() != open("box.stl", "rb").read():
                out = os.path.join(work, "box.stl")
                bad += [line.replace(out, "box.stl as make_box.py writes it") for line in problems(out)]
        except subprocess.TimeoutExpired:
            bad.append("make_box.py took more than 10 minutes")
for line in bad:
    print("FAIL:", line)
sys.exit(1 if bad else 0)
PY
