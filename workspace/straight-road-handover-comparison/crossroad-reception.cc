// Straight-road PC5-controlled selective-repeat functional baseline.
#include "radio-topology.h"
#include <filesystem>
#include <deque>
#include "calibration.h"
#include <tuple>
#include <limits>
using namespace ns3;
using namespace reception;
namespace {
constexpr uint16_t WIFI_PROTOCOL=0x88b5,PC5_PORT=41000,RELAY_PORT=43000;
struct Message : Header {
  uint8_t kind=0,src=0,dst=255,target=0;uint32_t seq=0,count=0,last=0,payload=0;uint64_t sent=0;
  static TypeId GetTypeId(){static TypeId tid=TypeId("reception::Message").SetParent<Header>().AddConstructor<Message>();return tid;}
  TypeId GetInstanceTypeId()const override{return GetTypeId();}
  uint32_t GetSerializedSize()const override{return 32;}
  void Serialize(Buffer::Iterator i)const override {
    i.WriteHtonU32(0x52435031);i.WriteU8(kind);i.WriteU8(src);i.WriteU8(dst);i.WriteU8(target);
    i.WriteHtonU32(seq);i.WriteHtonU32(sent>>32);i.WriteHtonU32(sent&0xffffffff);i.WriteHtonU32(count);i.WriteHtonU32(last);i.WriteHtonU32(payload);
  }
  uint32_t Deserialize(Buffer::Iterator i)override {
    NS_ABORT_MSG_IF(i.ReadNtohU32()!=0x52435031,"Invalid reception header");kind=i.ReadU8();src=i.ReadU8();dst=i.ReadU8();target=i.ReadU8();
    seq=i.ReadNtohU32();sent=uint64_t(i.ReadNtohU32())<<32;sent|=i.ReadNtohU32();count=i.ReadNtohU32();last=i.ReadNtohU32();payload=i.ReadNtohU32();return 32;
  }
  void Print(std::ostream&o)const override{o<<unsigned(kind)<<':'<<unsigned(src)<<':'<<seq;}
};
// Observer metadata, not transmitted bytes and never consulted for reception decisions.
struct ObserverTag : Tag {
  uint8_t src=0,kind=0;uint32_t seq=0;
  static TypeId GetTypeId(){static TypeId tid=TypeId("reception::ObserverTag").SetParent<Tag>().AddConstructor<ObserverTag>();return tid;}
  TypeId GetInstanceTypeId()const override{return GetTypeId();}
  uint32_t GetSerializedSize()const override{return 6;}
  void Serialize(TagBuffer b)const override{b.WriteU8(src);b.WriteU8(kind);b.WriteU32(seq);}
  void Deserialize(TagBuffer b)override{src=b.ReadU8();kind=b.ReadU8();seq=b.ReadU32();}
  void Print(std::ostream&o)const override{o<<unsigned(src)<<':'<<seq;}
};

struct Experiment {
 RadioSetup radio;ReplayTable table;double appStart=3.1,appStop=22.5,simStop=24,extra=0;
 uint32_t run=1,totalFrames=2560,chunk=0,mask=0,unique=0,activeEdge=0,preferredEdge=0,feedbackSeq=0;bool confirmed=false;
 int diagnosticDropSeq=-1;bool diagnosticDropped=false;
 std::string input,output;double lastBeacon=-100,completionTime=-1;
 std::array<Ptr<Socket>,7>wifi{},wireTx{},wireRx{};std::array<Ptr<Socket>,2>pc5{};
 std::array<double,7>rssi{},lastProbe{};std::array<uint32_t,7>epochs{};
 std::vector<bool>received;std::vector<uint32_t>attempts;
 std::array<std::set<std::tuple<uint8_t,uint8_t,uint32_t>>,7>seen;
 std::map<const Socket*,uint32_t>socketNodes;std::ofstream packets,wifiTrace,pc5Trace,drops,positions;
 std::map<std::string,uint64_t>counts;
 double Now()const{return Simulator::Now().GetSeconds();}
 Ptr<Packet> Pack(const Message&m){auto p=Create<Packet>(m.payload);p->AddHeader(m);ObserverTag t;t.src=m.src;t.kind=m.kind;t.seq=m.seq;p->AddPacketTag(t);return p;}
 void Log(const std::string&e,uint32_t n,const Message&m){++counts[e];packets<<Now()<<','<<e<<','<<n<<','<<unsigned(m.kind)<<','<<unsigned(m.src)<<','<<unsigned(m.dst)<<','<<m.seq<<','<<m.sent/1e9<<','<<m.payload<<','<<m.count<<','<<m.last<<','<<(Simulator::Now().GetNanoSeconds()-m.sent)/1e6<<','<<m.payload+32<<','<<unsigned(m.target)<<'\n';}
 Message New(uint8_t kind,uint8_t src){Message m;m.kind=kind;m.src=src;m.sent=Simulator::Now().GetNanoSeconds();return m;}
 void WifiSend(uint32_t n,Message m){auto device=radio.wifiDevices.Get(n==0?0:n-1);PacketSocketAddress d;d.SetSingleDevice(device->GetIfIndex());d.SetPhysicalAddress(Mac48Address::GetBroadcast());d.SetProtocol(WIFI_PROTOCOL);NS_ABORT_MSG_IF(wifi[n]->SendTo(Pack(m),0,d)!=int(m.payload+32),"WiFi send failed");Log(m.kind==1?"WIFI_TX":m.kind==4?"PROBE_TX":m.kind==6?"PARITY_TX":"TAIL_TX",n,m);}
 void Probe(uint32_t n,uint32_t seq){if(Now()>=appStop)return;auto m=New(4,n);m.seq=seq;m.payload=16;WifiSend(n,m);Simulator::Schedule(MilliSeconds(100),&Experiment::Probe,this,n,seq+1);}
 // Node-local injection pipeline. Submission and NIC service overlap.
 static constexpr uint32_t sourceK=600;
 bool fixedWifi1=false;
 uint32_t windowChunks=2, queueLimit=1024, issuedEnd=0;
 double nextGrant=0;
 std::array<std::deque<double>,7> releases;
 std::array<double,7> producerFree{}, nicFree{};
 std::map<uint32_t,std::set<uint32_t>> parity;
 bool useFec=true;
 std::set<uint32_t> decodeStarted,decoded,recoveredBlocks;
 std::map<uint32_t,uint32_t> blockCount;
 void DecodeDone(uint32_t base,Message m){
   decoded.insert(base);Log("DECODE_DONE",0,m);Progress(m);
 }
 uint32_t End(uint32_t base)const{return std::min(totalFrames,base+sourceK);}
 void Release(uint32_t n,Message m){
   if(Now()>=appStop)return;
   Log("NIC_RELEASE",n,m);
   WifiSend(n,m);
 }
 void Submit(uint32_t n,Message m){
   if(Now()>=appStop)return;
   m.sent=Simulator::Now().GetNanoSeconds();
   Log("MONITOR_SUBMIT",n,m);
 }
 void QueueFrame(uint32_t n,Message m,double earliest){
   auto &q=releases[n];
   double at=std::max(earliest,producerFree[n]);
   while(!q.empty() && q.front()<=at)q.pop_front();
   if(q.size()>=queueLimit){
     at=q.front();q.pop_front();++counts["queue_backpressure"];
   }
   double end=at+submitUs/1e6;
   producerFree[n]=end;
   double release=std::max(end,nicFree[n]);
   nicFree[n]=release+serviceUs/1e6;
   q.push_back(release);
   counts["peak_queue"]=std::max<uint64_t>(counts["peak_queue"],q.size());
   m.sent=Seconds(at).GetNanoSeconds();
   Simulator::Schedule(Seconds(at-Now()),&Experiment::Submit,this,n,m);
   Simulator::Schedule(Seconds(release-Now()),&Experiment::Release,this,n,m);
 }
 void Burst(uint32_t n,uint32_t base,double earliest){
   uint32_t k=End(base)-base;
   uint32_t p=useFec?(k*82+599)/600:0;
   for(uint32_t i=0;i<k+p+2;++i){
     auto m=New(i<k?1:i<k+p?6:7,n);
     m.seq=i<k?base+i:i-k;
     m.last=base;m.dst=0;m.target=1;m.payload=2176;
     QueueFrame(n,m,earliest);
   }
 }
 void Progress(const Message &m){
   while(chunk<totalFrames/32){
     mask=0;
     for(uint32_t b=0;b<32;++b)if(received[chunk*32+b])mask|=uint32_t(1)<<b;
     if(mask!=0xffffffffu)break;
     ++chunk;mask=0;
   }
   if(unique==totalFrames&&decoded.size()==(totalFrames+sourceK-1)/sourceK&&completionTime<0){completionTime=Now();Log("OBJECT_COMPLETE",0,m);}
 }
 void MaybeDecode(uint32_t base,const Message&m){
   if(blockCount[base]==End(base)-base && decodeStarted.insert(base).second){
     Log("DECODE_START",0,m);
     Simulator::Schedule(Seconds((recoveredBlocks.count(base)?recoveryMs:decodeMs)/1000.*(End(base)-base)/sourceK),&Experiment::DecodeDone,this,base,m);
   }
 }
 void Recover(uint32_t base,const Message &m){
   if(!useFec||parity[base].empty())return;
   uint32_t missing=0;
   for(uint32_t i=base;i<End(base);++i)missing+=!received[i];
   if(missing>parity[base].size())return;
   if(missing)recoveredBlocks.insert(base);
   for(uint32_t i=base;i<End(base);++i)if(!received[i]){
     received[i]=true;++unique;++blockCount[base];++counts["fec_recovered"];
   }
 }
 uint32_t Choose(){
   // WiFi 1 is ns-3 node 2. Both policies apply identical probe and RSSI tests.
   const uint32_t lastCandidate=fixedWifi1 ? 2 : 6;
   uint32_t best=0;for(uint32_t n=2;n<=lastCandidate;++n)if(Now()-lastProbe[n]<.35&&rssi[n]>-85&&(best==0||rssi[n]>rssi[best]))best=n;
   if(preferredEdge&&best&&Now()-lastProbe[preferredEdge]<.35&&rssi[preferredEdge]>-85&&rssi[best]<rssi[preferredEdge]+3)return preferredEdge;return best;}
 void SendPc5(uint32_t n,uint32_t seq){if(Now()>=appStop)return;auto m=New(n==1?2:3,n);m.seq=seq;m.dst=n==1?0:1;
   bool send=n==1||Now()-lastBeacon<.6;
   if(n==0){m.target=Choose();preferredEdge=m.target;m.last=chunk;m.count=mask;if(!m.target&&unique<totalFrames)send=false;}
   if(n==0 && unique==totalFrames && completionTime<0)send=false;
   if(send){NS_ABORT_MSG_IF(pc5[n]->SendTo(Pack(m),0,InetSocketAddress(radio.pc5Group,PC5_PORT))!=32,"PC5 send failed");Log("PC5_TX",n,m);}
   Simulator::Schedule(MilliSeconds(100),&Experiment::SendPc5,this,n,seq+1);
 }
 void OnWifi(Ptr<Socket>s){Address from;uint32_t n=socketNodes.at(PeekPointer(s));while(auto p=s->RecvFrom(from)){Message m;p->RemoveHeader(m);if(n!=0)continue;
   if(m.kind==4){lastProbe[m.src]=Now();Log("PROBE_RX",n,m);continue;}
   if(m.dst!=0 || m.target!=1 || m.last>=totalFrames || p->GetSize()!=2176){
      Log("FILTER_DROP",n,m);continue;
   }
   if(m.kind==6){parity[m.last].insert(m.seq);Recover(m.last,m);MaybeDecode(m.last,m);Progress(m);continue;}
   if(m.kind==7){Log("TAIL_RX",n,m);continue;}
   if(m.kind!=1||m.seq>=totalFrames){Log("FILTER_DROP",n,m);continue;}
   if(!diagnosticDropped&&int(m.seq)==diagnosticDropSeq){diagnosticDropped=true;Log("DIAGNOSTIC_DROP",n,m);continue;}
   bool fresh=!received[m.seq];if(fresh){received[m.seq]=true;++unique;++blockCount[m.last];}Log(fresh?"WIFI_RX":"WIFI_DUP",n,m);
   Recover(m.last,m);MaybeDecode(m.last,m);Progress(m);
 }}
 void Command(uint32_t n,Message m){m.kind=(m.kind==8?8:5);m.src=1;m.dst=n;NS_ABORT_MSG_IF(wireTx[n]->SendTo(Pack(m),0,InetSocketAddress(radio.wireEdge[n],RELAY_PORT))!=32,"Wire send failed");Log("WIRE_TX",1,m);}
 void OnPc5(Ptr<Socket>s){Address from;uint32_t n=socketNodes.at(PeekPointer(s));while(auto p=s->RecvFrom(from)){Message m;p->RemoveHeader(m);if(m.src==n||m.dst!=n)continue;bool fresh=seen[n].insert({m.kind,m.src,m.seq}).second;Log(fresh?"PC5_RX":"PC5_DUP",n,m);if(!fresh)continue;
   if(n==0&&m.kind==2)lastBeacon=Now();
   if(n==1&&m.kind==3){if(m.seq<feedbackSeq)continue;feedbackSeq=m.seq;
     if(m.last>=totalFrames/32){confirmed=true;if(activeEdge){auto stop=m;stop.target=0;Command(activeEdge,stop);activeEdge=0;}Log("COMPLETE_CONFIRMED",1,m);continue;}
     if(m.target<2||m.target>6||Now()<nextGrant)continue;
     // The first incomplete 32-frame bitmap comes from the car over PC5.
     uint32_t first=m.last*32;
     while(first<totalFrames && first/32==m.last && (m.count&(uint32_t(1)<<(first%32))))++first;
     bool repair=first<issuedEnd;
     if(!repair){
       m.last=issuedEnd;m.count=std::min(totalFrames-issuedEnd,sourceK*windowChunks);
       issuedEnd+=m.count;m.payload=0;
       nextGrant=Now()+.012+(m.count*1.14+2*windowChunks)*serviceUs/1e6;
     }else{
       // Reserved tag distinguishes selective repair from a new source range.
       m.kind=8;nextGrant=Now()+.02;
     }
     if(activeEdge&&activeEdge!=m.target){auto stop=m;stop.target=0;Command(activeEdge,stop);Log("HANDOVER",1,m);}
     activeEdge=m.target;Command(activeEdge,m);
   }
 }}
 void OnWire(Ptr<Socket>s){Address from;uint32_t n=socketNodes.at(PeekPointer(s));while(auto p=s->RecvFrom(from)){Message m;p->RemoveHeader(m);Log("WIRE_RX",n,m);if(m.seq<epochs[n])continue;epochs[n]=m.seq;
   if(m.target!=n)continue;
   double ready=Now()+prepMs/1000.;
   if(m.kind==8){
     for(uint32_t b=0;b<32;++b)if(!(m.count&(uint32_t(1)<<b))){
       uint32_t seq=m.last*32+b;if(seq>=totalFrames)continue;
       auto frame=New(1,n);frame.seq=seq;frame.last=seq/sourceK*sourceK;
       frame.dst=0;frame.target=1;frame.payload=2176;frame.count=1;
       ++counts["repair_frame_attempts"];QueueFrame(n,frame,ready);
     }
   }else{
     for(uint32_t base=m.last;base<m.last+m.count;base+=sourceK){
       ready=std::max(ready,producerFree[n]+prepMs/1000.);
       Burst(n,base,ready);
     }
   }
 }}
  void SetPose(uint32_t n,double t,Vector p,bool active,double speed,double angle){radio.all.Get(n)->GetObject<MobilityModel>()->SetPosition(p);auto q=radio.all.Get(n)->GetObject<MobilityModel>()->GetPosition();positions<<Now()<<','<<n<<','<<active<<','<<q.x<<','<<q.y<<','<<q.z<<','<<speed<<','<<angle<<'\n';NS_ABORT_MSG_IF(std::abs(Now()-t)>1e-8,"Mobility replay clock mismatch");}
  void LoadMobility(){std::ifstream in(input+"/mobility.csv");NS_ABORT_MSG_IF(!in,"Missing mobility");std::string line;std::getline(in,line);
    while(std::getline(in,line)){auto v=Split(line);double t=std::stod(v[0]);if(t>=simStop-1e-9)continue;Simulator::Schedule(Seconds(t),&Experiment::SetPose,this,uint32_t(std::stoul(v[1])),t,Vector(std::stod(v[4]),std::stod(v[5]),std::stod(v[6])),std::stoi(v[3])!=0,std::stod(v[7]),std::stod(v[8]));}}
  void WifiTx(uint32_t node,Ptr<const Packet>p,uint16_t f,WifiTxVector tv,MpduInfo,uint16_t sta){
    auto c=p->Copy();if(tv.IsAggregation()){AmpduSubframeHeader a;c->RemoveHeader(a);}WifiMacHeader h;c->PeekHeader(h);
    std::string type=h.IsData()?"DATA":((h.IsAck()||h.IsBlockAck()||h.IsBlockAckReq())?"ACK":"OTHER");++counts["wifi_phy_tx_"+type];
    ObserverTag tag;bool found=p->PeekPacketTag(tag);
    if(type=="DATA"){NS_ABORT_MSG_IF(f!=5290||tv.GetChannelWidth()!=80||tv.GetNss(sta)!=1||tv.GetMode(sta).GetUniqueName()!="HeMcs7","Unexpected WiFi TX vector");NS_ABORT_MSG_IF(!h.GetAddr1().IsBroadcast(),"Data is not broadcast");}
    wifiTrace<<Now()<<','<<node<<",TX,"<<f<<','<<tv.GetChannelWidth()<<','<<unsigned(tv.GetNss(sta))<<','<<tv.GetMode(sta).GetUniqueName()<<','<<type<<",,,"<<(found?int(tag.seq):-1)<<','<<p->GetSize()<<'\n';
  }
  void WifiRx(uint32_t node,Ptr<const Packet>p,uint16_t f,WifiTxVector tv,MpduInfo,SignalNoiseDbm sn,uint16_t sta){ObserverTag tag;bool found=p->PeekPacketTag(tag);if(node==0&&found&&tag.kind==4)rssi[tag.src]=sn.signal;++counts["wifi_phy_rx"];wifiTrace<<Now()<<','<<node<<",RX,"<<f<<','<<tv.GetChannelWidth()<<','<<unsigned(tv.GetNss(sta))<<','<<tv.GetMode(sta).GetUniqueName()<<",DATA,"<<sn.signal<<','<<sn.noise<<','<<(found?int(tag.seq):-1)<<','<<p->GetSize()<<'\n';}
  void WifiDrop(uint32_t node,Ptr<const Packet>p,WifiPhyRxfailureReason reason){ObserverTag tag;bool found=p->PeekPacketTag(tag);++counts["wifi_phy_drops"];drops<<Now()<<','<<node<<','<<(found?int(tag.seq):-1)<<','<<reason<<'\n';}
  void Pc5Tx(uint32_t node,Time duration){++counts["pc5_pssch_tx"];pc5Trace<<Now()<<','<<node<<",TX,"<<duration.GetSeconds()<<",,,,,,,\n";}
  void Pc5Rx(uint32_t node,SlRxDataPacketTraceParams p){++counts["pc5_pssch_rx_observations"];pc5Trace<<Now()<<','<<node<<",RX,,"<<p.m_txRnti<<','<<p.m_tbSize<<','<<unsigned(p.m_mcs)<<','<<p.m_sinr<<','<<p.m_tbler<<','<<p.m_corrupt<<','<<p.m_sci2Corrupted<<'\n';}
  void Setup();
};
Experiment* experiment;
void WifiTxCb(uint32_t n,Ptr<const Packet>p,uint16_t f,WifiTxVector v,MpduInfo i,uint16_t s){experiment->WifiTx(n,p,f,v,i,s);}
void WifiRxCb(uint32_t n,Ptr<const Packet>p,uint16_t f,WifiTxVector v,MpduInfo i,SignalNoiseDbm sn,uint16_t s){experiment->WifiRx(n,p,f,v,i,sn,s);}
void WifiDropCb(uint32_t n,Ptr<const Packet>p,WifiPhyRxfailureReason r){experiment->WifiDrop(n,p,r);}
void Pc5TxCb(uint32_t n,Time t){experiment->Pc5Tx(n,t);}
void Pc5RxCb(uint32_t n,SlRxDataPacketTraceParams p){experiment->Pc5Rx(n,p);}

void Experiment::Setup(){
 NS_ABORT_MSG_IF(totalFrames==0||totalFrames%32,"Object frames must be multiple of 32");received.resize(totalFrames);attempts.resize(totalFrames);rssi.fill(-300);lastProbe.fill(-100);
 NS_ABORT_MSG_IF(!std::filesystem::exists(input+"/READY"),"Inputs incomplete");NS_ABORT_MSG_IF(!std::filesystem::create_directories(output),"Choose new output");
 auto open=[&](std::ofstream&s,std::string n,std::string h){s.open(output+"/"+n);s<<std::setprecision(12)<<h<<'\n';};
 open(packets,"packets.csv","time_s,event,node,kind,src,dst,seq,send_time_s,payload_bytes,bitmap,chunk,latency_ms,packet_bytes,target");
 open(wifiTrace,"wifi-phy.csv","time_s,node,event,frequency_mhz,bandwidth_mhz,nss,mode,frame_type,signal_dbm,noise_dbm,seq,phy_bytes");
 open(pc5Trace,"pc5-phy.csv","time_s,node,event,duration_s,tx_rnti,tb_bytes,mcs,sinr_linear,tbler,corrupt,sci2_corrupt");
 open(drops,"wifi-drops.csv","time_s,node,seq,reason");open(positions,"mobility-replayed.csv","time_s,node,active,x,y,z,speed_mps,angle_deg");
 table.Load(input+"/channels.csv",output+"/channel-applied.csv",extra);radio=BuildRadio(table,output);LoadMobility();
 for(uint32_t i=0;i<6;++i){uint32_t n=i==0?0:i+1;auto device=radio.wifiDevices.Get(i);auto socket=Socket::CreateSocket(radio.all.Get(n),PacketSocketFactory::GetTypeId());PacketSocketAddress bind;bind.SetSingleDevice(device->GetIfIndex());bind.SetProtocol(WIFI_PROTOCOL);NS_ABORT_MSG_IF(socket->Bind(bind)<0,"WiFi bind failed");wifi[n]=socket;socketNodes[PeekPointer(socket)]=n;socket->SetRecvCallback(MakeCallback(&Experiment::OnWifi,this));auto phy=DynamicCast<WifiNetDevice>(device)->GetPhy();
 phy->TraceConnectWithoutContext("MonitorSnifferTx",MakeBoundCallback(&WifiTxCb,n));phy->TraceConnectWithoutContext("MonitorSnifferRx",MakeBoundCallback(&WifiRxCb,n));phy->TraceConnectWithoutContext("PhyRxDrop",MakeBoundCallback(&WifiDropCb,n));
 if(n)Simulator::Schedule(Seconds(3.0+.002*n),&Experiment::Probe,this,n,0);
 }
 for(uint32_t n=0;n<2;++n){pc5[n]=CreatePc5Socket(radio.all.Get(n),radio.pc5Devices.Get(n),PC5_PORT);socketNodes[PeekPointer(pc5[n])]=n;pc5[n]->SetRecvCallback(MakeCallback(&Experiment::OnPc5,this));auto phy=DynamicCast<NrUeNetDevice>(radio.pc5Devices.Get(n))->GetPhy(0)->GetSpectrumPhy();phy->TraceConnectWithoutContext("TxDataTrace",MakeBoundCallback(&Pc5TxCb,n));phy->TraceConnectWithoutContext("RxPsschTraceUe",MakeBoundCallback(&Pc5RxCb,n));}
 for(uint32_t n=2;n<7;++n){wireTx[n]=Socket::CreateSocket(radio.pc5Rsu,UdpSocketFactory::GetTypeId());NS_ABORT_MSG_IF(wireTx[n]->Bind(InetSocketAddress(radio.wireRsu[n],RELAY_PORT))<0,"Wire TX bind");wireRx[n]=Socket::CreateSocket(radio.all.Get(n),UdpSocketFactory::GetTypeId());NS_ABORT_MSG_IF(wireRx[n]->Bind(InetSocketAddress(radio.wireEdge[n],RELAY_PORT))<0,"Wire RX bind");socketNodes[PeekPointer(wireRx[n])]=n;wireRx[n]->SetRecvCallback(MakeCallback(&Experiment::OnWire,this));}
 // Deliberately staggered low-load control: old NR PHY boundary limitation.
 Simulator::Schedule(Seconds(3.11),&Experiment::SendPc5,this,1,0);Simulator::Schedule(Seconds(3.16),&Experiment::SendPc5,this,0,0);
}
}
int main(int argc,char*argv[]){Experiment e;experiment=&e;CommandLine cmd;
  cmd.AddValue("input","Prepared SUMO/Sionna directory",e.input);cmd.AddValue("output","New results directory",e.output);
  cmd.AddValue("run","ns-3 random run (seed fixed 1)",e.run);cmd.AddValue("appStop","Application stop seconds",e.appStop);cmd.AddValue("simStop","Simulation stop seconds",e.simStop);cmd.AddValue("extraLossDb","Diagnostic added loss; main experiment MUST use 0",e.extra);
  cmd.AddValue("diagnosticDropSeq","Discard one delivered frame once to verify repair; -1 disables",e.diagnosticDropSeq);
  cmd.AddValue("totalFrames","Synthetic object frames, multiple of 32",e.totalFrames);
  cmd.AddValue("fixedWifi1","Only WiFi 1 is eligible to serve data",e.fixedWifi1);
  cmd.AddValue("windowChunks","Chunks per grant",e.windowChunks);cmd.AddValue("queueLimit","Modeled injection FIFO capacity in frames",e.queueLimit);cmd.AddValue("useFec","Erasure-count FEC abstraction",e.useFec);cmd.Parse(argc,argv);NS_ABORT_MSG_IF(!e.queueLimit||!e.windowChunks||e.windowChunks>16,"Invalid queue/window");RngSeedManager::SetSeed(1);RngSeedManager::SetRun(e.run);e.Setup();Simulator::Stop(Seconds(e.simStop));Simulator::Run();
  e.counts["unique_frames"]=e.unique;e.counts["object_frames"]=e.totalFrames;e.counts["object_complete"]=e.unique==e.totalFrames;e.counts["rsu_completion_confirmed"]=e.confirmed;
  std::ofstream summary(e.output+"/run-summary.json");summary<<"{\n\"run\":"<<e.run<<",\"seed\":1,\"input\":\""<<e.input<<"\",\"app_start_s\":"<<e.appStart<<",\"app_stop_s\":"<<e.appStop<<",\"sim_stop_s\":"<<e.simStop<<",\"extra_loss_db\":"<<e.extra<<",\"counts\":{";
  bool first=true;for(auto&kv:e.counts){if(!first)summary<<',';first=false;summary<<'\"'<<kv.first<<"\":"<<kv.second;}summary<<"}}\n";summary.close();Simulator::Destroy();
  std::cout<<"Completed "<<e.output<<" WiFi TX="<<e.counts["WIFI_TX"]<<" RX="<<e.counts["WIFI_RX"]<<" PC5 TX="<<e.counts["PC5_TX"]<<" RX="<<e.counts["PC5_RX"]<<std::endl;return 0;
}
