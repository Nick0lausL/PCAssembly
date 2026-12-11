import argparse
import csv
import random
import statistics
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib.pyplot as plt


MODE_ORDER = ["ar_overlay", "written_manual"]
MODE_LABELS = {
    "ar_overlay": "AR Overlay",
    "written_manual": "Written Manual",
}
MODE_COLORS = {
    "ar_overlay": "#0284c7",      # Blue
    "written_manual": "#ea580c",  # Orange
}

# (csv_column, chart_title, y_axis_label, unit_suffix)
CORE_METRICS: List[Tuple[str, str, str, str]] = [
    ("total_time_sec", "Task Completion Time", "Seconds (s)", "s"),
    ("avg_step_time_sec", "Average Time per Step", "Seconds (s)", "s"),
    ("total_errors", "Total Errors", "Error Count", ""),
    ("avg_hazard_reaction_ms", "Safety Warning Reaction Time", "Milliseconds (ms)", " ms"),
    ("coolant_red_sec", "Coolant Red-Zone Duration (>65 PSI)", "Seconds (s)", "s"),
    ("total_paused_sec", "Total Paused Time", "Seconds (s)", "s"),
]

ERROR_BREAKDOWN_METRICS: List[Tuple[str, str]] = [
    ("wrong_part_errors", "Wrong Part"),
    ("wrong_tool_errors", "Wrong Tool"),
    ("safety_violations", "Safety Violations"),
]


def parse_float(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_bool(value: Optional[str]) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"true", "1", "yes"}


def parse_hazards_triggered(value: Optional[str]) -> int:
    if not value or "/" not in value:
        return 0
    try:
        return int(value.split("/")[1].strip())
    except (ValueError, IndexError):
        return 0


def load_csv_rows(csv_path: Path, completed_only: bool = False) -> Dict[str, List[Dict[str, str]]]:
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    grouped: Dict[str, List[Dict[str, str]]] = {mode: [] for mode in MODE_ORDER}
    skipped_overheated = 0

    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            mode = (row.get("mode") or "").strip()
            if mode not in grouped:
                continue
            if completed_only and parse_bool(row.get("overheated")):
                skipped_overheated += 1
                continue
            grouped[mode].append(row)

    if skipped_overheated > 0:
        print(f"Excluded {skipped_overheated} overheated run(s) (--completed-only enabled).")

    return grouped


def extract_metric_values(rows: List[Dict[str, str]], column: str) -> List[float]:
    values: List[float] = []
    for row in rows:
        # Ignore hazard reaction time on runs where no hazard was ever triggered (e.g., 0/0)
        if column == "avg_hazard_reaction_ms":
            if "hazards_acted_on" in row and parse_hazards_triggered(row.get("hazards_acted_on")) == 0:
                continue
        val = parse_float(row.get(column))
        if val is not None:
            values.append(val)
    return values


def compute_stats(values: List[float]) -> Tuple[float, float, float]:
    """Returns (mean, std_dev, median)."""
    if not values:
        return 0.0, 0.0, 0.0
    mean_val = statistics.mean(values)
    sd_val = statistics.stdev(values) if len(values) >= 2 else 0.0
    median_val = statistics.median(values)
    return mean_val, sd_val, median_val


def format_pct_change(ar_mean: float, manual_mean: float) -> str:
    if manual_mean == 0:
        if ar_mean == 0:
            return "0.0% diff"
        return "N/A"
    pct = ((ar_mean - manual_mean) / manual_mean) * 100.0
    sign = "+" if pct > 0 else ""
    return f"AR vs Manual: {sign}{pct:.1f}%"


def print_summary_table(grouped: Dict[str, List[Dict[str, str]]]) -> None:
    ar_n = len(grouped["ar_overlay"])
    man_n = len(grouped["written_manual"])
    print("\n=== PCAssembly Mode Comparison Summary ===")
    print(f"Runs analyzed -> AR Overlay: n={ar_n} | Written Manual: n={man_n}")

    for mode in MODE_ORDER:
        rows = grouped[mode]
        if rows and "overheated" in rows[0]:
            overheats = sum(1 for r in rows if parse_bool(r.get("overheated")))
            print(f"  {MODE_LABELS[mode]} overheated runs: {overheats}/{len(rows)}")

    header = f"\n{'Metric':<36} {'AR Mean ± SD':<18} {'Manual Mean ± SD':<18} {'Change (Lower=Better)'}"
    print(header)
    print("-" * len(header))

    all_metrics = [(col, title, unit) for col, title, _, unit in CORE_METRICS] + [
        (col, f"Error: {label}", "") for col, label in ERROR_BREAKDOWN_METRICS
    ]

    for col, title, unit in all_metrics:
        ar_vals = extract_metric_values(grouped["ar_overlay"], col)
        man_vals = extract_metric_values(grouped["written_manual"], col)

        ar_mean, ar_sd, _ = compute_stats(ar_vals)
        man_mean, man_sd, _ = compute_stats(man_vals)

        ar_str = f"{ar_mean:.2f} ± {ar_sd:.2f}{unit}" if ar_vals else "No data"
        man_str = f"{man_mean:.2f} ± {man_sd:.2f}{unit}" if man_vals else "No data"
        diff_str = format_pct_change(ar_mean, man_mean) if (ar_vals and man_vals) else "—"

        print(f"{title:<36} {ar_str:<18} {man_str:<18} {diff_str}")
    print()


