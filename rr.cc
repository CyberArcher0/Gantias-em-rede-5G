#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/internet-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/traffic-control-module.h"
#include <cmath>
#include <algorithm>
#include <cstdint>
#include <fstream>
#include <map>
#include <vector>

using namespace ns3;

NS_LOG_COMPONENT_DEFINE("TopoRR");

// ---------------------------------------------------------------------------
// Cabeçalho de prova: instante de envio (ns) e ID do fluxo (porta UDP)
// ---------------------------------------------------------------------------
class ProbeHeader : public Header
{
  public:
    static TypeId GetTypeId()
    {
        static TypeId tid = TypeId("ns3::ProbeHeader")
                                .SetParent<Header>()
                                .SetGroupName("TopoRR")
                                .AddConstructor<ProbeHeader>();
        return tid;
    }
    TypeId GetInstanceTypeId() const override { return GetTypeId(); }
    uint32_t GetSerializedSize() const override { return 12; }
    void Serialize(Buffer::Iterator i) const override
    {
        i.WriteU64(m_tsNs);
        i.WriteU32(m_flow);
    }
    uint32_t Deserialize(Buffer::Iterator i) override
    {
        m_tsNs = i.ReadU64();
        m_flow = i.ReadU32();
        return 12;
    }
    void Print(std::ostream& os) const override { os << "flow=" << m_flow; }

    uint64_t m_tsNs{0};
    uint32_t m_flow{0};
};

// ---------------------------------------------------------------------------
// Metadados e registros
// ---------------------------------------------------------------------------
struct FlowMeta
{
    uint32_t ru;
    uint32_t ue;
    uint32_t type; // 0 = eMBB, 1..4 = URLLC
};

struct Rec
{
    uint32_t ru;
    uint32_t ue;
    uint32_t type;
    uint32_t port;
    double d; // atraso em segundos
};

static std::map<uint32_t, FlowMeta> g_meta; // porta -> metadados
static std::map<uint32_t, uint64_t> g_sent; // porta -> pacotes enviados (após warm-up)
static std::map<uint32_t, uint64_t> g_recv; // porta -> pacotes recebidos (após warm-up)
static std::vector<Rec> g_recs;
static double g_warmup = 0.5; // s; descarta o transitório inicial

// ---------------------------------------------------------------------------
// Recepção
// ---------------------------------------------------------------------------
void OnRecv(Ptr<Socket> s)
{
    Ptr<Packet> p;
    while ((p = s->Recv()))
    {
        ProbeHeader h;
        p->RemoveHeader(h);
        if (h.m_tsNs < static_cast<uint64_t>(g_warmup * 1e9))
        {
            continue;
        }
        auto it = g_meta.find(h.m_flow);
        if (it == g_meta.end())
        {
            continue;
        }
        g_recv[h.m_flow]++;
        int64_t now = Simulator::Now().GetNanoSeconds();
        double d = (now - static_cast<int64_t>(h.m_tsNs)) * 1e-9;
        g_recs.push_back({it->second.ru, it->second.ue, it->second.type, h.m_flow, d});
    }
}

// ---------------------------------------------------------------------------
// Envio CBR com reagendamento
// ---------------------------------------------------------------------------
static std::map<uint32_t, bool> g_poi;     // porta -> chegadas Poisson?
static Ptr<UniformRandomVariable> g_u;     // criada em main
void SendPkt(Ptr<Socket> s, uint32_t flow, uint32_t size, Time interval, Time stop)
{
    if (Simulator::Now() >= stop)
    {
        return;
    }
    ProbeHeader h;
    h.m_tsNs = Simulator::Now().GetNanoSeconds();
    h.m_flow = flow;
    Ptr<Packet> p = Create<Packet>(size - h.GetSerializedSize());
    p->AddHeader(h);
    if (Simulator::Now().GetSeconds() >= g_warmup)
    {
        g_sent[flow]++;
    }
    s->Send(p);
    Time next = interval;
if (g_poi[flow])
{
    // Exponencial com média = interval: -mean * ln(U)
    double u = g_u->GetValue(); // [0,1)
    next = Seconds(-std::log(1.0 - u) * interval.GetSeconds());
}
Simulator::Schedule(next, &SendPkt, s, flow, size, interval, stop);
}

// ---------------------------------------------------------------------------
// Percentil (reordena o vetor; chamar só depois de calcular média e máximo)
// ---------------------------------------------------------------------------
static double Pct(std::vector<double>& v, double q)
{
    size_t i = std::min(v.size() - 1, static_cast<size_t>(q * v.size()));
    std::nth_element(v.begin(), v.begin() + i, v.end());
    return v[i];
}

