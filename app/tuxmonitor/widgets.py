# SPDX-License-Identifier: GPL-3.0-or-later
"""Custom drawing widgets: area charts, ring gauges, usage bars, cards."""

from __future__ import annotations

import math
from typing import Callable, Iterable

import gi

gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk, Pango  # noqa: E402

from .util import hex_to_rgb  # noqa: E402

# All drawing uses GTK's native, GPU-accelerated scene graph (Gsk paths),
# so no pycairo / gi-cairo dependency is needed.


def _rgba(r: float, g: float, b: float, a: float = 1.0) -> Gdk.RGBA:
    c = Gdk.RGBA()
    c.red, c.green, c.blue, c.alpha = r, g, b, a
    return c


# Note: never chain `Struct().init(...)` — the temporary can be freed while the
# returned wrapper still points at it. Keep the original object instead.

def _pt(x: float, y: float) -> Graphene.Point:
    p = Graphene.Point()
    p.init(x, y)
    return p


def _rect(x: float, y: float, w: float, h: float) -> Graphene.Rect:
    r = Graphene.Rect()
    r.init(x, y, w, h)
    return r


def _stop(offset: float, color: Gdk.RGBA) -> Gsk.ColorStop:
    s = Gsk.ColorStop()
    s.offset = offset
    s.color = color
    return s


def _rounded(x, y, w, h, r) -> Gsk.RoundedRect:
    rr = Gsk.RoundedRect()
    rr.init_from_rect(_rect(x, y, w, h), min(r, w / 2, h / 2))
    return rr


def _stroke(width: float, dash: list[float] | None = None) -> Gsk.Stroke:
    st = Gsk.Stroke.new(width)
    st.set_line_cap(Gsk.LineCap.ROUND)
    st.set_line_join(Gsk.LineJoin.ROUND)
    if dash:
        st.set_dash(dash)
    return st


def _draw_layout(snapshot, layout, x, y, color):
    snapshot.save()
    snapshot.translate(_pt(x, y))
    snapshot.append_layout(layout, color)
    snapshot.restore()


class Series:
    def __init__(self, history, color: str, label: str = "", fill: bool = True, width: float = 2.0):
        self.history = history
        self.rgb = hex_to_rgb(color)
        self.label = label
        self.fill = fill
        self.width = width


