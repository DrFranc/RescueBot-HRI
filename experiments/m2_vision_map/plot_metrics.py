"""Plot the recorded bag and pose results for the M2 handoff."""

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    bag = json.loads((args.results / 'bag_metrics.json').read_text(encoding='utf-8'))['trials']
    pose = json.loads((args.results / 'pose_metrics.json').read_text(encoding='utf-8'))
    styles = ['#176884', '#72aeb1']
    labels = ['640 px', '320 px']
    trials = [bag['640'], bag['320']]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.6), layout='constrained')
    for axis, values, title, fmt in (
        (axes[0], [trial['core_fps'] for trial in trials], 'Core processing · FPS', '%.0f'),
        (axes[1], [trial['map_to_world_xy_mean_m'] * 100 for trial in trials], 'Mean map–world XY gap · cm', '%.2f'),
    ):
        bars = axis.bar(labels, values, color=styles, width=0.6)
        axis.bar_label(bars, fmt=fmt, padding=4)
        axis.set_ylim(0, max(values) * 1.25)
        axis.set_title(title, fontsize=11, loc='left')
    bars = axes[2].bar(['Clear', 'End mask', 'Middle mask'], [pose[key]['macro_f1'] for key in ('clear', 'end', 'middle')],
                       color=['#176884', '#72aeb1', '#bd7a51'], width=0.6)
    axes[2].bar_label(bars, fmt='%.3f', padding=4)
    axes[2].set_ylim(0, 1.2)
    axes[2].set_title('Pose · macro F1', fontsize=11, loc='left')
    for axis in axes:
        axis.spines[['top', 'right']].set_visible(False)
        axis.grid(axis='y', alpha=0.2)
        axis.set_axisbelow(True)
    fig.suptitle('RescueBot HRI  |  M2 offline evaluation', fontsize=15, fontweight='bold')
    fig.savefig(args.output, dpi=180)


if __name__ == '__main__':
    main()
