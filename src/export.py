"""Production sheet: quantities, time, material and costs of a series.

Exported as CSV (one row per file, then totals) or HTML (printed to PDF by
the interface). It is an internal estimate built from slicer values, not a
commercial quote: no tax, margin or legal mention is added.
Only file names are written, never folder paths.
"""

from __future__ import annotations

import csv
import html
from dataclasses import dataclass, field
from pathlib import Path

try:
    from . import gcode_meta
    from .gcode_meta import format_duration, format_mass, format_seconds
    from .planning import Schedule
except ImportError:
    import gcode_meta
    from gcode_meta import format_duration, format_mass, format_seconds
    from planning import Schedule


@dataclass
class SheetRow:
    name: str
    per_cycle: int
    quantity: int
    time_s: float | None
    grams: float | None


@dataclass
class Sheet:
    title: str
    generated: str
    folder_name: str
    preset: str
    cycles: int
    rows: list[SheetRow]
    schedule: Schedule
    price_per_kg: float | None
    rate_per_h: float | None
    warnings: list[str] = field(default_factory=list)

    @property
    def parts(self) -> int:
        return sum(r.quantity for r in self.rows)

    @property
    def material_cost(self) -> float | None:
        g = self.schedule.total_g
        return None if g is None or not self.price_per_kg else g / 1000 * self.price_per_kg

    @property
    def machine_cost(self) -> float | None:
        t = self.schedule.total_s
        return None if t is None or not self.rate_per_h else t / 3600 * self.rate_per_h

    @property
    def total_cost(self) -> float | None:
        costs = [c for c in (self.material_cost, self.machine_cost) if c is not None]
        return sum(costs) if costs else None


def build_sheet(rows: list[tuple[gcode_meta.FileMeta, int]], cycles: int, schedule: Schedule,
                folder_name: str, preset: str, generated: str,
                price_per_kg: float | None, rate_per_h: float | None,
                warnings: list[str]) -> Sheet:
    out = [SheetRow(m.path.name, c, c * cycles, m.time_s, m.filament_g)
           for m, c in rows if c > 0]
    return Sheet("Production sheet", generated, folder_name, preset, cycles, out, schedule,
                 price_per_kg, rate_per_h, warnings)


def _money(value: float | None) -> str:
    return "" if value is None else f"{value:.2f}"


def _num(value: float | None, digits: int = 1) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def write_csv(sheet: Sheet, path: Path) -> Path:
    """Comma-separated, dot decimals, UTF-8 (opens in LibreOffice / Excel import)."""
    s = sheet.schedule
    with open(path, "w", encoding="utf-8", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(["File", "Per cycle", "Quantity", "Time per part (min)",
                    "Filament per part (g)", "Time total (min)", "Filament total (g)"])
        for r in sheet.rows:
            w.writerow([r.name, r.per_cycle, r.quantity,
                        _num(r.time_s / 60 if r.time_s is not None else None),
                        _num(r.grams),
                        _num(r.time_s * r.quantity / 60 if r.time_s is not None else None),
                        _num(r.grams * r.quantity if r.grams is not None else None)])
        w.writerow([])
        for label, value in (
            ("Cycles", sheet.cycles), ("Parts", sheet.parts),
            ("Output files", len(s.files)),
            ("Transition duration (s)", _num(s.transition_s, 0)),
            ("Startup per file (s)", _num(s.startup_s, 0)),
            ("Total time (h)", _num(s.total_s / 3600 if s.total_s is not None else None, 2)),
            ("Total filament (g)", _num(s.total_g)),
            ("Filament price (per kg)", _money(sheet.price_per_kg)),
            ("Material cost", _money(sheet.material_cost)),
            ("Machine rate (per h)", _money(sheet.rate_per_h)),
            ("Machine cost", _money(sheet.machine_cost)),
            ("Total cost", _money(sheet.total_cost)),
        ):
            w.writerow([label, value])
    return path


def to_html(sheet: Sheet) -> str:
    s = sheet.schedule
    e = html.escape
    rows = "".join(
        f"<tr><td>{e(r.name)}</td><td class=n>{r.per_cycle}</td><td class=n>{r.quantity}</td>"
        f"<td class=n>{e(format_duration(r.time_s))}</td><td class=n>{e(format_mass(r.grams))}</td></tr>"
        for r in sheet.rows)
    files = "".join(
        f"<tr><td>File {f.index}</td><td class=n>{f.first}–{f.last}</td>"
        f"<td class=n>{e(format_duration(f.time_s))}</td><td class=n>{e(format_mass(f.grams))}</td></tr>"
        for f in s.files) if len(s.files) > 1 else ""
    def cost(v): return "—" if v is None else f"{v:.2f} €"
    summary = [
        ("Parts", f"{sheet.parts} ({sheet.cycles} cycle{'s' if sheet.cycles > 1 else ''})"),
        ("Estimated time", format_duration(s.total_s)),
        ("Filament", format_mass(s.total_g)),
        ("Material cost", cost(sheet.material_cost)
         + (f" (at {sheet.price_per_kg:g} €/kg)" if sheet.price_per_kg else "")),
        ("Machine cost", cost(sheet.machine_cost)
         + (f" (at {sheet.rate_per_h:g} €/h)" if sheet.rate_per_h else "")),
        ("Total cost", cost(sheet.total_cost)),
    ]
    summary_html = "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in summary)
    assumptions = (
        f"Time = slicer estimate of each part"
        + (f" + transition {format_seconds(s.transition_s)} per part" if s.transition_s else
           " (transition duration not set)")
        + (f" + startup {format_seconds(s.startup_s)} per file" if s.startup_s else
           " (startup not set)") + ".")
    warn = "".join(f"<li>{e(w)}</li>" for w in sheet.warnings)
    return f"""<html><head><meta charset="utf-8"><style>
body {{ font-family: sans-serif; color: #000; font-size: 10pt; }}
h1 {{ font-size: 18pt; margin: 0 0 4pt 0; }}
h2 {{ font-size: 12pt; margin: 14pt 0 4pt 0; }}
.muted {{ color: #5C5C5C; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #DADADA; padding: 4pt 6pt; text-align: left; }}
td.n {{ text-align: right; }}
</style></head><body>
<h1>{e(sheet.title)}</h1>
<p class=muted>{e(sheet.folder_name)} · transition “{e(sheet.preset)}” · {e(sheet.generated)}</p>
<h2>Summary</h2><table>{summary_html}</table>
<p class=muted>{e(assumptions)} Internal estimate, not a commercial quote.</p>
<h2>Parts</h2><table><tr><th>File</th><th>Per cycle</th><th>Quantity</th><th>Time / part</th><th>Filament / part</th></tr>{rows}</table>
{"<h2>Output files</h2><table><tr><th>File</th><th>Parts</th><th>Time</th><th>Filament</th></tr>" + files + "</table>" if files else ""}
{"<h2>Warnings</h2><ul>" + warn + "</ul>" if warn else ""}
</body></html>"""
