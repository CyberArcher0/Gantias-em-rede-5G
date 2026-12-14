#!/usr/bin/env python3
"""
DNC (Round Robin, concatenação pay-bursts-only-once) e SNC (equações de W e B de
Adamuz-Hinojosa et al.) para a topologia do ns-3 (TopoRR).

Topologia: v1..v4 = RUs, v5/v6 = DUs, v7..v9 = TNs (anel), v10 = CU.
Sentido: downlink CU (v10) -> RU, pelo caminho de menor número de saltos.
Cada RU tem 1 eMBB + 4 URLLC.

Marcações:
  [do .cc]    valor extraído do código ns-3
  [Tabela II] valor extraído da Tabela II do artigo SNC
  [PREMISSA]  escolha minha, ajustável
"""
import csv
import math
import os
from collections import deque

import numpy as np

# =============================================================================
# 1. Parâmetros
# =============================================================================
MU = 1                       # numerologia                        [PREMISSA: 1]
T_SLOT = 1e-3 / 2 ** MU      # duração do slot (s)                -> 0,5 ms
OVERHEAD_B = 30              # UDP 8 + IP 20 + PPP 2 (bytes)      [do .cc]
T_PROP = 1e-6                # propagação por enlace (s)          [do .cc]
T_PROC = 50e-6               # processamento por nó (s)           [PREMISSA; use 0 para comparar com ns-3]
EMBB_FRAC = 0.2              # fração eMBB da RU (experimento B)  [do .cc]
EPS = 1e-3                   # probabilidade de violação ε'       [Tabela II: 0,1 %]
DELTA = 0.1                  # δ, em bits                         [PREMISSA: 0,1 ou 0,01]
SIM_CSV = "resumo.csv"       # saída do ns-3 para comparação
OUT_CSV = "resultado_calculo.csv"

CU = "v10"
RUS = ["v1", "v2", "v3", "v4"]
LINKS = [  # (a, b, capacidade em bit/s)  [do .cc]
    ("v1", "v5", 1.2e9), ("v2", "v5", 1.2e9),
    ("v3", "v6", 1.2e9), ("v4", "v6", 1.2e9),
    ("v5", "v7", 10e9),  ("v6", "v8", 10e9),
    ("v7", "v8", 20e9),  ("v7", "v9", 20e9), ("v8", "v9", 20e9),
    ("v9", "v10", 20e9),
]
RU_CAP = 1.2e9
SIZE_B = {0: 1400, 1: 64, 2: 128, 3: 256, 4: 512}     # eMBB, URLLC1..4 [do .cc]
RATE_BPS = {1: 2e6, 2: 1e6, 3: 1e6, 4: 0.5e6}         # URLLC [do .cc]

# Tabela II: eficiência espectral e PMF (μ = 1 usado no cálculo)
SE = np.array([0.152, 0.377, 0.877, 1.476, 1.914, 2.406, 2.731, 3.322,
               3.902, 4.523, 5.115, 5.554, 6.226, 6.907, 7.406])
PI_SE = np.array([0.0007, 0.0006, 0.0036, 0.0141, 0.0844, 0.1599, 0.2208, 0.1118,
                  0.0816, 0.0752, 0.0776, 0.0716, 0.0414, 0.0300, 0.0267])

# Grade de busca de θ (1/bit)                                  [PREMISSA]
THETA = np.logspace(-9, 0, 900)


# =============================================================================
# 2. Utilitários
# =============================================================================
def lse(x):
    """log(sum(exp(x))) estável numericamente."""
    x = np.asarray(x, dtype=float)
    m = x.max()
    return float(m + np.log(np.exp(x - m).sum()))


def fmt_ms(x):
    return "inf" if not math.isfinite(x) else f"{x * 1e3:.4f}"


# =============================================================================
# 3. Grafo, caminhos e fluxos
# =============================================================================
def build_graph():
    cap, adj = {}, {}
    for a, b, c in LINKS:
        cap[(a, b)] = c
        cap[(b, a)] = c
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    return cap, adj


def shortest_path(adj, src, dst):
    """Caminho de menor número de saltos (BFS)."""
    prev = {src: None}
    q = deque([src])
    while q:
        u = q.popleft()
        if u == dst:
            break
        for w in adj[u]:
            if w not in prev:
                prev[w] = u
                q.append(w)
    path, n = [], dst
    while n is not None:
        path.append(n)
        n = prev[n]
    return path[::-1]