def plot_core_metrics(grouped: Dict[str, List[Dict[str, str]]], output_path: Path) -> None:
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, axes = plt.subplots(2, 3, figsize=(15.5, 9.2))
    axes_flat = axes.flatten()
    rng = random.Random(42)

    for ax, (col, title, ylabel, unit) in zip(axes_flat, CORE_METRICS):
        means = []
        sds = []
        all_points = []
        counts = []

        for mode in MODE_ORDER:
            vals = extract_metric_values(grouped[mode], col)
            mean_v, sd_v, _ = compute_stats(vals)
            means.append(mean_v)
            sds.append(sd_v)
            all_points.append(vals)
            counts.append(len(vals))

        x_positions = [0, 1]
        colors = [MODE_COLORS[m] for m in MODE_ORDER]
        x_labels = [
            f"{MODE_LABELS[m]}\n(n={counts[i]})" for i, m in enumerate(MODE_ORDER)
        ]

        bars = ax.bar(
            x_positions,
            means,
            width=0.52,
            color=colors,
            alpha=0.85,
            edgecolor="#1e293b",
            linewidth=1.0,
            zorder=2,
        )

        # Draw error bars only where n >= 2
        for x, mean_v, sd_v, n in zip(x_positions, means, sds, counts):
            if n >= 2 and sd_v > 0:
                ax.errorbar(
                    x,
                    mean_v,
                    yerr=sd_v,
                    fmt="none",
                    ecolor="#0f172a",
                    elinewidth=1.4,
                    capsize=5,
                    zorder=4,
                )

        # Overlay individual attempt data points
        for x, pts in zip(x_positions, all_points):
            if pts:
                jittered_x = [x + rng.uniform(-0.1, 0.1) for _ in pts]
                ax.scatter(
                    jittered_x,
                    pts,
                    color="#0f172a",
                    alpha=0.65,
                    s=26,
                    zorder=5,
                    label="_nolegend_",
                )

        # Compute clean upper y-limit so labels do not clip
        top_candidates = [0.0]
        for mean_v, sd_v, pts in zip(means, sds, all_points):
            top_candidates.append(mean_v + sd_v)
            if pts:
                top_candidates.append(max(pts))
        max_y = max(top_candidates)
        ax.set_ylim(0, max_y * 1.28 if max_y > 0 else 1.0)

        # Place mean labels above each bar/error bar
        for bar, mean_v, sd_v, n in zip(bars, means, sds, counts):
            label_y = mean_v + (sd_v if n >= 2 else 0.0) + (ax.get_ylim()[1] * 0.03)
            label_text = f"{mean_v:.1f}{unit}" if n > 0 else "N/A"
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                label_y,
                label_text,
                ha="center",
                va="bottom",
                fontsize=9.5,
                fontweight="bold",
                color="#0f172a",
            )

        # Show % difference badge when both modes have data
        if counts[0] > 0 and counts[1] > 0:
            badge_text = format_pct_change(means[0], means[1])
            is_ar_better = means[0] <= means[1]
            badge_color = "#dcfce7" if is_ar_better else "#fee2e2"
            border_color = "#16a34a" if is_ar_better else "#dc2626"
            ax.text(
                0.5,
                0.95,
                badge_text,
                transform=ax.transAxes,
                ha="center",
                va="top",
                fontsize=8.5,
                fontweight="bold",
                color="#0f172a",
                bbox=dict(
                    boxstyle="round,pad=0.3",
                    facecolor=badge_color,
                    edgecolor=border_color,
                    linewidth=0.9,
                ),
            )

        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10)
        ax.set_ylabel(ylabel, fontsize=9.5)
        ax.set_xticks(x_positions)
        ax.set_xticklabels(x_labels, fontsize=9.5)
        ax.grid(axis="x", visible=False)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)

    fig.suptitle(
        "PCAssembly Evaluation: AR Overlay vs. Written Manual (Lower is Better)",
        fontsize=14.5,
        fontweight="bold",
        y=0.98,
    )
    fig.text(
        0.5,
        0.01,
        "Bars show mean values; error bars show ±1 SD (when n ≥ 2); black dots show individual attempts.",
        ha="center",
        fontsize=9,
        color="#475569",
    )
    plt.tight_layout(rect=[0, 0.03, 1, 0.94])
    fig.savefig(output_path, dpi=300, bbox_inches="tight")
    print(f"Saved core comparison chart to: {output_path}")


