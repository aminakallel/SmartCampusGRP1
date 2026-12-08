"""Génération automatique des graphiques comparatifs SA-33 à partir des résultats Ollama."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

RESULTS_DIR = Path(__file__).resolve().parent / "results_ollama"
OUTPUT_PATH = Path(__file__).resolve().parents[2] / "docs" / "images" / "SA-33_graphiques_comparaison.png"

MODEL_SPECS = [
    ("results_qwen2_5_0_5b.json", "qwen2.5:0.5b\n(397 Mo)"),
    ("results_llama3_2_1b.json", "llama3.2:1b\n(1.3 Go)"),
    ("results_qwen2_5_1_5b.json", "qwen2.5:1.5b\n(986 Mo — retenu)"),
]


def load_benchmark_stats() -> list[dict]:
    """Charge les métriques exactes depuis les fichiers JSON générés par run_ollama_benchmark.py."""
    stats: list[dict] = []
    for filename, label in MODEL_SPECS:
        data = json.loads((RESULTS_DIR / filename).read_text(encoding="utf-8"))
        by_lang: dict[str, list[float]] = {}
        for scenario in data["results"]:
            lang = scenario["language"]
            for turn in scenario["turns"]:
                by_lang.setdefault(lang, []).append(turn["latency_ms"] / 1000.0)
        stats.append(
            {
                "label": label,
                "model": data["model"],
                "avg_latency_s": data["avg_latency_ms"] / 1000.0,
                "avg_tps": data["avg_tokens_per_sec"],
                "lang_avg_s": {lang: sum(vals) / len(vals) for lang, vals in by_lang.items()},
            }
        )
    return stats


def generate_comparison_chart() -> Path:
    """Produit le graphique comparatif PNG dans docs/images/SA-33_graphiques_comparaison.png."""
    stats = load_benchmark_stats()
    labels = [s["label"] for s in stats]

    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Open Sans", "Arial"]
    plt.rcParams["axes.edgecolor"] = "#333333"
    plt.rcParams["axes.linewidth"] = 0.8

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.2), dpi=300)
    fig.patch.set_facecolor("white")

    # Graphique 1 : Latence moyenne par langue (secondes)
    x = np.arange(len(labels))
    width = 0.25
    fr_vals = [s["lang_avg_s"].get("fr", 0.0) for s in stats]
    arabizi_vals = [s["lang_avg_s"].get("arabizi", 0.0) for s in stats]
    tunisien_vals = [s["lang_avg_s"].get("tunisien", 0.0) for s in stats]

    b1 = ax1.bar(x - width, fr_vals, width, label="Français", color="#2B5B84")
    b2 = ax1.bar(x, arabizi_vals, width, label="Arabizi", color="#E07A5F")
    b3 = ax1.bar(x + width, tunisien_vals, width, label="Tunisien (Arabe)", color="#3D8B74")

    ax1.set_title("Latence moyenne par langue (22 scénarios SA-32)", fontsize=11, fontweight="bold", color="black", pad=12)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, color="black", fontsize=9)
    ax1.set_ylabel("Latence moyenne (secondes)", color="black")
    ax1.set_ylim(0, max(fr_vals + arabizi_vals + tunisien_vals) * 1.2)
    ax1.legend(frameon=False, fontsize=9)
    ax1.grid(axis="y", linestyle="--", alpha=0.3)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    for group in (b1, b2, b3):
        for bar in group:
            h = bar.get_height()
            ax1.annotate(
                f"{h:.1f}s",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                fontsize=7.5,
                color="black",
            )

    # Graphique 2 : Latence globale vs Vitesse de génération (tokens/sec)
    avg_lat = [s["avg_latency_s"] for s in stats]
    avg_tps = [s["avg_tps"] for s in stats]
    bar_colors = ["#8AA7C2", "#A3B1C6", "#1E4D7B"]

    bars = ax2.bar(x, avg_lat, width=0.45, color=bar_colors, label="Latence moyenne (s)")
    ax2.set_title("Latence globale et débit moyen en local (Ollama)", fontsize=11, fontweight="bold", color="black", pad=12)
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, color="black", fontsize=9)
    ax2.set_ylabel("Latence moyenne (secondes)", color="black")
    ax2.set_ylim(0, max(avg_lat) * 1.25)
    ax2.grid(axis="y", linestyle="--", alpha=0.3)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    for bar, tps in zip(bars, avg_tps):
        h = bar.get_height()
        ax2.annotate(
            f"{h:.2f} s\n({tps:.1f} tok/s)",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            fontsize=8.5,
            fontweight="bold",
            color="black",
        )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(OUTPUT_PATH, facecolor="white")
    plt.close(fig)
    return OUTPUT_PATH


if __name__ == "__main__":
    out = generate_comparison_chart()
    print(f"Graphique généré : {out}")
