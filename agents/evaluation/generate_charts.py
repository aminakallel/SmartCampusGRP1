import matplotlib.pyplot as plt
import numpy as np

# Configuration visuelle : fond blanc, texte noir, Open Sans
plt.rcParams["font.sans-serif"] = "Open Sans"
plt.rcParams["axes.edgecolor"] = "#333333"
plt.rcParams["axes.linewidth"] = 0.8

models = ["qwen2.5:0.5b\n(397 Mo)", "llama3.2:1b\n(1.3 Go)", "qwen2.5:1.5b\n(986 Mo)"]

# ⚠️ REMPLACE CES VALEURS PAR TES VRAIES MESURES ISSUES DES FICHIERS JSON
scores_fr = [3.2, 4.1, 4.4]          # Note /5 en Français
scores_tn_arabizi = [2.1, 2.8, 3.9]  # Note /5 en Tunisien & Arabizi
scores_exactitude = [2.8, 3.6, 4.2]  # Note /5 en Exactitude IIT/ISB
latences_sec = [1.1, 1.8, 2.3]       # avg_latency_ms / 1000

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5), dpi=300)
fig.patch.set_facecolor("white")

# Graphique 1 : Qualité par critère
x = np.arange(len(models))
width = 0.25

rects1 = ax1.bar(x - width, scores_fr, width, label="Français (/5)", color="#2B5B84")
rects2 = ax1.bar(x, scores_tn_arabizi, width, label="Tunisien & Arabizi (/5)", color="#E07A5F")
rects3 = ax1.bar(x + width, scores_exactitude, width, label="Exactitude IIT/ISB (/5)", color="#3D8B74")

ax1.set_title("Qualité des réponses par langue et exactitude", fontsize=12, fontweight="bold", color="black", pad=12)
ax1.set_xticks(x)
ax1.set_xticklabels(models, color="black", fontsize=10)
ax1.set_ylim(0, 5.5)
ax1.set_ylabel("Score moyen (/5)", color="black")
ax1.legend(frameon=False, fontsize=9)
ax1.grid(axis="y", linestyle="--", alpha=0.3)
ax1.spines["top"].set_visible(False)
ax1.spines["right"].set_visible(False)

# Graphique 2 : Latence moyenne en local (CPU)
bars = ax2.bar(models, latences_sec, width=0.45, color=["#6C8EAD", "#6C8EAD", "#1E4D7B"])
ax2.set_title("Temps de réponse moyen en local (Ollama)", fontsize=12, fontweight="bold", color="black", pad=12)
ax2.set_ylabel("Latence moyenne (secondes)", color="black")
ax2.set_xticklabels(models, color="black", fontsize=10)
ax2.grid(axis="y", linestyle="--", alpha=0.3)
ax2.spines["top"].set_visible(False)
ax2.spines["right"].set_visible(False)

for bar in bars:
    h = bar.get_height()
    ax2.annotate(f"{h:.2f} s", xy=(bar.get_x() + bar.get_width() / 2, h),
                 xytext=(0, 4), textcoords="offset points", ha="center", color="black", fontweight="bold")

plt.tight_layout()
plt.savefig("docs/images/SA-33_graphiques_comparaison.png", facecolor="white")
print("Graphique généré : docs/images/SA-33_graphiques_comparaison.png")