class Chart(Gtk.Widget):
    """Smooth, gradient-filled time series chart with a hover readout."""

    interval = 1.0  # seconds per sample, updated by the window

    def __init__(self, series: list[Series], maximum: float | None = None, min_max: float = 1.0,
                 points: int = 60, height: int = 140, formatter: Callable[[float], str] | None = None,
                 grid: bool = True, show_scale: bool = True, width: int = -1):
        super().__init__()
        self.series = series
        self.maximum = maximum
        self.min_max = min_max
        self.points = points
        self.formatter = formatter or (lambda v: f"{v:.0f}")
        self.grid = grid
        self.show_scale = show_scale
        self._hover_x: float | None = None
        self.set_size_request(width, height)
        self.set_hexpand(True)
        self.add_css_class("chart")

        motion = Gtk.EventControllerMotion()
        motion.connect("motion", self._on_motion)
        motion.connect("leave", self._on_leave)
        self.add_controller(motion)

    def _on_motion(self, _ctl, x, _y):
        self._hover_x = x
        self.queue_draw()

    def _on_leave(self, _ctl):
        self._hover_x = None
        self.queue_draw()

    def set_series(self, series: list[Series]):
        self.series = series
        self.queue_draw()

    def _scale(self) -> float:
        if self.maximum is not None:
            return self.maximum
        m = self.min_max
        for s in self.series:
            vals = list(s.history)[-self.points:]
            if vals:
                m = max(m, max(vals))
        # Round up to a "nice" number so the scale label looks deliberate.
        exp = 10 ** math.floor(math.log10(m * 1.1)) if m > 0 else 1
        for mult in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
            if mult * exp >= m * 1.1:
                return mult * exp
        return m * 1.2

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        if w <= 1 or h <= 1:
            return
        fg = self.get_color()
        top_pad, bottom_pad = 6, 2
        plot_h = h - top_pad - bottom_pad
        scale = self._scale()
        step = w / max(1, self.points - 1)

        if self.grid:
            b = Gsk.PathBuilder.new()
            for i in range(1, 4):
                y = round(top_pad + plot_h * i / 4) + 0.5
                b.move_to(0, y)
                b.line_to(w, y)
            snapshot.append_stroke(b.to_path(), _stroke(1, [3, 4]), _rgba(fg.red, fg.green, fg.blue, 0.08))

        def y_of(v):
            return top_pad + plot_h - (min(max(v, 0), scale) / scale) * plot_h

        all_pts = []
        for s in self.series:
            vals = list(s.history)[-self.points:]
            if len(vals) < 2:
                all_pts.append([])
                continue
            x0 = w - (len(vals) - 1) * step
            pts = [(x0 + i * step, y_of(v)) for i, v in enumerate(vals)]
            all_pts.append(pts)
            r, g, bl = s.rgb

            def trace(builder):
                builder.move_to(*pts[0])
                for (px, py), (x, y) in zip(pts, pts[1:]):
                    cx = (px + x) / 2
                    builder.cubic_to(cx, py, cx, y, x, y)

            if s.fill:
                fb = Gsk.PathBuilder.new()
                trace(fb)
                fb.line_to(pts[-1][0], h)
                fb.line_to(pts[0][0], h)
                fb.close()
                snapshot.push_fill(fb.to_path(), Gsk.FillRule.WINDING)
                snapshot.append_linear_gradient(
                    _rect(0, 0, w, h), _pt(0, top_pad), _pt(0, h),
                    [_stop(0, _rgba(r, g, bl, 0.38)), _stop(1, _rgba(r, g, bl, 0.0))])
                snapshot.pop()

            lb = Gsk.PathBuilder.new()
            trace(lb)
            snapshot.append_stroke(lb.to_path(), _stroke(s.width), _rgba(r, g, bl))

            # Glowing dot on the newest point.
            lx, ly = pts[-1]
            glow = Gsk.PathBuilder.new()
            glow.add_circle(_pt(lx - 1, ly), 6)
            snapshot.append_fill(glow.to_path(), Gsk.FillRule.WINDING, _rgba(r, g, bl, 0.25))
            dot = Gsk.PathBuilder.new()
            dot.add_circle(_pt(lx - 1, ly), 3)
            snapshot.append_fill(dot.to_path(), Gsk.FillRule.WINDING, _rgba(r, g, bl))

        if self.show_scale and self.maximum is None:
            layout = self.create_pango_layout(None)
            layout.set_markup(f"<span size='small'>{GLib.markup_escape_text(self.formatter(scale))}</span>", -1)
            _draw_layout(snapshot, layout, 6, top_pad, _rgba(fg.red, fg.green, fg.blue, 0.55))

        if self._hover_x is not None and any(all_pts):
            self._draw_hover(snapshot, w, h, all_pts, step)

    def _draw_hover(self, snapshot, w, h, all_pts, step):
        hx = self._hover_x
        lines = []
        idx_x = None
        seconds_ago = 0
        markers = []
        for s, pts in zip(self.series, all_pts):
            if not pts:
                continue
            i = int(round((hx - pts[0][0]) / step))
            if i < 0 or i >= len(pts):
                continue
            x, y = pts[i]
            idx_x = x
            vals = list(s.history)[-self.points:]
            markers.append((x, y, s.rgb))
            label = f"{s.label}  " if s.label else ""
            lines.append((s.rgb, f"{label}{self.formatter(vals[i])}"))
            seconds_ago = len(pts) - 1 - i
        if idx_x is None:
            return
        fg = self.get_color()
        vb = Gsk.PathBuilder.new()
        vb.move_to(round(idx_x) + 0.5, 0)
        vb.line_to(round(idx_x) + 0.5, h)
        snapshot.append_stroke(vb.to_path(), _stroke(1), _rgba(fg.red, fg.green, fg.blue, 0.25))
        for x, y, (r, g, b) in markers:
            mb = Gsk.PathBuilder.new()
            mb.add_circle(_pt(x, y), 4)
            snapshot.append_fill(mb.to_path(), Gsk.FillRule.WINDING, _rgba(r, g, b))

        def dot(r, g, b):
            return f"<span foreground='#{int(r*255):02x}{int(g*255):02x}{int(b*255):02x}'>●</span>"

        ago = f"{seconds_ago * Chart.interval:.0f}s ago" if seconds_ago else "now"
        markup = "\n".join(f"{dot(*rgb)} {GLib.markup_escape_text(t)}" for rgb, t in lines)
        markup += f"\n<span size='small' alpha='60%'>{ago}</span>"
        layout = self.create_pango_layout(None)
        layout.set_markup(f"<span size='small' weight='600'>{markup}</span>", -1)
        tw, th = layout.get_pixel_size()
        pad_x, pad_y = 8, 6
        if th + 2 * pad_y + 12 > h:
            # Small charts get one line, so the readout stays inside them
            # instead of covering the tile below.
            markup = "  ".join(f"{dot(*rgb)} {GLib.markup_escape_text(t.rsplit('  ', 1)[-1])}" for rgb, t in lines)
            layout.set_markup(f"<span size='small' weight='600'>{markup}  <span alpha='60%'>{ago}</span></span>", -1)
            tw, th = layout.get_pixel_size()
            pad_x, pad_y = 6, 3
        bw, bh = tw + 2 * pad_x, th + 2 * pad_y
        bx = idx_x + 10 if idx_x + 10 + bw < w else idx_x - 10 - bw
        bx = max(0, min(bx, w - bw))
        by = min(6, max(0, (h - bh) / 2))
        snapshot.push_clip(_rect(0, 0, w, h))
        bubble = Gsk.PathBuilder.new()
        bubble.add_rounded_rect(_rounded(bx, by, bw, bh, 8))
        snapshot.append_fill(bubble.to_path(), Gsk.FillRule.WINDING, _rgba(0.08, 0.08, 0.11, 0.92))
        _draw_layout(snapshot, layout, bx + pad_x, by + pad_y, _rgba(1, 1, 1))
        snapshot.pop()


