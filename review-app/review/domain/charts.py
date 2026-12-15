"""Séries temporais e geometria de gráficos de linha em SVG (renderizados no servidor).

Sem biblioteca de gráficos: o template desenha o SVG a partir da geometria
calculada aqui, o que mantém o app compatível com uma CSP restrita.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta


def day_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


@dataclass
class Series:
    key: str            # usado no CSS (estilo da linha)
    label: str          # rótulo direto no fim da linha e na legenda
    points: list[tuple[date, float]]
    unit: str = ""
    # calculados por layout()
    path: str = ""
    dots: list[dict] = field(default_factory=list)
    end_x: float = 0
    end_y: float = 0
    end_value: str = ""


def layout(series: list[Series], y_max: float, width: int = 680, height: int = 240,
           y_ticks: int = 4, y_suffix: str = "") -> dict:
    """Geometria do gráfico: caminhos, pontos (com dica), eixos e grade."""
    left, right, top, bottom = 44, 118, 14, 30
    plot_w, plot_h = width - left - right, height - top - bottom
    days = sorted({d for s in series for d, _ in s.points})
    if not days:
        return {"empty": True, "width": width, "height": height}
    span = max(1, (days[-1] - days[0]).days)
    y_max = max(y_max, 1)

    def x(d: date) -> float:
        return left + (plot_w * ((d - days[0]).days / span) if len(days) > 1 else plot_w / 2)

    def y(v: float) -> float:
        return top + plot_h * (1 - v / y_max)

    for s in series:
        coords = [(x(d), y(v), d, v) for d, v in s.points]
        s.path = " ".join(f"{'M' if i == 0 else 'L'}{px:.1f},{py:.1f}" for i, (px, py, _, _) in enumerate(coords))
        s.dots = [{"x": round(px, 1), "y": round(py, 1),
                   "tip": f"{s.label} · {d:%d/%m}: {v:.0f}{s.unit}"} for px, py, d, v in coords]
        if coords:
            s.end_x, s.end_y = round(coords[-1][0], 1), round(coords[-1][1], 1)
            s.end_value = f"{coords[-1][3]:.0f}{s.unit}"

    # Rótulos no fim das linhas: afasta os que ficariam sobrepostos (mín. 18 px)
    # e mantém todos acima da linha das datas do eixo X.
    gap, floor = 18, top + plot_h - 10
    ends = sorted((s for s in series if s.points), key=lambda s: s.end_y)
    for prev, cur in zip(ends, ends[1:]):
        if cur.end_y - prev.end_y < gap:
            cur.end_y = round(prev.end_y + gap, 1)
    if ends and ends[-1].end_y > floor:
        ends[-1].end_y = floor
        for cur, prev in zip(reversed(ends[:-1]), reversed(ends[1:])):
            if prev.end_y - cur.end_y < gap:
                cur.end_y = round(prev.end_y - gap, 1)

    grid = [{"y": round(y(y_max * i / y_ticks), 1), "label": f"{y_max * i / y_ticks:.0f}{y_suffix}"}
            for i in range(y_ticks + 1)]
    picks = sorted({0, len(days) // 2, len(days) - 1})
    x_labels = [{"x": round(x(days[i]), 1), "label": f"{days[i]:%d/%m}"} for i in picks]
    return {
        "empty": False, "width": width, "height": height, "series": series,
        "grid": grid, "x_labels": x_labels,
        "plot_left": left, "plot_right": width - right, "plot_bottom": top + plot_h,
        "label_x": width - right + 10,
    }
