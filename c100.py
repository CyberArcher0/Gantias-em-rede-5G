import glob
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SLA = 1e-3  # 1 ms

rows = []
for f in glob.glob("resumo_C100_*_1.csv"):
    d = pd.read_csv(f)
    urllc = d[d["type"] > 0]
    embb = d[d["type"] == 0]
    rows.append({
        "ues": int(d["param"].iloc[0]),                 # total de UEs = 4 x uesPerRu
        "urllc_max": urllc["max"].max(),
        "urllc_mean": urllc["mean"].mean(),
        "embb_max": embb["max"].max(),
        "loss": 100 * (1 - d["recv"].sum() / d["sent"].sum()),
    })

s = pd.DataFrame(rows).sort_values("ues")
print(s.to_string(index=False))

sat = s[s["loss"] > 0]
fig, ax = plt.subplots(figsize=(8, 5.5))
ax.plot(s["ues"], s["urllc_max"], "o-", color="C0", label="URLLC: máximo")
ax.plot(s["ues"], s["embb_max"], "s--", color="C2", ms=4, label="eMBB: máximo")
ax.plot(s["ues"], s["urllc_mean"], ".:", color="C0", alpha=0.6, label="URLLC: média")
if len(sat):
    ax.axvspan(sat["ues"].min(), s["ues"].max(), color="orange", alpha=0.12,
               label="perda > 0 (saturação)")
ax.axhline(SLA, color="r", ls="--", label="SLA 1 ms")
ax.set_yscale("log")
ax.set_xlabel("UEs (#)")
ax.set_ylabel("Maximum delay (s)")
ax.set_title("Experimento C: atraso máximo com o número de UEs (Poisson, 40 Mb/s por UE)")
ax.set_xlim(0, 290)
ax.legend(fontsize=8)
ax.grid(True, which="both", alpha=0.3)
fig.tight_layout()
fig.savefig("grafico_C100_max_delay.png", dpi=150)
