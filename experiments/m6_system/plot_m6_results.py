"""Generate W15 M6 report charts (zero-dependency SVG) and Markdown summary tables.

Consumes real m6_bench_summary.json and /system/metrics JSONL files collected
during Gate 2 / W15 runs on the RTX 5060 demonstration machine.
"""

from __future__ import annotations

import argparse
import html
import json
import statistics
from pathlib import Path
from typing import Dict, List, Optional


def load_metrics_jsonl(path: Path) -> List[dict]:
    rows: List[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def summarize_metrics(rows: List[dict]) -> Dict[str, Optional[float]]:
    def _mean(key: str) -> Optional[float]:
        vals = [float(r[key]) for r in rows if isinstance(r.get(key), (int, float))]
        return round(statistics.mean(vals), 2) if vals else None

    def _max(key: str) -> Optional[float]:
        vals = [float(r[key]) for r in rows if isinstance(r.get(key), (int, float))]
        return round(max(vals), 2) if vals else None

    return {
        "samples": len(rows),
        "gazebo_rtf_mean": _mean("gazebo_rtf"),
        "bridge_rtt_ms_mean": _mean("bridge_rtt_ms"),
        "host_ram_pct_mean": _mean("host_ram_pct"),
        "host_ram_pct_max": _max("host_ram_pct"),
        "host_cpu_pct_mean": _mean("host_cpu_pct"),
        "wsl_ram_mb_mean": _mean("wsl_ram_mb"),
    }


def render_bar_chart_svg(
    title: str,
    bars: List[tuple[str, float, str]],
    unit: str,
    threshold: Optional[tuple[float, str]] = None,
    width: int = 720,
    height: int = 340,
) -> str:
    """Render a clean vector SVG bar chart with zero external plotting dependencies."""
    pad_l, pad_r, pad_t, pad_b = 70, 30, 50, 70
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    max_val = max([v for _, v, _ in bars] + ([threshold[0]] if threshold else [1.0])) * 1.18
    max_val = max(max_val, 1e-3)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{width/2:.1f}" y="28" text-anchor="middle" font-family="Segoe UI, Arial" font-size="16" font-weight="bold" fill="#111827">{html.escape(title, quote=False)}</text>',
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+plot_h}" stroke="#475569" stroke-width="1.5"/>',
        f'<line x1="{pad_l}" y1="{pad_t+plot_h}" x2="{pad_l+plot_w}" y2="{pad_t+plot_h}" stroke="#475569" stroke-width="1.5"/>',
    ]

    # Grid lines
    for i in range(5):
        frac = i / 4.0
        y = pad_t + plot_h * (1.0 - frac)
        val = max_val * frac
        lines.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{pad_l+plot_w}" y2="{y:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3"/>'
        )
        lines.append(
            f'<text x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end" font-family="Consolas, monospace" font-size="11" fill="#475569">{val:.1f}</text>'
        )

    n = max(1, len(bars))
    slot = plot_w / n
    bar_w = min(72.0, slot * 0.56)
    esc_unit = html.escape(unit, quote=False)
    for idx, (label, val, color) in enumerate(bars):
        cx = pad_l + slot * (idx + 0.5)
        bh = (val / max_val) * plot_h
        y = pad_t + plot_h - bh
        lines.append(
            f'<rect x="{cx - bar_w/2:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="4" fill="{color}"/>'
        )
        lines.append(
            f'<text x="{cx:.1f}" y="{y-6:.1f}" text-anchor="middle" font-family="Consolas, monospace" font-size="11" font-weight="bold" fill="#0f172a">{val:.1f} {esc_unit}</text>'
        )
        lines.append(
            f'<text x="{cx:.1f}" y="{pad_t+plot_h+20:.1f}" text-anchor="middle" font-family="Segoe UI, Arial" font-size="11" fill="#334155">{html.escape(label, quote=False)}</text>'
        )

    if threshold is not None:
        t_val, t_label = threshold
        ty = pad_t + plot_h * (1.0 - t_val / max_val)
        lines.append(
            f'<line x1="{pad_l}" y1="{ty:.1f}" x2="{pad_l+plot_w}" y2="{ty:.1f}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="6,4"/>'
        )
        lines.append(
            f'<text x="{pad_l+plot_w-4}" y="{ty-6:.1f}" text-anchor="end" font-family="Segoe UI, Arial" font-size="11" font-weight="bold" fill="#dc2626">{html.escape(t_label, quote=False)}</text>'
        )

    lines.append("</svg>")
    return "\n".join(lines)


