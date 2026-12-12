import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SLA = 1e-3  # 1 ms

files = [
    ("raw_B_0_20_1.csv", "20%"),
    ("raw_B_0_80_1_1.csv", "28%"),
    ("raw_B_0_80_1_283274.csv", "80%"),
    ("raw_B_0_95_1.csv", "95%"),
]

data = [pd.read_csv(f)["delay_s"].values for f, _ in files]
labels = [f"{lab}\n(Poisson)" for _, lab in files]

fig, ax = plt.subplots(figsize=(8, 5))
bp = ax.boxplot(data, showfliers=False, patch_artist=True)
for patch in bp["boxes"]:
    patch.set_facecolor("C1")
    patch.set_alpha(0.5)

ax.set_xticks(range(1, len(files) + 1))
ax.set_xticklabels(labels)
ax.axhline(SLA, color="r", ls="--", label="SLA 1 ms")
ax.set_yscale("log")
ax.set_ylabel("Atraso URLLC (s)")
ax.set_xlabel("Carga de eMBB na RU")
ax.set_title("Atraso URLLC por carga de eMBB (chegadas de Poisson)")
ax.legend()
ax.grid(True, which="both", alpha=0.3, axis="y")
fig.tight_layout()
fig.savefig("boxplot_urllc_poisson_20_28_80_95.png", dpi=150)
