# M6 联调一键启动与 W15 消融实验手册

> **严守红线（`AGENTS.md`）**：本目录脚本用于采集主力机真实运行日志并自动出图，**严禁将 `--self-check-stub` 产出的结果冒充为真实实验数据**。

## 1. Gate 1 / Gate 2 一键启动（主力机 RTX 5060）

### Step 1：WSL2 侧启动 `rosbridge_websocket` + `m6_arbitrator`
```bash
cd /mnt/c/<your-repo-path>/RescueBot-HRI
bash ros2_ws/src/m6_arbitrator/scripts/run_m6_wsl.sh
```
默认自动声明：`ROS_DOMAIN_ID=41`、`ROS_LOCALHOST_ONLY=1`、`use_sim_time:=true`，并监听 `ws://127.0.0.1:9090`。

### Step 2：Windows 宿主机启动四宫格指挥 GUI（并落盘 `/system/metrics`）
```powershell
.\host_app\m6_gui\run_gui.ps1 -Url ws://127.0.0.1:9090 -MetricsLog experiments\m6_system\w15_baseline_metrics.jsonl
```
- 本机无 WSL2 体验界面演示：
```powershell
.\host_app\m6_gui\run_gui.ps1 -Demo
```

---

## 2. W15 独立消融与冲突注入实验（12/10 – 12/13）

### 2.1 自动执行 4 级冲突注入、L0 锁定/复位与心跳断连测时
确保主力机已启动 M1 + M6（及全链路节点）后运行：
```powershell
python -X utf8 experiments/m6_system/run_m6_bench.py `
  --url ws://127.0.0.1:9090 `
  --trials 5 `
  --out-dir experiments/m6_system/w15_real_run
```
产物：`m6_bench_trials.csv`、`m6_bench_summary.json`。

### 2.2 一键生成报告图表（SVG 矢量图 + Markdown 汇总表）
```powershell
python -X utf8 experiments/m6_system/plot_m6_results.py `
  --out-dir experiments/m6_system/w15_real_run `
  --bench-summary experiments/m6_system/w15_real_run/m6_bench_summary.json `
  --baseline-metrics experiments/m6_system/w15_baseline_metrics.jsonl `
  --optimized-metrics experiments/m6_system/w15_optimized_metrics.jsonl
```
产物：`latency_waterfall.svg`、`resource_comparison.svg`、`summary_tables.md`。

---

## 3. 本地脚本自检命令（不产出假数据文件）
```powershell
python -X utf8 interfaces/validate_contract.py --self-test
python -X utf8 -m unittest discover -s ros2_ws/src/m6_arbitrator/test -v
python -X utf8 -m unittest discover -s host_app/m6_gui -p "test_*.py" -v
python -X utf8 -m unittest discover -s experiments/m6_system -p "test_*.py" -v
```
