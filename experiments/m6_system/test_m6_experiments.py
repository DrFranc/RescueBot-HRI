"""Unit tests verifying M6 W15 benchmark and plotting scripts using temp dirs only."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXP_DIR = Path(__file__).resolve().parent
GUI_DIR = REPO_ROOT / "host_app" / "m6_gui"
for p in (str(REPO_ROOT), str(EXP_DIR), str(GUI_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from local_stub_server import LocalRosbridgeStub  # noqa: E402
from plot_m6_results import generate_report_artifacts  # noqa: E402
from run_m6_bench import run_benchmark  # noqa: E402


class TestM6ExperimentScripts(unittest.TestCase):
    def test_bench_and_plot_pipeline_in_tempdir(self) -> None:
        stub = LocalRosbridgeStub(host="127.0.0.1", port=0, enable_synthetic_media=False)
        stub.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp)
                summary = run_benchmark(
                    url=f"ws://127.0.0.1:{stub.actual_port}",
                    trials=1,
                    out_dir=out_dir,
                    data_source="stub_self_check",
                )
                self.assertEqual(summary["passed_cases"], summary["total_cases"])
                self.assertEqual(summary["pass_rate_pct"], 100.0)
                self.assertTrue((out_dir / "m6_bench_trials.csv").is_file())
                self.assertTrue((out_dir / "m6_bench_summary.json").is_file())

                # Create temp metrics JSONL files to verify plotting script
                base_jsonl = out_dir / "base.jsonl"
                opt_jsonl = out_dir / "opt.jsonl"
                base_jsonl.write_text(
                    json.dumps(
                        {
                            "gazebo_rtf": 0.72,
                            "bridge_rtt_ms": 4.5,
                            "host_ram_pct": 93.4,
                            "host_cpu_pct": 82.0,
                            "wsl_ram_mb": 2600.0,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )
                opt_jsonl.write_text(
                    json.dumps(
                        {
                            "gazebo_rtf": 0.89,
                            "bridge_rtt_ms": 2.8,
                            "host_ram_pct": 76.2,
                            "host_cpu_pct": 54.0,
                            "wsl_ram_mb": 1820.0,
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )

                md_path = generate_report_artifacts(
                    out_dir=out_dir,
                    bench_summary_path=out_dir / "m6_bench_summary.json",
                    baseline_metrics_path=base_jsonl,
                    optimized_metrics_path=opt_jsonl,
                )
                self.assertTrue(md_path.is_file())
                lat_svg = out_dir / "latency_waterfall.svg"
                res_svg = out_dir / "resource_comparison.svg"
                self.assertTrue(lat_svg.is_file())
                self.assertTrue(res_svg.is_file())
                # Strictly verify generated SVGs are well-formed XML
                ET.fromstring(lat_svg.read_text(encoding="utf-8"))
                ET.fromstring(res_svg.read_text(encoding="utf-8"))
                self.assertIn("100.0%", md_path.read_text(encoding="utf-8"))
        finally:
            stub.stop()


if __name__ == "__main__":
    unittest.main()