def build_flows(adj):
    flows = []
    for ru in RUS:
        path = shortest_path(adj, CU, ru)           # menor caminho, como pedido
        links = list(zip(path[:-1], path[1:]))
        for typ in range(5):                         # 0 = eMBB, 1..4 = URLLC
            rate = EMBB_FRAC * RU_CAP if typ == 0 else RATE_BPS[typ]
            pps = rate / (SIZE_B[typ] * 8)           # pacotes/s, como o .cc
            L = (SIZE_B[typ] + OVERHEAD_B) * 8       # bits no fio
            flows.append({"ru": ru, "typ": typ, "pps": pps, "L": L,
                          "r": pps * L, "links": links})
    return flows


def link_flow_map(flows):
    m = {}
    for i, f in enumerate(flows):
        for l in f["links"]:
            m.setdefault(l, []).append(i)
    return m


# =============================================================================
# 4. DNC: servidor RR como rate-latency, concatenação pay-bursts-only-once
# =============================================================================
def dnc_flow(i, flows, lf, cap):
    """
    Por enlace l, com RR por pacote e fluxos backlogged no pior caso:
      R_f,l = C_l * L_f / Σ_g L_g      (taxa garantida)
      T_f,l = Σ_g L_g / C_l + T_PROC + T_PROP   (uma rodada RR)
    Arrival: token bucket com b = L_f (um pacote) e r = r_f.
    Concatenação: T = Σ T_l, R = min R_l, d = T + b / R.
    """
    f = flows[i]
    T_tot, R_min = 0.0, math.inf
    for l in f["links"]:
        ids = lf[l]
        sum_L = sum(flows[j]["L"] for j in ids)
        sum_r = sum(flows[j]["r"] for j in ids)
        if sum_r >= cap[l]:
            return math.inf                          # enlace saturado
        R = cap[l] * f["L"] / sum_L
        if f["r"] >= R:
            return math.inf                          # taxa > serviço garantido
        T_tot += sum_L / cap[l] + T_PROC + T_PROP
        R_min = min(R_min, R)
    return T_tot + f["L"] / R_min


# =============================================================================
# 5. SNC: equações de W e B da imagem (t_slot = 1, tempo em slots)
# =============================================================================
def snc_W_B(theta, lam, lens, pl, pu, cvals, pq, eps, delta=DELTA):
    """
    Equações (imagem 3), com tempo em slots (t_slot = 1):
      W = 2 [ln(ε/2) + ln(1 - e^{-θδ})] / (ln Σ_q e^{-θ c_q} p_q + δθ)
      B = (1/θ) [ln(ε/2) + ln(1 - e^{-θδ})] *
          [ (λ (Σ_u [Σ_l e^{θl} p_l]^u p_u - 1) + δθ) / (ln Σ_q e^{-θ c_q} p_q + δθ) - 1 ]
    lam   : batches por slot
    lens  : tamanhos L (bits)            pl : p_{m,l}
    pu    : p_{i,m,u}                    cvals : c_q (bits/slot)   pq : p_q
    """
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        log_m = lse(np.log(pl) + theta * lens)                 # ln Σ_l e^{θl} p_l
        us = np.arange(1, len(pu) + 1)
        S_log = lse(us * log_m + np.log(pu))                   # ln Σ_u [..]^u p_u
        S = math.exp(S_log) if S_log < 700 else math.inf
        den = lse(np.log(pq) - theta * cvals) + delta * theta  # ln Σ_q e^{-θc}p + δθ
        if not den < 0:
            return math.inf, math.inf
        lnA = math.log(eps / 2) + math.log(1 - math.exp(-theta * delta))
        W = 2 * lnA / den
        B = (1 / theta) * lnA * ((lam * (S - 1) + delta * theta) / den - 1)
    return W, B


def snc_best(lam, lens, pl, pu, cvals, pq, eps):
    """Escolhe θ que minimiza W, com B > 0 e W finito. Retorna (W_slots, θ, B_bits)."""
    best = (math.inf, None, math.inf)
    for th in THETA:
        W, B = snc_W_B(th, lam, lens, pl, pu, cvals, pq, eps)
        if math.isfinite(W) and math.isfinite(B) and B > 0 and W < best[0]:
            best = (W, th, B)
    return best


