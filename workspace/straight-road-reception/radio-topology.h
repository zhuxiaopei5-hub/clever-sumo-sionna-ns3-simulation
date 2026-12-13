#ifndef RECEPTION_RADIO_TOPOLOGY_H
#define RECEPTION_RADIO_TOPOLOGY_H

// Independent application topology. The old NR implementation creates EPC
// support objects internally, but no gNB is installed and all radio control
// traffic below uses the direct PC5 groupcast bearer.
#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/mobility-module.h"
#include "ns3/wifi-module.h"
#include "ns3/internet-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/nr-module.h"
#include "ns3/lte-module.h"
#include "ns3/antenna-module.h"
#include "ns3/propagation-module.h"
#include "ns3/sionna-helper.h"

#include "replay-channel.h"
#include "ns3/spectrum-module.h"
#include <bitset>
#include <fstream>
#include <set>
#include <string>
#include <vector>

namespace reception {
using namespace ns3;

struct RadioSetup
{
  NodeContainer all;
  NetDeviceContainer wifiDevices, pc5Devices;
  Ptr<Node> pc5Rsu,wifiEdge;
  std::array<Ipv4Address,7> wireRsu{},wireEdge{};
  Ipv4Address vehiclePc5Ip, rsuPc5Ip, rsuBackhaulIp, edgeBackhaulIp;
  Ipv4Address pc5Group = Ipv4Address("225.1.1.1");
  // Retain helpers for the complete simulation lifetime.
  Ptr<NrHelper> nrHelper;
  Ptr<NrSlHelper> sidelinkHelper;
  Ptr<NrPointToPointEpcHelper> epcHelper;
};

inline Ptr<Socket>
CreatePc5Socket(Ptr<Node> node, Ptr<NetDevice> device, uint16_t port)
{
  Ptr<Ipv4> ipv4 = node->GetObject<Ipv4>();
  NS_ABORT_MSG_IF(!ipv4, "PC5 socket requires an installed IP stack");
  int32_t interface = ipv4->GetInterfaceForDevice(device);
  NS_ABORT_MSG_IF(interface < 0, "PC5 device has no IPv4 interface");
  Ptr<Socket> socket = Socket::CreateSocket(node, UdpSocketFactory::GetTypeId());
  socket->BindToNetDevice(device);
  NS_ABORT_MSG_IF(socket->Bind(InetSocketAddress(Ipv4Address::GetAny(), port)) < 0,
                  "Failed to bind PC5 UDP socket");
  Ptr<UdpSocket> udp = DynamicCast<UdpSocket>(socket);
  NS_ABORT_MSG_IF(!udp, "PC5 control socket is not UDP");
  udp->SetAttribute("IpMulticastIf", IntegerValue(interface));
  udp->SetAttribute("IpMulticastTtl", UintegerValue(1));
  udp->SetAttribute("IpMulticastLoop", BooleanValue(false));
  NS_ABORT_MSG_IF(udp->MulticastJoinGroup(interface, Ipv4Address("225.1.1.1")) < 0,
                  "Failed to join PC5 control group");
  return socket;
}

inline RadioSetup
BuildRadio(ReplayTable& table, const std::string& output)
{
  RadioSetup result;
  result.all.Create(7);
  auto all=result.all;
  result.pc5Rsu=all.Get(1);result.wifiEdge=all.Get(2);
  MobilityHelper mobility;mobility.SetMobilityModel("ns3::ConstantPositionMobilityModel");mobility.Install(all);
  for(uint32_t i=0;i<7;++i) table.nodes[PeekPointer(all.Get(i)->GetObject<MobilityModel>())]=i;
  SionnaHelper::GetInstance().SetSionna(false); // bypass the inherited UDP bridge; custom RT models below
  InternetStackHelper internet;internet.Install(all);
  PacketSocketHelper packetSockets;
  for(auto it=all.Begin();it!=all.End();++it) if(!(*it)->GetObject<PacketSocketFactory>())packetSockets.Install(*it);
  // HE connectionless data plane. Group-addressed frames use WifiNoAck in the
  // stock ACK manager; aggregation is explicitly disabled for every AC.
  auto wifiChannel=CreateObject<YansWifiChannel>();
  wifiChannel->SetPropagationLossModel(MakeLoss(&table,0));
  wifiChannel->SetPropagationDelayModel(MakeDelay(&table,0));
  YansWifiPhyHelper phy;
  phy.SetChannel(wifiChannel);
  double wifiTxPower=20;
  phy.Set("ChannelSettings", StringValue("{58, 80, BAND_5GHZ, 3}"));
  phy.Set("TxPowerStart", DoubleValue(wifiTxPower));
  phy.Set("TxPowerEnd", DoubleValue(wifiTxPower));
  phy.Set("Antennas", UintegerValue(1));
  phy.Set("MaxSupportedTxSpatialStreams", UintegerValue(1));
  phy.Set("MaxSupportedRxSpatialStreams", UintegerValue(1));
  WifiHelper wifi;
  wifi.SetStandard(WIFI_STANDARD_80211ax);
  wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager",
      "DataMode", StringValue("HeMcs7"),
      "ControlMode", StringValue("OfdmRate6Mbps"),
      "NonUnicastMode", StringValue("HeMcs7"));
  WifiMacHelper mac;
  mac.SetType("ns3::AdhocWifiMac", "QosSupported", BooleanValue(true),
      "BE_MaxAmpduSize", UintegerValue(0), "BK_MaxAmpduSize", UintegerValue(0),
      "VI_MaxAmpduSize", UintegerValue(0), "VO_MaxAmpduSize", UintegerValue(0),
      "BE_MaxAmsduSize", UintegerValue(0), "BK_MaxAmsduSize", UintegerValue(0),
      "VI_MaxAmsduSize", UintegerValue(0), "VO_MaxAmsduSize", UintegerValue(0));
  NodeContainer wifiNodes;for(uint32_t i : {0,2,3,4,5,6})wifiNodes.Add(all.Get(i));
  NetDeviceContainer wifiDevices=wifi.Install(phy,mac,wifiNodes); result.wifiDevices=wifiDevices;
  for (auto it = wifiDevices.Begin(); it != wifiDevices.End(); ++it)
    {
      DynamicCast<WifiNetDevice>(*it)->GetHeConfiguration()->SetAttribute(
          "GuardInterval", TimeValue(NanoSeconds(800)));
    }
  // NR-V2X PC5: this repository's matched old NrUeMac + simple scheduler.
  // Both endpoints are sidelink UEs. No gNB, Uu bearer, or cellular handover.
  Config::SetDefault("ns3::LteRlcUm::MaxTxBufferSize", UintegerValue(10000000));
  Config::SetDefault("ns3::ThreeGppChannelModel::UpdatePeriod", TimeValue(MilliSeconds(0)));
  result.epcHelper = CreateObject<NrPointToPointEpcHelper>();
  result.nrHelper = CreateObject<NrHelper>();
  result.nrHelper->SetEpcHelper(result.epcHelper);
  CcBwpCreator creator;
  // CcBwpCreator takes Hz; RRC Bwp::bandwidth below takes 100-kHz units.
  CcBwpCreator::SimpleOperationBandConf bandConfiguration(
      5.89e9, 10e6, 1, BandwidthPartInfo::V2V_Highway);
  OperationBandInfo band = creator.CreateOperationBandContiguousCc(bandConfiguration);
  BandwidthPartInfoPtrVector bwps = CcBwpCreator::GetAllBwps({band});
  // Full replacement, not an extra loss after 3GPP/Friis. No default InitializeOperationBand.
  for(auto& ref:bwps) {
    auto loss=MakeLoss(&table,1);
    ref.get()->m_propagation=loss;
    ref.get()->m_channel=CreateObject<MultiModelSpectrumChannel>();
    ref.get()->m_channel->AddPropagationLossModel(loss);
    ref.get()->m_channel->SetPropagationDelayModel(MakeDelay(&table,1));
  }
  result.nrHelper->SetUeAntennaAttribute("NumRows", UintegerValue(1));
  result.nrHelper->SetUeAntennaAttribute("NumColumns", UintegerValue(1));
  result.nrHelper->SetUeAntennaAttribute("AntennaElement",
      PointerValue(CreateObject<IsotropicAntennaModel>()));
  result.nrHelper->SetUePhyAttribute("TxPower", DoubleValue(23));
  result.nrHelper->SetUeMacAttribute("EnableSensing", BooleanValue(false));
  result.nrHelper->SetUeMacAttribute("T1", UintegerValue(2));
  result.nrHelper->SetUeMacAttribute("T2", UintegerValue(81));
  result.nrHelper->SetUeMacAttribute("ActivePoolId", UintegerValue(0));
  result.nrHelper->SetUeMacAttribute("ReservationPeriod", TimeValue(MilliSeconds(20)));
  result.nrHelper->SetUeMacAttribute("NumSidelinkProcess", UintegerValue(4));
  result.nrHelper->SetUeMacAttribute("EnableBlindReTx", BooleanValue(true));
  result.nrHelper->SetUeMacAttribute("SlThresPsschRsrp", IntegerValue(-128));
  result.nrHelper->SetBwpManagerTypeId(TypeId::LookupByName("ns3::NrSlBwpManagerUe"));
  result.nrHelper->SetUeBwpManagerAlgorithmAttribute("GBR_MC_PUSH_TO_TALK", UintegerValue(0));
  NodeContainer pc5Nodes;for(uint32_t i : {0,1})pc5Nodes.Add(all.Get(i));
  NetDeviceContainer pc5Devices = result.nrHelper->InstallUeDevice(pc5Nodes, bwps);
  result.pc5Devices=pc5Devices;
  for (auto it = pc5Devices.Begin(); it != pc5Devices.End(); ++it)
    {
      DynamicCast<NrUeNetDevice>(*it)->UpdateConfig();
    }
  result.sidelinkHelper = CreateObject<NrSlHelper>();
  result.sidelinkHelper->SetEpcHelper(result.epcHelper);
  result.sidelinkHelper->SetSlErrorModel("ns3::NrLteMiErrorModel");
  result.sidelinkHelper->SetUeSlAmcAttribute("AmcModel", EnumValue(NrAmc::ErrorModel));
  result.sidelinkHelper->SetNrSlSchedulerTypeId(NrSlUeMacSchedulerSimple::GetTypeId());
  result.sidelinkHelper->SetUeSlSchedulerAttribute("FixNrSlMcs", BooleanValue(true));
  result.sidelinkHelper->SetUeSlSchedulerAttribute("InitialNrSlMcs", UintegerValue(14));
  std::set<uint8_t> bwpIds{0};
  result.sidelinkHelper->PrepareUeForSidelink(pc5Devices, bwpIds);

  Ptr<NrSlCommPreconfigResourcePoolFactory> poolFactory =
      Create<NrSlCommPreconfigResourcePoolFactory>();
  std::vector<std::bitset<1>> slotBitmap(10, std::bitset<1>(1));
  poolFactory->SetSlTimeResources(slotBitmap);
  poolFactory->SetSlSensingWindow(100);
  poolFactory->SetSlSelectionWindow(5);
  poolFactory->SetSlFreqResourcePscch(10);
  poolFactory->SetSlSubchannelSize(10);
  poolFactory->SetSlMaxNumPerReserve(3);
  LteRrcSap::SlResourcePoolConfigNr pool;
  pool.haveSlResourcePoolConfigNr = true;
  pool.slResourcePoolId.id = 0;
  pool.slResourcePool = poolFactory->CreatePool();
  LteRrcSap::SlBwpPoolConfigCommonNr poolCommon;
  poolCommon.slTxPoolSelectedNormal[0] = pool;
  LteRrcSap::Bwp rrcBwp;
  rrcBwp.numerology = 2;
  rrcBwp.symbolsPerSlots = 14;
  rrcBwp.rbPerRbg = 1;
  rrcBwp.bandwidth = 100;
  LteRrcSap::SlBwpGeneric generic;
  generic.bwp = rrcBwp;
  generic.slLengthSymbols = LteRrcSap::GetSlLengthSymbolsEnum(14);
  generic.slStartSymbol = LteRrcSap::GetSlStartSymbolEnum(0);
  LteRrcSap::SlBwpConfigCommonNr bwpCommon;
  bwpCommon.haveSlBwpGeneric = true;
  bwpCommon.slBwpGeneric = generic;
  bwpCommon.haveSlBwpPoolConfigCommonNr = true;
  bwpCommon.slBwpPoolConfigCommonNr = poolCommon;
  LteRrcSap::SlFreqConfigCommonNr frequency;
  frequency.slBwpList[0] = bwpCommon;
  LteRrcSap::SidelinkPreconfigNr preconfig;
  preconfig.slPreconfigGeneral.slTddConfig.tddPattern = "UL|UL|UL|UL|UL|UL|UL|UL|UL|UL|";
  preconfig.slUeSelectedPreConfig.slProbResourceKeep = 0.0;
  LteRrcSap::SlPsschTxParameters pssch;
  pssch.slMaxTxTransNumPssch = 5;
  preconfig.slUeSelectedPreConfig.slPsschTxConfigList.slPsschTxParameters[0] = pssch;
  preconfig.slPreconfigFreqInfoList[0] = frequency;
  result.sidelinkHelper->InstallNrSlPreConfiguration(pc5Devices, preconfig);
  // NrHelper::AssignStreams assumes a ThreeGppPropagationLossModel and dereferences
  // its cast in this old optimized build. Assign only the actual MAC/PHY RNGs.
  int64_t stream=100;
  for(auto it=pc5Devices.Begin();it!=pc5Devices.End();++it) {
    auto ue=DynamicCast<NrUeNetDevice>(*it);
    stream+=ue->GetMac(0)->AssignStreams(stream);
    stream+=ue->GetPhy(0)->GetSpectrumPhy()->AssignStreams(stream);
  }
  wifi.AssignStreams(wifiDevices,1000);
  result.sidelinkHelper->AssignStreams(pc5Devices, 200);
  Ipv4InterfaceContainer pc5Addresses = result.epcHelper->AssignUeIpv4Address(pc5Devices);
  result.vehiclePc5Ip = pc5Addresses.GetAddress(0);
  result.rsuPc5Ip = pc5Addresses.GetAddress(1);

