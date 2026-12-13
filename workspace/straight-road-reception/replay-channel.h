#ifndef CROSSROAD_REPLAY_CHANNEL_H
#define CROSSROAD_REPLAY_CHANNEL_H
#include "ns3/core-module.h"
#include "ns3/mobility-module.h"
#include "ns3/propagation-module.h"
#include <array>
#include <map>
#include <fstream>
#include <sstream>
#include <iomanip>
#include <vector>
#include <cmath>
namespace reception {
using namespace ns3;
inline std::vector<std::string> Split(const std::string& line) {
  std::vector<std::string> result; std::stringstream s(line); std::string v;
  while(std::getline(s,v,',')) result.push_back(v); return result;
}
struct ChannelSample { double time,gain,delay; uint32_t paths; };
class ReplayTable {
 public:
  std::map<std::array<int,3>,std::vector<ChannelSample>> links;
  std::map<const MobilityModel*,int> nodes;
  mutable std::ofstream applied;
  double extraLoss=0;
  void Load(const std::string& file,const std::string& log,double extra) {
    extraLoss=extra; std::ifstream in(file); NS_ABORT_MSG_IF(!in,"Cannot open channel table");
    std::string line; std::getline(in,line);
    while(std::getline(in,line)) { auto v=Split(line); NS_ABORT_MSG_IF(v.size()!=13,"Bad channel CSV");
      links[{std::stoi(v[1]),std::stoi(v[2]),std::stoi(v[3])}].push_back({std::stod(v[0]),std::stod(v[6]),std::stod(v[7]),uint32_t(std::stoul(v[8]))}); }
    NS_ABORT_MSG_IF(links.size()!=32,"Expected 30 ordered WiFi links plus 2 PC5 links");
    applied.open(log); NS_ABORT_MSG_IF(!applied,"Cannot open applied channel log");
    applied<<std::setprecision(12)<<"time_s,radio,tx,rx,sample_time_s,model_tx_arg_dbm,gain_db,extra_loss_db,model_rx_result_dbm,delay_s,paths\n";
  }
  const ChannelSample& Get(int radio,Ptr<MobilityModel>a,Ptr<MobilityModel>b) const {
    auto ai=nodes.find(PeekPointer(a)),bi=nodes.find(PeekPointer(b));
    NS_ABORT_MSG_IF(ai==nodes.end()||bi==nodes.end(),"Unknown RF endpoint");
    auto it=links.find({radio,ai->second,bi->second}); NS_ABORT_MSG_IF(it==links.end(),"Missing ordered RF link");
    const auto& v=it->second; double t=Simulator::Now().GetSeconds();
    NS_ABORT_MSG_IF(v.empty()||t>v.back().time+1e-8,"Channel trace does not cover simulation time");
    auto next=std::upper_bound(v.begin(),v.end(),t+1e-10,[](double time,const ChannelSample&s){return time<s.time;});
    NS_ABORT_MSG_IF(next==v.begin(),"Channel trace starts too late");return *std::prev(next);
  }
  double Rx(int radio,double tx,Ptr<MobilityModel>a,Ptr<MobilityModel>b)const {
    const auto&s=Get(radio,a,b);double rx=tx+s.gain-extraLoss;
    applied<<Simulator::Now().GetSeconds()<<','<<radio<<','<<nodes.at(PeekPointer(a))<<','<<nodes.at(PeekPointer(b))<<','<<s.time<<','<<tx<<','<<s.gain<<','<<extraLoss<<','<<rx<<','<<s.delay<<','<<s.paths<<'\n';
    return rx;
  }
};
class ReplayLoss : public PropagationLossModel {
 public:
  ReplayTable* table=nullptr; int radio=0; double frequency=5.29e9;
  static TypeId GetTypeId() {
    static TypeId tid=TypeId("reception::ReplayLoss").SetParent<PropagationLossModel>().AddConstructor<ReplayLoss>()
      .AddAttribute("Frequency","Carrier frequency in Hz",DoubleValue(5.29e9),MakeDoubleAccessor(&ReplayLoss::frequency),MakeDoubleChecker<double>());return tid;
  }
 private:
  double DoCalcRxPower(double tx,Ptr<MobilityModel>a,Ptr<MobilityModel>b)const override {return table->Rx(radio,tx,a,b);}
  int64_t DoAssignStreams(int64_t)override{return 0;}
};
class ReplayDelay : public PropagationDelayModel {
 public:
  ReplayTable* table=nullptr; int radio=0;
  static TypeId GetTypeId(){static TypeId tid=TypeId("reception::ReplayDelay").SetParent<PropagationDelayModel>().AddConstructor<ReplayDelay>();return tid;}
  Time GetDelay(Ptr<MobilityModel>a,Ptr<MobilityModel>b)const override{return Seconds(table->Get(radio,a,b).delay);}
 private: int64_t DoAssignStreams(int64_t)override{return 0;}
};
inline Ptr<ReplayLoss> MakeLoss(ReplayTable* t,int radio){auto p=CreateObject<ReplayLoss>();p->table=t;p->radio=radio;p->frequency=radio?5.89e9:5.29e9;return p;}
inline Ptr<ReplayDelay> MakeDelay(ReplayTable*t,int radio){auto p=CreateObject<ReplayDelay>();p->table=t;p->radio=radio;return p;}
} // namespace
#endif
