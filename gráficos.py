import glob
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SLA = 1e-3
OUT = "/mnt/user-data/outputs"

# ---------- (b): atraso URLLC por fração de eMBB ----------
raw = pd.concat([pd.read_csv(f) for f in glob.glob("raw_B_*.csv")], ignore_index=True)
fracs = sorted(raw["param"].unique())
data = [raw.loc[raw["param"] == f, "delay_s"].values for f in fracs]

print("== Experimento B: atraso URLLC (s) ==")
for f, d in zip(fracs, data):
    print(f"eMBB {int(round(f*100)):>2d}%  n={len(d):>6d}  media={d.mean():.3e}  p99={pd.Series(d).quantile(0.99):.3e}  max={d.max():.3e}")

fig, ax = plt.subplots(figsize=(7, 5))
ax.boxplot(data, showfliers=False)
ax.set_xticks(range(1, len(fracs) + 1))
ax.set_xticklabels([f"{int(round(f*100))}% eMBB" for f in fracs])
ax.set_yscale("log")
ax.axhline(SLA, color="r", linestyle="--", label="SLA 1 ms")
ax.set_ylabel("Atraso URLLC (s)")
ax.set_xlabel("Fração de tráfego eMBB na RU")
ax.set_title("Experimento B: atraso dos pacotes URLLC")
ax.legend(); ax.grid(True, which="both", alpha=0.3)
fig.tight_layout(); fig.savefig(f"{OUT}/grafico_b.png", dpi=150)

# ---------- (c): atraso máximo URLLC por número de UEs ----------
sumC = pd.concat([pd.read_csv(f) for f in glob.glob("resumo_C_*.csv")], ignore_index=True)
urllc = sumC[sumC["type"] > 0].copy()
urllc["ues_total"] = urllc["param"]  # param = 4 * uesPerRu
perRun = urllc.groupby(["ues_total", "run"])["max"].max().reset_index()
stat = perRun.groupby("ues_total")["max"].agg(["mean", "min", "max"])

print("\n== Experimento C: atraso máximo URLLC (s) ==")
print(stat.to_string())
print("perda total (%):", round(100 * (1 - sumC["recv"].sum() / sumC["sent"].sum()), 4))

fig, ax = plt.subplots(figsize=(7, 5))
ax.plot(stat.index, stat["mean"], "o-", label="RR (ns-3), média de 2 rodadas")
ax.fill_between(stat.index, stat["min"], stat["max"], alpha=0.3)
ax.axhline(SLA, color="r", linestyle="--", label="SLA 1 ms")
ax.set_xlabel("UEs (#)")
ax.set_ylabel("Atraso máximo URLLC (s)")
ax.set_title("Experimento C: atraso máximo com o número de UEs")
ax.set_xticks(list(stat.index))
ax.set_yscale("log")
ax.legend(); ax.grid(True, which="both", alpha=0.3)
fig.tight_layout(); fig.savefig(f"{OUT}/grafico_c.png", dpi=150)
print("\nGráficos salvos em", OUT)