class Ring(Gtk.Widget):
    """Circular percentage gauge with centred text."""

    def __init__(self, color: str, size: int = 96, thickness: float = 9):
        super().__init__()
        self.rgb = hex_to_rgb(color)
        self.fraction = 0.0
        self._shown = 0.0
        self.text = "–"
        self.caption = ""
        self.thickness = thickness
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self._anim = 0

    def set_color(self, color: str):
        rgb = hex_to_rgb(color)
        if rgb != self.rgb:
            self.rgb = rgb
            self.queue_draw()

    def set_value(self, fraction: float, text: str, caption: str = ""):
        self.fraction = max(0.0, min(1.0, fraction))
        if text != self.text or caption != self.caption:
            self.text = text
            self.caption = caption
            self.queue_draw()
        if not self._anim and abs(self.fraction - self._shown) >= 0.002:
            self._anim = self.add_tick_callback(self._animate)

    def _animate(self, *_):
        diff = self.fraction - self._shown
        if abs(diff) < 0.002:
            self._shown = self.fraction
            self.queue_draw()
            self._anim = 0
            return GLib.SOURCE_REMOVE
        self._shown += diff * 0.18
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        fg = self.get_color()
        cx, cy = w / 2, h / 2
        radius = min(w, h) / 2 - self.thickness / 2 - 1
        stroke = _stroke(self.thickness)

        track = Gsk.PathBuilder.new()
        track.add_circle(_pt(cx, cy), radius)
        snapshot.append_stroke(track.to_path(), stroke, _rgba(fg.red, fg.green, fg.blue, 0.09))

        f = self._shown
        if f > 0.001:
            r, g, b = self.rgb
            arc = Gsk.PathBuilder.new()
            if f >= 0.9995:
                arc.add_circle(_pt(cx, cy), radius)
            else:
                a = -math.pi / 2 + 2 * math.pi * f
                arc.move_to(cx, cy - radius)
                arc.svg_arc_to(radius, radius, 0, f > 0.5, True,
                               cx + radius * math.cos(a), cy + radius * math.sin(a))
            snapshot.append_stroke(arc.to_path(), stroke, _rgba(r, g, b))

        layout = self.create_pango_layout(None)
        size = "x-large" if min(w, h) >= 90 else "large"
        markup = f"<span size='{size}' weight='800'>{GLib.markup_escape_text(self.text)}</span>"
        if self.caption:
            markup += f"\n<span size='small' alpha='60%'>{GLib.markup_escape_text(self.caption)}</span>"
        layout.set_markup(markup, -1)
        layout.set_alignment(Pango.Alignment.CENTER)
        tw, th = layout.get_pixel_size()
        _draw_layout(snapshot, layout, cx - tw / 2, cy - th / 2, fg)


