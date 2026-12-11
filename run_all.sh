#!/bin/bash
set -e
cd ~/ns-3.47
./ns3 build topo-rr

# Experimento B: varia a fração de eMBB, URLLC fixos
for f in 0.2 0.4 0.6 0.8; do
  for r in $(seq 1 1); do
    ./ns3 run "topo-rr --exp=B --embbFrac=$f --run=$r --out=resumo_B_${f}_${r}.csv --raw=raw_B_${f}_${r}.csv" --no-build
  done
done

# Experimento C: varia o número de UEs (total = 4 x uesPerRu)
for u in $(seq 1 3); do
  for r in $(seq 1 2); do
    ./ns3 run "topo-rr --exp=C --uesPerRu=$u --run=$r --out=resumo_C_${u}_${r}.csv" --no-build
  done
done

echo "Simulações concluídas."
