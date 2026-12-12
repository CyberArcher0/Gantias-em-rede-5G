# Gantias-em-rede-5G
Experimentos para demonstrar características de operação da rede 5G em cenários controlados.

Para gerar os gráficos basta apenas run gráficos.py na mesma pastas que os .csv's gerados pelo rr.cc.

Experimento 1
~/ns-3.47$ ./ns3 run "topo-rr --exp=B --embbFrac=0.8 --embbPoisson=0.5 --simTime=1 --run=1 --out=resumo
_B_0.80_1.csv --raw=raw_B_0.80_1.csv" --no-build


Experimento 2
cd ~/ns-3.47
{
  for u in 1 2 3 4 5 6 8 10 12 15 18 20 22 25; do
    for r in 1 2 3; do
      echo "--exp=C --uesPerRu=$u --embbPerUeMbps=40 --embbPoisson=1 --simTime=3 --run=$r --out=resumo_C100_${u}_${r}.csv"
    done
  done
} | xargs -P 3 -I{} ./ns3 run "topo-rr {}" --no-build 2>&1 | tee log_C100.txt


Powered by Antrophic :> S2 <:
