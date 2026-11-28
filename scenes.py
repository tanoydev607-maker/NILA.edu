"""ManimGL LessonScene: renders validated LessonSpec blocks using Text (no LaTeX)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

from manimlib import *  # noqa: F403

from app.render.safe_expr import compile_safe_expr

BG_COLOR = "#0B1020"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"
TEAL_ACCENT = "#14B8A6"
CARD_BG = "#111827"


def _load_render_plan() -> dict[str, Any]:
    plan_path = os.environ.get("NILAEDU_RENDER_PLAN", "")
    if not plan_path or not Path(plan_path).exists():
        raise RuntimeError(f"NILAEDU_RENDER_PLAN file not found: {plan_path!r}")
    return json.loads(Path(plan_path).read_text(encoding="utf-8"))


def _wrap_text_lines(text: str, max_chars: int = 56) -> str:
    words = text.split()
    lines: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for w in words:
        add = len(w) + (1 if cur else 0)
        if cur and cur_len + add > max_chars:
            lines.append(" ".join(cur))
            cur = [w]
            cur_len = len(w)
        else:
            cur.append(w)
            cur_len += add
    if cur:
        lines.append(" ".join(cur))
    return "\n".join(lines) if lines else " "


class LessonScene(Scene):
    def construct(self) -> None:
        plan = _load_render_plan()
        font = plan.get("font") or "Segoe UI"
        theme = plan.get("theme") or "#6366F1"
        blocks = plan.get("blocks", [])

        # Persistent subtle NILA.edu watermark
        watermark = Text("NILA.edu", font=font, font_size=22, color=TEXT_MUTED)
        watermark.set_opacity(0.65)
        watermark.to_corner(DR, buff=0.35)
        self.add(watermark)

        for idx, blk in enumerate(blocks):
            start_t = float(self.time)
            target_dur = max(1.0, float(blk.get("duration_s", 3.0)))
            content = self._render_block(blk, idx, len(blocks), font, theme)

            # Pad remaining time in this block to match soundtrack duration
            elapsed = float(self.time) - start_t
            remaining = target_dur - elapsed
            fade_out_t = 0.35 if remaining > 0.5 else 0.0
            wait_t = max(0.0, remaining - fade_out_t)
            if wait_t > 0.02:
                self.wait(wait_t)
            if content is not None:
                if fade_out_t > 0:
                    self.play(FadeOut(content), run_time=fade_out_t)
                else:
                    self.remove(content)

    def _make_header(self, label: str, idx: int, total: int, font: str, theme: str) -> VGroup:
        tag = Text(f"{idx + 1}/{total}  •  {label}", font=font, font_size=22, color=TEAL_ACCENT)
        tag.to_corner(UL, buff=0.4)
        bar = Line(LEFT * 6.2, RIGHT * 6.2, stroke_width=2, color=theme)
        bar.set_opacity(0.4)
        bar.next_to(tag, DOWN, buff=0.18, aligned_edge=LEFT)
        return VGroup(tag, bar)

    def _render_block(self, blk: dict[str, Any], idx: int, total: int, font: str, theme: str) -> Mobject | None:
        btype = blk.get("type")
        if btype == "title":
            title_m = Text(_wrap_text_lines(blk.get("title", ""), 32), font=font, font_size=52, color=TEXT_PRIMARY)
            sub_txt = blk.get("subtitle", "")
            accent_line = Line(LEFT * 2.5, RIGHT * 2.5, stroke_width=5, color=theme)
            grp = VGroup(title_m, accent_line)
            accent_line.next_to(title_m, DOWN, buff=0.3)
            if sub_txt:
                sub_m = Text(_wrap_text_lines(sub_txt, 54), font=font, font_size=28, color=TEXT_MUTED)
                sub_m.next_to(accent_line, DOWN, buff=0.3)
                grp.add(sub_m)
            grp.move_to(ORIGIN)
            self.play(FadeIn(title_m, shift=UP * 0.25), ShowCreation(accent_line), run_time=0.9)
            if sub_txt:
                self.play(FadeIn(grp[2]), run_time=0.5)
            return grp

        if btype == "bullets":
            header = self._make_header(blk.get("heading", "Key Points"), idx, total, font, theme)
            items = blk.get("items", [])
            rows = VGroup()
            for item in items:
                bullet = Dot(radius=0.08, color=theme)
                txt = Text(_wrap_text_lines(str(item), 58), font=font, font_size=28, color=TEXT_PRIMARY)
                txt.next_to(bullet, RIGHT, buff=0.25)
                rows.add(VGroup(bullet, txt))
            rows.arrange(DOWN, aligned_edge=LEFT, buff=0.35)
            rows.next_to(header, DOWN, buff=0.5, aligned_edge=LEFT)
            if rows.get_width() > 11.5:
                rows.set_width(11.5)
            self.play(FadeIn(header), run_time=0.4)
            for row in rows:
                self.play(FadeIn(row, shift=RIGHT * 0.2), run_time=0.35)
            return VGroup(header, rows)

        if btype == "equation":
            header = self._make_header("Mathematical Formulation", idx, total, font, theme)
            lines = blk.get("lines", [])
            hi = blk.get("highlight")
            eq_group = VGroup()
            for i, line in enumerate(lines):
                col = TEAL_ACCENT if (hi is not None and i == hi) else TEXT_PRIMARY
                m = Text(str(line), font=font, font_size=36, color=col)
                if hi is not None and i == hi:
                    box = RoundedRectangle(
                        width=max(m.get_width() + 0.6, 3.0),
                        height=m.get_height() + 0.35,
                        corner_radius=0.12,
                        stroke_color=theme,
                        stroke_width=3,
                    )
                    box.move_to(m)
                    eq_group.add(VGroup(box, m))
                else:
                    eq_group.add(m)
            eq_group.arrange(DOWN, buff=0.4)
            eq_group.move_to(ORIGIN + DOWN * 0.2)
            if eq_group.get_width() > 11.5:
                eq_group.set_width(11.5)
            self.play(FadeIn(header), run_time=0.35)
            for item in eq_group:
                self.play(Write(item), run_time=0.55)
            return VGroup(header, eq_group)

        if btype == "graph":
            label = blk.get("label") or f"y = {blk.get('expression', '')}"
            header = self._make_header(label, idx, total, font, theme)
            xr = blk.get("x_range", [-5.0, 5.0])
            yr = blk.get("y_range", [-5.0, 5.0])
            x_step = max((xr[1] - xr[0]) / 6.0, 0.5)
            y_step = max((yr[1] - yr[0]) / 4.0, 0.5)

            axes = Axes(
                x_range=(float(xr[0]), float(xr[1]), float(x_step)),
                y_range=(float(yr[0]), float(yr[1]), float(y_step)),
                width=9.6,
                height=4.8,
                axis_config={"stroke_color": TEXT_MUTED, "stroke_width": 2},
            )
            axes.move_to(DOWN * 0.35)

            fn_raw = compile_safe_expr(blk["expression"], (float(xr[0]), float(xr[1])))

            def safe_eval(x: float) -> float:
                try:
                    val = fn_raw(x)
                    if not math.isfinite(val):
                        raise ValueError("non-finite")
                except Exception:
                    try:
                        val = fn_raw(x + 1e-6)
                    except Exception:
                        val = 0.0
                lo, hi_y = float(yr[0]), float(yr[1])
                span = max(1.0, hi_y - lo)
                return max(lo - 0.1 * span, min(hi_y + 0.1 * span, float(val)))

            curve = axes.get_graph(safe_eval, x_range=(float(xr[0]), float(xr[1])), color=theme, stroke_width=4)
            x_min_lbl = Text(f"{xr[0]:g}", font=font, font_size=18, color=TEXT_MUTED).next_to(axes.x_axis.get_start(), DOWN, buff=0.15)
            x_max_lbl = Text(f"{xr[1]:g}", font=font, font_size=18, color=TEXT_MUTED).next_to(axes.x_axis.get_end(), DOWN, buff=0.15)
            self.play(FadeIn(header), ShowCreation(axes), FadeIn(x_min_lbl), FadeIn(x_max_lbl), run_time=0.8)
            self.play(ShowCreation(curve), run_time=1.0)
            return VGroup(header, axes, curve, x_min_lbl, x_max_lbl)

        if btype == "number_line":
            header = self._make_header("Number Line", idx, total, font, theme)
            n_min = float(blk.get("min", -5.0))
            n_max = float(blk.get("max", 5.0))
            step = max((n_max - n_min) / 8.0, 0.5)
            nl = NumberLine(x_range=(n_min, n_max, step), width=10.5, color=TEXT_MUTED, include_numbers=False)
            nl.move_to(ORIGIN)
            min_lbl = Text(f"{n_min:g}", font=font, font_size=22, color=TEXT_MUTED).next_to(nl.get_start(), DOWN, buff=0.25)
            max_lbl = Text(f"{n_max:g}", font=font, font_size=22, color=TEXT_MUTED).next_to(nl.get_end(), DOWN, buff=0.25)
            dots = VGroup()
            for pt in blk.get("points", []):
                p_clamped = max(n_min, min(n_max, float(pt)))
                pos = nl.n2p(p_clamped)
                d = Dot(pos, radius=0.11, color=TEAL_ACCENT)
                lbl = Text(f"{float(pt):g}", font=font, font_size=22, color=TEXT_PRIMARY).next_to(d, UP, buff=0.2)
                dots.add(VGroup(d, lbl))
            self.play(FadeIn(header), ShowCreation(nl), FadeIn(min_lbl), FadeIn(max_lbl), run_time=0.7)
            if len(dots) > 0:
                self.play(FadeIn(dots, scale=0.8), run_time=0.6)
            return VGroup(header, nl, min_lbl, max_lbl, dots)

        if btype == "bar_chart":
            header = self._make_header("Comparison Chart", idx, total, font, theme)
            labels = blk.get("labels", [])
            values = [float(v) for v in blk.get("values", [])]
            max_v = max([abs(v) for v in values] + [1.0])
            bars = VGroup()
            n = max(1, len(labels))
            bar_w = min(1.1, 8.5 / (n * 1.4))
            spacing = min(1.6, 9.5 / n)
            start_x = -0.5 * spacing * (n - 1)
            base_y = -1.6
            for i, (lbl, val) in enumerate(zip(labels, values)):
                h = max(0.15, (abs(val) / max_v) * 3.4)
                rect = Rectangle(width=bar_w, height=h, fill_color=theme if i % 2 == 0 else TEAL_ACCENT, fill_opacity=0.85, stroke_width=1, stroke_color=TEXT_PRIMARY)
                x = start_x + i * spacing
                rect.move_to([x, base_y + h / 2.0, 0])
                v_txt = Text(f"{val:g}", font=font, font_size=20, color=TEXT_PRIMARY).next_to(rect, UP, buff=0.12)
                l_txt = Text(str(lbl)[:12], font=font, font_size=18, color=TEXT_MUTED).next_to(rect, DOWN, buff=0.18)
                bars.add(VGroup(rect, v_txt, l_txt))
            self.play(FadeIn(header), run_time=0.4)
            self.play(GrowFromCenter(bars), run_time=0.9)
            return VGroup(header, bars)

        if btype == "flow":
            header = self._make_header("Concept Flow", idx, total, font, theme)
            nodes = blk.get("nodes", [])
            edges = blk.get("edges", [])
            n = len(nodes)
            node_groups = []
            box_w = min(2.3, 10.5 / max(1, n))
            spacing = min(3.0, 11.2 / max(1, n))
            start_x = -0.5 * spacing * (n - 1)
            for i, label in enumerate(nodes):
                box = RoundedRectangle(width=box_w, height=1.1, corner_radius=0.14, fill_color=CARD_BG, fill_opacity=0.95, stroke_color=theme, stroke_width=2.5)
                txt = Text(_wrap_text_lines(str(label), 16), font=font, font_size=20, color=TEXT_PRIMARY)
                if txt.get_width() > box_w - 0.25:
                    txt.set_width(box_w - 0.25)
                box.move_to([start_x + i * spacing, 0.0, 0])
                txt.move_to(box)
                node_groups.append(VGroup(box, txt))
            arrows = VGroup()
            for u, v in edges:
                if 0 <= u < n and 0 <= v < n and u != v:
                    arr = Arrow(node_groups[u].get_right(), node_groups[v].get_left(), buff=0.1, color=TEAL_ACCENT)
                    arrows.add(arr)
            all_nodes = VGroup(*node_groups)
            self.play(FadeIn(header), run_time=0.35)
            self.play(FadeIn(all_nodes), run_time=0.65)
            if len(arrows) > 0:
                self.play(ShowCreation(arrows), run_time=0.6)
            return VGroup(header, all_nodes, arrows)

        # summary (default)
        header = self._make_header("Key Takeaway", idx, total, font, theme)
        txt = Text(_wrap_text_lines(blk.get("text", ""), 50), font=font, font_size=32, color=TEXT_PRIMARY)
        box = RoundedRectangle(
            width=min(11.4, max(6.0, txt.get_width() + 1.0)),
            height=max(2.2, txt.get_height() + 0.9),
            corner_radius=0.2,
            fill_color=CARD_BG,
            fill_opacity=0.95,
            stroke_color=TEAL_ACCENT,
            stroke_width=3,
        )
        grp = VGroup(box, txt).move_to(ORIGIN)
        self.play(FadeIn(header), FadeIn(grp, scale=0.95), run_time=0.8)
        return VGroup(header, grp)
