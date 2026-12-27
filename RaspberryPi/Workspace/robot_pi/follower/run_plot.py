"""Path-tracking metrics and an SVG plot, shared by the simulator and real mission logs."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from pathlib import Path

Point = tuple[float, float]


def _segment_distance(px: float, py: float, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    u = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - a[0]) * dx + (py - a[1]) * dy) / length2))
    return math.hypot(px - (a[0] + u * dx), py - (a[1] + u * dy))


def cross_track_errors(path: Sequence[Point], positions: Sequence[Point]) -> list[float]:
    """Distance from each position to the nearest segment of the planned path."""
    segments = list(itertools.pairwise(path)) or [(path[0], path[0])]
    return [min(_segment_distance(x, y, a, b) for a, b in segments) for x, y in positions]


def summary(path: Sequence[Point], positions: Sequence[Point]) -> dict:
    errors = cross_track_errors(path, positions) if positions else [0.0]
    end = positions[-1] if positions else path[0]
    return {"cte_max_m": max(errors), "cte_mean_m": sum(errors) / len(errors),
            "end_error_m": math.hypot(end[0] - path[-1][0], end[1] - path[-1][1])}


def write_svg(path_file: Path, plan: Sequence[Point], driven: Sequence[Point],
              title: str) -> None:
    xs = [p[0] for p in plan] + [p[0] for p in driven]
    ys = [p[1] for p in plan] + [p[1] for p in driven]
    pad = 0.15
    x0, x1 = min(xs) - pad, max(xs) + pad
    y0, y1 = min(ys) - pad, max(ys) + pad
    scale = 600.0 / max(x1 - x0, y1 - y0, 1e-6)
    width, height = (x1 - x0) * scale, (y1 - y0) * scale

    def sx(v: float) -> float:
        return (v - x0) * scale

    def sy(v: float) -> float:
        return height - (v - y0) * scale

    plan_pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in plan)
    driven_pts = " ".join(f"{sx(x):.1f},{sy(y):.1f}" for x, y in driven)
    marks = "".join(
        f'<circle cx="{sx(x):.1f}" cy="{sy(y):.1f}" r="5" fill="#d33"/>'
        f'<text x="{sx(x) + 7:.1f}" y="{sy(y) - 7:.1f}" font-size="13">{i}</text>'
        for i, (x, y) in enumerate(plan))
    grid = "".join(
        f'<line x1="{sx(g / 4):.1f}" y1="0" x2="{sx(g / 4):.1f}" y2="{height:.1f}" stroke="#eee"/>'
        for g in range(math.floor(x0 * 4), math.ceil(x1 * 4) + 1))
    grid += "".join(
        f'<line x1="0" y1="{sy(g / 4):.1f}" x2="{width:.1f}" y2="{sy(g / 4):.1f}" stroke="#eee"/>'
        for g in range(math.floor(y0 * 4), math.ceil(y1 * 4) + 1))
    start = (f'<circle cx="{sx(driven[0][0]):.1f}" cy="{sy(driven[0][1]):.1f}" r="4" '
             f'fill="#1565c0"/>') if driven else ""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height + 40:.0f}" '
        f'font-family="sans-serif"><rect width="100%" height="100%" fill="white"/>'
        f'<g transform="translate(0,40)">{grid}'
        f'<polyline points="{plan_pts}" fill="none" stroke="#d33" stroke-width="2" '
        f'stroke-dasharray="6,4"/>'
        f'<polyline points="{driven_pts}" fill="none" stroke="#1565c0" stroke-width="2"/>'
        f'{marks}{start}</g>'
        f'<text x="10" y="18" font-size="14">{title}</text>'
        f'<text x="10" y="34" font-size="12" fill="#555">red dashed: planned path | blue: '
        f'vehicle (grid 0.25 m)</text></svg>')
    path_file.write_text(svg, encoding="utf-8")