class SegmentBar(Gtk.Widget):
    """Rounded horizontal bar made of coloured segments (fractions of 1)."""

    def __init__(self, height: int = 10):
        super().__init__()
        self.segments: list[tuple[float, tuple[float, float, float]]] = []
        self.set_size_request(40, height)
        self.set_hexpand(True)
        self.set_valign(Gtk.Align.CENTER)

    def set_segments(self, segments: Iterable[tuple[float, str]]):
        new = [(max(0.0, f), hex_to_rgb(c)) for f, c in segments]
        if new != self.segments:
            self.segments = new
            self.queue_draw()

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        fg = self.get_color()
        snapshot.push_rounded_clip(_rounded(0, 0, w, h, h / 2))
        snapshot.append_color(_rgba(fg.red, fg.green, fg.blue, 0.09), _rect(0, 0, w, h))
        x = 0.0
        for frac, (r, g, b) in self.segments:
            sw = min(w - x, w * min(frac, 1.0))
            if sw <= 0:
                continue
            snapshot.append_color(_rgba(r, g, b), _rect(x, 0, sw, h))
            x += sw
        snapshot.pop()


class Dot(Gtk.Widget):
    def __init__(self, color: str, size: int = 10):
        super().__init__()
        self.rgb = hex_to_rgb(color)
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)

    def do_snapshot(self, snapshot):
        w, h = self.get_width(), self.get_height()
        b = Gsk.PathBuilder.new()
        b.add_circle(_pt(w / 2, h / 2), min(w, h) / 2)
        snapshot.append_fill(b.to_path(), Gsk.FillRule.WINDING, _rgba(*self.rgb))


def legend_dot(color: str, text: str) -> Gtk.Box:
    box = Gtk.Box(spacing=6)
    label = Gtk.Label(label=text, xalign=0)
    label.add_css_class("caption")
    box.append(Dot(color))
    box.append(label)
    box.label = label  # type: ignore[attr-defined]
    return box


def full_text_on_hover(label: Gtk.Label) -> Gtk.Label:
    """Shows the label's whole text as a tooltip, but only while the text is
    cut short with "…" (a long process name, say)."""
    def query(lbl, _x, _y, _keyboard, tooltip):
        if not lbl.get_layout().is_ellipsized():
            return False
        tooltip.set_text(lbl.get_label())
        return True

    label.set_has_tooltip(True)
    label.connect("query-tooltip", query)
    return label


def card(*children: Gtk.Widget, css: str = "", spacing: int = 12) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.add_css_class("tuxmonitor-card")
    if css:
        for c in css.split():
            box.add_css_class(c)
    for child in children:
        box.append(child)
    return box


def card_header(title: str, icon: str | None = None, accent: str | None = None) -> tuple[Gtk.Box, Gtk.Label]:
    """Card header with an icon, title and a right-aligned value label."""
    box = Gtk.Box(spacing=8)
    if icon:
        img = Gtk.Image.new_from_icon_name(icon)
        img.add_css_class("card-icon")
        if accent:
            img.add_css_class(f"accent-{accent}")
        box.append(img)
    # Long titles (a CPU's full name) end in "…" on narrow windows.
    t = Gtk.Label(label=title, xalign=0, hexpand=True, ellipsize=Pango.EllipsizeMode.END)
    t.add_css_class("card-title")
    box.append(t)
    value = Gtk.Label(xalign=1)
    value.add_css_class("card-value-small")
    box.append(value)
    return box, value