def snc_flow(i, flows, lf, cap, eps_total):
    """
    Serviço por enlace = taxa garantida do RR (mesma do DNC), deterministica:
    c = R * t_slot, p_q = [1]. Como o SNC é por enlace, somamos os W de cada
    salto, distribuindo a violação: ε_h = ε / H (união).
    """
    f = flows[i]
    H = len(f["links"])
    eps_h = eps_total / H
    W_tot = 0.0
    for l in f["links"]:
        ids = lf[l]
        sum_L = sum(flows[j]["L"] for j in ids)
        R = cap[l] * f["L"] / sum_L
        if f["r"] >= R:
            return math.inf
        c = R * T_SLOT
        lam = f["pps"] * T_SLOT
        W_slots, _, _ = snc_best(
            lam,
            np.array([f["L"]], dtype=float),
            np.array([1.0]),
            np.array([1.0]),                 # |U| = 1 UE por slice e célula
            np.array([c]),
            np.array([1.0]),
            eps_h,
        )
        if not math.isfinite(W_slots):
            return math.inf
        W_tot += W_slots * T_SLOT
    return W_tot


# =============================================================================
# 6. Validação com a Tabela II (configuração padrão do artigo)
# =============================================================================
def validacao_tabela2():
    RB = 10                                     # default da Tabela II
    bw = RB * 180e3                             # 12 subportadoras × 15 kHz
    cvals = SE * bw * T_SLOT                    # c_q = SE · BW · t_slot
    lens = np.array([256, 512, 1024, 2048], dtype=float)
    pl = np.full(4, 0.25)                       # tamanhos equiprováveis
    nU = 5                                      # 5 UEs na célula
    pu = np.full(nU, 1 / nU)                    # equiprovável
    lam = 3400 * T_SLOT                         # 3400 batches/s (default)
    W_slots, th, B = snc_best(lam, lens, pl, pu, cvals, PI_SE, EPS)
    return W_slots * T_SLOT, th, B


# =============================================================================
# 7. Comparação com a simulação ns-3 (opcional)
# =============================================================================
def carrega_sim():
    if not os.path.exists(SIM_CSV):
        return {}
    acc = {}
    with open(SIM_CSV) as fh:
        for row in csv.DictReader(fh):
            if abs(float(row["param"]) - EMBB_FRAC) > 1e-9:
                continue
            key = (int(row["ru"]), int(row["type"]))
            acc.setdefault(key, []).append((float(row["p99"]), float(row["max"])))
    return {k: (np.mean([a for a, _ in v]), np.max([b for _, b in v]))
            for k, v in acc.items()}


# =============================================================================
# 8. Main
# =============================================================================
def main():
    cap, adj = build_graph()
    flows = build_flows(adj)
    lf = link_flow_map(flows)
    sim = carrega_sim()

    print(f"μ={MU}, slot={T_SLOT*1e3:.2f} ms, ε={EPS}, δ={DELTA}, "
          f"T_PROC={T_PROC*1e6:.0f} µs, eMBB={EMBB_FRAC:.0%}")

    print("\nUtilização por enlace (direção CU -> RU):")
    for l, ids in lf.items():
        rho = sum(flows[j]["r"] for j in ids) / cap[l]
        print(f"  {l[0]}->{l[1]}: {len(ids)} fluxos, ρ = {rho:.3f}")

    print("\nAtraso fim a fim por fluxo (ms):")
    print(f"{'RU':>4} {'tipo':>5} {'DNC':>12} {'SNC':>12} {'sim p99':>10} {'sim max':>10}")
    rows = []
    for i, f in enumerate(flows):
        d_dnc = dnc_flow(i, flows, lf, cap)
        d_snc = snc_flow(i, flows, lf, cap, EPS)
        idx = RUS.index(f["ru"])
        s99, smax = sim.get((idx, f["typ"]), (math.nan, math.nan))
        tipo = "eMBB" if f["typ"] == 0 else f"URLLC{f['typ']}"
        print(f"{f['ru']:>4} {tipo:>5} {fmt_ms(d_dnc):>12} {fmt_ms(d_snc):>12} "
              f"{s99*1e3 if s99==s99 else math.nan:>10.4f} "
              f"{smax*1e3 if smax==smax else math.nan:>10.4f}")
        rows.append([f["ru"], tipo, fmt_ms(d_dnc), fmt_ms(d_snc),
                     s99 * 1e3, smax * 1e3])

    with open(OUT_CSV, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["ru", "tipo", "dnc_ms", "snc_ms", "sim_p99_ms", "sim_max_ms"])
        w.writerows(rows)
    print(f"\nResultados gravados em {OUT_CSV}")

    W_val, th, B = validacao_tabela2()
    print(f"\nValidação (Tabela II, μ={MU}, 10 RBs, λ=3400 batches/s, |U|=5):")
    print(f"  W = {W_val*1e3:.4f} ms  (W_th = 5 ms),  θ* = {th:.3e},  B = {B:.1f} bits")


if __name__ == "__main__":
    main()