def plot_error_breakdown(grouped: Dict[str, List[Dict[str, str]]], output_path: Path) -> None:
    plt.style.use("seaborn-v0_8-whitegrid")
    fig, ax = plt.subplots(figsize=(9, 5.2))

    categories = [label for _, label in ERROR_BREAKDOWN_METRICS]
    x_base = list(range(len(categories)))
    bar_width = 0.34

    max_height = 0.0

    for idx, mode in enumerate(MODE_ORDER):
        means = []
        sds = []
        counts = []
        for col, _ in ERROR_BREAKDOWN_METRICS:
            vals = extract_metric_values(grouped[mode], col)
            mean_v, sd_v, _ = compute_stats(vals)
            means.append(mean_v)
            sds.append(sd_v)
            counts.append(len(vals))
            max_height = max(max_height, mean_v + (sd_v if len(vals) >= 2 else 0.0))

        offset = -bar_width / 2 if idx == 0 else bar_width / 2
        positions = [x + offset for x in x_base]

        bars = ax.bar(
            positions,
            means,
            width=bar_width,
            color=MODE_COLORS[mode],
            alpha=0.88,
            edgecolor="#1e293b",
            linewidth=1.0,
            label=f"{MODE_LABELS[mode]} (n={len(grouped[mode])})",
            zorder=2,
        )

        for pos, mean_v, sd_v, n in zip(positions, means, sds, counts):
            if n >= 2 and sd_v > 0:
                ax.errorbar(
                    pos,
                    mean_v,
                    yerr=sd_v,
                    fmt="none",
                    ecolor="#0f172a",
                    elinewidth=1.3,
                    capsize=4,
                    zorder=4,
                )

        y_pad = (max_height * 0.04) if max_height > 0 else 0.04
        for bar, mean_v, sd_v, n in zip(bars, means, sds, counts):
            label_y = mean_v + (sd_v if n >= 2 else 0.0) + y_pad
            ax.text(
                bar.get_x() + bar.get_width() / 2.0,
                label_y,
                f"{mean_v:.2f}" if n > 0 else "N/A",
                ha="center",
                va="bottom",
                fontsize=9,
                fontweight="bold",
                color="#0f172a",
            )

    ax.set_ylim(0, max_height * 1.25 if max_height > 0 else 1.0)
    ax.set_title("Mean Error Breakdown by Category (Lower is Better)", fontsize=13, fontweight="bold", pad=12)
    ax.set_ylabel("Mean Errors per Attempt", fontsize=10)
    ax.set_xticks(x_base)
    ax.set_xticklabels(categories, fontsize=10.5)
    ax.legend(frameon=True, facecolor="white", edgecolor="#cbd5e1")
    ax.grid(axis="x", visible=False)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    plt.tight_layout()
    fig.savefig(output_path, dpi=300, bbox_inches="tight")
    print(f"Saved error breakdown chart to: {output_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare AR Overlay vs. Written Manual metrics from a PCAssembly CSV log."
    )
    parser.add_argument(
        "csv_file",
        nargs="?",
        default="results/experiment_results.csv",
        help="Path to the experiment CSV file (default: results/experiment_results.csv)",
    )
    parser.add_argument(
        "--output-dir",
        default="results/charts",
        help="Folder to save PNG charts (default: results/charts)",
    )
    parser.add_argument(
        "--completed-only",
        action="store_true",
        help="Exclude attempts that ended early due to coolant overheating.",
    )
    parser.add_argument(
        "--no-show",
        action="store_true",
        help="Save PNG files without opening interactive plot windows.",
    )
    args = parser.parse_args()

    csv_path = Path(args.csv_file)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    grouped = load_csv_rows(csv_path, completed_only=args.completed_only)
    if not grouped["ar_overlay"] and not grouped["written_manual"]:
        print("No valid 'ar_overlay' or 'written_manual' rows found in the CSV.")
        return

    print_summary_table(grouped)
    plot_core_metrics(grouped, output_dir / "mode_comparison.png")
    plot_error_breakdown(grouped, output_dir / "error_breakdown.png")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()