class StatGrid(Gtk.FlowBox):
    """Titled values with live-updatable values, in up to ``columns``
    columns. Narrow windows get fewer columns."""

    def __init__(self, columns: int = 2):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                         min_children_per_line=1, max_children_per_line=columns,
                         column_spacing=24, row_spacing=10, valign=Gtk.Align.START)
        self.add_css_class("tuxmonitor-flow")
        self._values: dict[str, Gtk.Label] = {}

    def add(self, key: str, title: str, value: str = "–") -> Gtk.Label:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        t = Gtk.Label(label=title, xalign=0)
        t.add_css_class("stat-title")
        v = Gtk.Label(label=value, xalign=0, selectable=False, ellipsize=Pango.EllipsizeMode.END)
        v.add_css_class("stat-value")
        box.append(t)
        box.append(v)
        flow_append(self, box)
        self._values[key] = v
        return v

    def set(self, key: str, value: str):
        lbl = self._values.get(key)
        if lbl is not None and lbl.get_label() != value:
            lbl.set_label(value)

    def show(self, key: str, visible: bool):
        """Shows or hides one value with its title."""
        lbl = self._values.get(key)
        if lbl is not None:
            lbl.get_parent().get_parent().set_visible(visible)


def big_value(css_accent: str | None = None) -> Gtk.Label:
    lbl = Gtk.Label(label="–", xalign=0)
    lbl.add_css_class("big-value")
    if css_accent:
        lbl.add_css_class(f"accent-{css_accent}")
    return lbl


def responsive_flow(min_per_line: int = 1, max_per_line: int = 2, spacing: int = 16) -> Gtk.FlowBox:
    fb = Gtk.FlowBox(
        selection_mode=Gtk.SelectionMode.NONE,
        homogeneous=True,
        min_children_per_line=min_per_line,
        max_children_per_line=max_per_line,
        column_spacing=spacing,
        row_spacing=spacing,
        valign=Gtk.Align.START,
    )
    fb.add_css_class("tuxmonitor-flow")
    return fb


def flow_append(fb: Gtk.FlowBox, widget: Gtk.Widget):
    child = Gtk.FlowBoxChild(focusable=False)
    child.set_child(widget)
    fb.append(child)


class MasonryLayout(Gtk.LayoutManager):
    """Children in up to ``columns`` columns, each at its natural height and
    added to the shortest column. Uses fewer columns when they don't fit."""

    def __init__(self, columns: int = 2, spacing: int = 16):
        super().__init__()
        self.columns = columns
        self.spacing = spacing

    @staticmethod
    def _children(widget):
        child = widget.get_first_child()
        while child is not None:
            if child.should_layout():
                yield child
            child = child.get_next_sibling()

    def _place(self, widget, width: int):
        """(child, x, y, width, height) for each child, and the total height."""
        kids = list(self._children(widget))
        widest = max((c.measure(Gtk.Orientation.HORIZONTAL, -1)[0] for c in kids), default=0)
        n = self.columns
        while n > 1 and width - self.spacing * (n - 1) < widest * n:
            n -= 1
        col_w = max(widest, (width - self.spacing * (n - 1)) // n)
        heights = [0] * n
        places = []
        for c in kids:
            h = c.measure(Gtk.Orientation.VERTICAL, col_w)[1]
            i = heights.index(min(heights))
            y = heights[i] + (self.spacing if heights[i] else 0)
            places.append((c, i * (col_w + self.spacing), y, col_w, h))
            heights[i] = y + h
        return places, max(heights, default=0)

    def do_get_request_mode(self, widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            sizes = [c.measure(orientation, -1)[:2] for c in self._children(widget)]
            if not sizes:
                return 0, 0, -1, -1
            minimum = max(s[0] for s in sizes)
            natural = max(s[1] for s in sizes) * self.columns + self.spacing * (self.columns - 1)
            return minimum, max(minimum, natural), -1, -1
        width = for_size if for_size >= 0 else self.do_measure(widget, Gtk.Orientation.HORIZONTAL, -1)[0]
        height = self._place(widget, width)[1]
        return height, height, -1, -1

    def do_allocate(self, widget, width, height, baseline):
        for child, x, y, w, h in self._place(widget, width)[0]:
            child.allocate(w, h, -1, Gsk.Transform().translate(_pt(x, y)))