def generate_report_artifacts(
    out_dir: Path,
    bench_summary_path: Optional[Path] = None,
    baseline_metrics_path: Optional[Path] = None,
    optimized_metrics_path: Optional[Path] = None,
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_sections: List[str] = ["# M6 系统实测汇总表\n"]

    if bench_summary_path and bench_summary_path.is_file():
        bench = json.loads(bench_summary_path.read_text(encoding="utf-8"))
        md_sections.append(f"## 1. 安全互锁与冲突注入测试（数据源：`{bench.get('data_source')}`）\n")
        md_sections.append(
            f"- 总通过率：**{bench['passed_cases']}/{bench['total_cases']} ({bench['pass_rate_pct']}%)**\n"
        )
        md_sections.append("| 测试场景 | P50 (ms) | P95 (ms) | Max (ms) |")
        md_sections.append("|---|---:|---:|---:|")
        g = bench.get("gui_estop_ms") or {}
        m3 = bench.get("gesture_estop_ms") or {}
        md_sections.append(f"| GUI L0 急停锁定 | {g.get('p50')} | {g.get('p95')} | {g.get('max')} |")
        md_sections.append(f"| 手势 Open_Palm L0 抢占 | {m3.get('p50')} | {m3.get('p95')} | {m3.get('max')} |")
        md_sections.append(
            f"| host_bridge 心跳断连 L0 | {bench.get('heartbeat_disconnect_ms')} | - | - |\n"
        )

        bars = []
        if isinstance(g.get("p50"), (int, float)):
            bars.append(("GUI L0 P50", float(g["p50"]), "#2563eb"))
        if isinstance(g.get("p95"), (int, float)):
            bars.append(("GUI L0 P95", float(g["p95"]), "#1d4ed8"))
        if isinstance(m3.get("p50"), (int, float)):
            bars.append(("Gesture L0 P50", float(m3["p50"]), "#0d9488"))
        if isinstance(m3.get("p95"), (int, float)):
            bars.append(("Gesture L0 P95", float(m3["p95"]), "#0f766e"))
        if bars:
            svg = render_bar_chart_svg(
                title="M6 L0 Safety Interlock Response Latency",
                bars=bars,
                unit="ms",
                threshold=(50.0, "Target < 50 ms"),
            )
            (out_dir / "latency_waterfall.svg").write_text(svg, encoding="utf-8")

    if baseline_metrics_path and baseline_metrics_path.is_file():
        base = summarize_metrics(load_metrics_jsonl(baseline_metrics_path))
        opt = (
            summarize_metrics(load_metrics_jsonl(optimized_metrics_path))
            if optimized_metrics_path and optimized_metrics_path.is_file()
            else None
        )
        md_sections.append("## 2. 宿主机资源与仿真 RTF 对比\n")
        md_sections.append("| 指标 | 优化前（Baseline） | 优化后（ADR-002） |")
        md_sections.append("|---|---:|---:|")
        for label, key in (
            ("Gazebo RTF 均值（目标 ≥ 0.7）", "gazebo_rtf_mean"),
            ("桥接 RTT 均值 (ms)", "bridge_rtt_ms_mean"),
            ("宿主机 RAM 均值 (%)", "host_ram_pct_mean"),
            ("宿主机 RAM 峰值（红线 ≤ 92%）", "host_ram_pct_max"),
            ("宿主机 CPU 均值 (%)", "host_cpu_pct_mean"),
            ("WSL2 RAM 均值 (MiB)", "wsl_ram_mb_mean"),
        ):
            md_sections.append(f"| {label} | {base.get(key)} | {opt.get(key) if opt else '--'} |")
        md_sections.append("")

        ram_bars = []
        if isinstance(base.get("host_ram_pct_max"), (int, float)):
            ram_bars.append(("Baseline RAM Peak", float(base["host_ram_pct_max"]), "#f97316"))
        if opt and isinstance(opt.get("host_ram_pct_max"), (int, float)):
            ram_bars.append(("Optimized RAM Peak", float(opt["host_ram_pct_max"]), "#16a34a"))
        if ram_bars:
            svg = render_bar_chart_svg(
                title="Host RAM Peak Before vs After ADR-002 Optimization",
                bars=ram_bars,
                unit="%",
                threshold=(92.0, "ADR-002 Redline (92%)"),
            )
            (out_dir / "resource_comparison.svg").write_text(svg, encoding="utf-8")

    md_path = out_dir / "summary_tables.md"
    md_path.write_text("\n".join(md_sections) + "\n", encoding="utf-8")
    return md_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate M6 W15 SVG charts and Markdown tables from real logs")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--bench-summary", type=Path, default=None)
    parser.add_argument("--baseline-metrics", type=Path, default=None)
    parser.add_argument("--optimized-metrics", type=Path, default=None)
    args = parser.parse_args()

    md_path = generate_report_artifacts(
        out_dir=args.out_dir,
        bench_summary_path=args.bench_summary,
        baseline_metrics_path=args.baseline_metrics,
        optimized_metrics_path=args.optimized_metrics,
    )
    print(f"Generated M6 report artifacts in {args.out_dir} (summary: {md_path})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