  Ipv4StaticRoutingHelper routing;
  for (auto it = pc5Devices.Begin(); it != pc5Devices.End(); ++it)
    {
      Ptr<Ipv4> ip = (*it)->GetNode()->GetObject<Ipv4>();
      int32_t interface = ip->GetInterfaceForDevice(*it);
      NS_ABORT_MSG_IF(interface < 0, "PC5 interface assignment failed");
      routing.GetStaticRouting(ip)->SetDefaultMulticastRoute(interface);
    }
  const uint32_t groupL2Id = 255;
  for (auto direction : {LteSlTft::Direction::TRANSMIT, LteSlTft::Direction::RECEIVE})
    {
      Ptr<LteSlTft> filter = Create<LteSlTft>(direction, LteSlTft::CommType::GroupCast,
                                            result.pc5Group, groupL2Id);
      result.sidelinkHelper->ActivateNrSlBearer(Seconds(0.1), pc5Devices, filter);
    }

  PointToPointHelper backhaul;
  backhaul.SetDeviceAttribute("DataRate", StringValue("1Gbps"));
  backhaul.SetChannelAttribute("Delay", StringValue("1ms"));
  for(uint32_t n=2;n<7;++n){
    auto wired=backhaul.Install(NodeContainer(result.pc5Rsu,all.Get(n)));
    Ipv4AddressHelper addresses;std::string subnet="10.80."+std::to_string(n)+".0";
    addresses.SetBase(subnet.c_str(),"255.255.255.252");auto ip=addresses.Assign(wired);
    result.wireRsu[n]=ip.GetAddress(0);result.wireEdge[n]=ip.GetAddress(1);
  }
  return result;
}

} // namespace reception
#endif