// ---------------------------------------------------------------------------
int main(int argc, char* argv[])
{
    std::string exp = "B";        // "B": varia fração eMBB; "C": varia número de UEs
    double embbFrac = 0.2;        // exp B: fração da capacidade da RU
    uint32_t uesPerRu = 1;        // exp C: UEs por RU (total = 4 * uesPerRu)
    uint32_t run = 1;             // rodada (seed)
    double simTime = 5.0;         // s
    double embbPerUeMbps = 60.0;  // exp C: taxa eMBB por UE
    std::string out = "resumo.csv";
    std::string raw = "";         // se vazio, não grava atrasos individuais

    bool embbPoisson = false;   // declarar antes do CommandLine

CommandLine cmd(__FILE__);
cmd.AddValue("exp", "B ou C", exp);
cmd.AddValue("embbFrac", "fração eMBB (exp B)", embbFrac);
cmd.AddValue("uesPerRu", "UEs por RU (exp C)", uesPerRu);
cmd.AddValue("run", "rodada (seed)", run);
cmd.AddValue("simTime", "tempo de simulação (s)", simTime);
cmd.AddValue("embbPerUeMbps", "taxa eMBB por UE em Mb/s (exp C)", embbPerUeMbps);
cmd.AddValue("out", "CSV de resumo por fluxo", out);
cmd.AddValue("raw", "CSV com atrasos URLLC individuais (opcional)", raw);
cmd.AddValue("embbPoisson", "eMBB com chegadas de Poisson (1 ou 0)", embbPoisson);
cmd.Parse(argc, argv);

    if (exp == "B")
    {
        uesPerRu = 1;
    }

    RngSeedManager::SetSeed(1);
    RngSeedManager::SetRun(run);
    
    cmd.AddValue("embbPoisson", "eMBB com chegadas de Poisson (true/false)", embbPoisson);
    // ...
    g_u = CreateObject<UniformRandomVariable>();

    

    // -----------------------------------------------------------------------
    // Topologia: v1..v4 = RUs, v5..v6 = DUs, v7..v9 = TNs, v10 = CU
    // Índices de nó: 0..9 correspondem a v1..v10
    // -----------------------------------------------------------------------
    NodeContainer nodes;
    nodes.Create(10);
    InternetStackHelper internet;
    internet.Install(nodes);

    struct Edge
    {
        uint32_t a, b;
        double cap; // bit/s
    };
    std::vector<Edge> edges = {
        {0, 4, 1.2e9}, {1, 4, 1.2e9},               // v1-v5, v2-v5
        {2, 5, 1.2e9}, {3, 5, 1.2e9},               // v3-v6, v4-v6
        {4, 6, 10e9},  {5, 7, 10e9},                // v5-v7, v6-v8
        {6, 7, 20e9},  {6, 8, 20e9}, {7, 8, 20e9},  // anel v7-v8-v9
        {8, 9, 20e9}                                // v9-v10
    };

    // Round Robin entre fluxos (DRR por fluxo) com CoDel efetivamente desligado
    TrafficControlHelper tch;
tch.SetRootQueueDisc("ns3::FqCoDelQueueDisc",
                     "MaxSize", QueueSizeValue(QueueSize(QueueSizeUnit::PACKETS, 100000)),
                     "Flows", UintegerValue(65536));

    Ipv4AddressHelper addr;
    addr.SetBase("10.0.0.0", "255.255.255.252");
    std::vector<Ipv4Address> ruAddr(4);

    for (uint32_t i = 0; i < edges.size(); i++)
    {
        PointToPointHelper p2p;
        p2p.SetDeviceAttribute("DataRate", DataRateValue(DataRate(edges[i].cap)));
        p2p.SetChannelAttribute("Delay", StringValue("1us"));
        NetDeviceContainer dev = p2p.Install(nodes.Get(edges[i].a), nodes.Get(edges[i].b));
        tch.Install(dev);
        Ipv4InterfaceContainer ifc = addr.Assign(dev);
        if (edges[i].a < 4)
        {
            ruAddr[edges[i].a] = ifc.GetAddress(0);
        }
        if (edges[i].b < 4)
        {
            ruAddr[edges[i].b] = ifc.GetAddress(1);
        }
        addr.NewNetwork();
    }
    Ipv4GlobalRoutingHelper::PopulateRoutingTables();

    // -----------------------------------------------------------------------
    // Fluxos: por UE, 1 eMBB (k=0) + 4 URLLC com características diferentes
    // -----------------------------------------------------------------------
    const uint32_t urllcSize[4] = {64, 128, 256, 512};   // bytes
    const double urllcRate[4] = {2e6, 1e6, 1e6, 0.5e6};  // bit/s
    const uint32_t embbSize = 1400;                       // bytes

    Ptr<UniformRandomVariable> rv = CreateObject<UniformRandomVariable>();
    Ptr<Node> cu = nodes.Get(9);
    uint32_t portCounter = 5000;

    for (uint32_t ru = 0; ru < 4; ru++)
    {
        for (uint32_t ue = 0; ue < uesPerRu; ue++)
        {
            for (uint32_t k = 0; k < 5; k++)
            {
                uint32_t p = portCounter++;
                g_meta[p] = FlowMeta{ru, ue, k};
		g_poi[p] = (k == 0 && embbPoisson);

                Ptr<Socket> rx = Socket::CreateSocket(nodes.Get(ru), UdpSocketFactory::GetTypeId());
                rx->Bind(InetSocketAddress(Ipv4Address::GetAny(), p));
                rx->SetRecvCallback(MakeCallback(&OnRecv));

                Ptr<Socket> tx = Socket::CreateSocket(cu, UdpSocketFactory::GetTypeId());
                tx->Connect(InetSocketAddress(ruAddr[ru], p));

                uint32_t size;
                double rate;
                if (k == 0)
                {
                    size = embbSize;
                    rate = (exp == "B") ? embbFrac * 1.2e9 : embbPerUeMbps * 1e6;
                }
                else
                {
                    size = urllcSize[k - 1];
                    rate = urllcRate[k - 1];
                }
                Time interval = Seconds(size * 8.0 / rate);
                double start = 0.1 + rv->GetValue(0.0, interval.GetSeconds());
                Simulator::Schedule(Seconds(start), &SendPkt, tx, p, size, interval,
                                    Seconds(simTime));
            }
        }
    }

    Simulator::Stop(Seconds(simTime + 1.0));
    Simulator::Run();
    Simulator::Destroy();

    // -----------------------------------------------------------------------
    // Resumo por fluxo: envios, recepções, perda, média, p99 e máximo
    // -----------------------------------------------------------------------
    double param = (exp == "B") ? embbFrac : 4.0 * uesPerRu;

    std::map<uint32_t, std::vector<double>> byPort;
    for (auto& r : g_recs)
    {
        byPort[r.port].push_back(r.d);
    }

    std::ofstream fs(out);
    fs << "exp,run,param,ru,ue,type,port,sent,recv,loss,mean,p99,max\n";
    uint64_t totSent = 0, totRecv = 0;
    for (auto& kv : g_meta)
    {
        uint32_t p = kv.first;
        const FlowMeta& m = kv.second;
        uint64_t sent = g_sent[p];
        uint64_t recv = g_recv[p];
        totSent += sent;
        totRecv += recv;

        auto& v = byPort[p];
        double mean = 0, p99 = 0, mx = 0;
        if (!v.empty())
        {
            for (double d : v)
            {
                mean += d;
            }
            mean /= v.size();
            mx = *std::max_element(v.begin(), v.end());
            p99 = Pct(v, 0.99);
        }
        double loss = sent ? 1.0 - static_cast<double>(recv) / sent : 0.0;

        fs << exp << "," << run << "," << param << "," << m.ru << "," << m.ue << ","
           << m.type << "," << p << "," << sent << "," << recv << "," << loss << ","
           << mean << "," << p99 << "," << mx << "\n";
    }
    fs.close();

    // Atrasos individuais de URLLC (usados no gráfico b)
    if (!raw.empty())
    {
        std::ofstream fr(raw);
        fr << "exp,run,param,ru,ue,type,port,delay_s\n";
        for (auto& r : g_recs)
        {
            if (r.type > 0)
            {
                fr << exp << "," << run << "," << param << "," << r.ru << "," << r.ue << ","
                   << r.type << "," << r.port << "," << r.d << "\n";
            }
        }
    }

    double lossTot = totSent ? 100.0 * (1.0 - static_cast<double>(totRecv) / totSent) : 0.0;
    NS_LOG_UNCOND("exp=" << exp << " param=" << param << " run=" << run
                         << " enviados=" << totSent << " recebidos=" << totRecv
                         << " perda=" << lossTot << "%");
    return 0;
}
