#!/usr/bin/env python3
"""Apply observation-only patches to the actual ns-3 tree, with original backups."""
import argparse
import difflib
import hashlib
import json
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent

def replace(source, old, new, count=1):
    if source.count(old) != count:
        raise RuntimeError(f"Expected {count} anchors, found {source.count(old)}: {old[:100]}")
    return source.replace(old, new)

def tracker(s):
    s = replace(s, '#include "txTracker.h"', '#include "ivb-diagnostics.h"\n#include "txTracker.h"')
    s = replace(s, '  bool found = false;', '  std::string ivbTx = "unknown";\n  bool found = false;')
    s = replace(s, '          technologyType = "Nr";', '          technologyType = "Nr";\n          ivbTx = it->first;')
    anchor = '              if ((finalInterferencePowerDbm + wifiPhy->GetRxGain ()) < wifiPhy->GetRxSensitivity ()) {'
    s = replace(s, anchor, '''              std::ostringstream ivbSpectrum;
              for (uint32_t k = 0; k < signal->GetValuesN (); ++k)
                if (signal->ValuesAt (k) > 0) ivbSpectrum << k << ':';
              ivb::Interference ("NR-to-DSRC", ivbTx, it->first, pathLoss,
                finalInterferencePowerDbm + wifiPhy->GetRxGain (), "rx_power_dbm",
                wifiPhy->GetRxSensitivity (),
                finalInterferencePowerDbm + wifiPhy->GetRxGain () >= wifiPhy->GetRxSensitivity (),
                duration.GetNanoSeconds (), ivbSpectrum.str ());
''' + anchor)
    start = s.index('TxTracker::AddInterferenceFrom11p')
    before, tail = s[:start], s[start:]
    tail = replace(tail, '          Ptr<MobilityModel> wifiMobility = sender->GetMobility();', '''          std::string ivbTx = "unknown";
          for (const auto& n : m_txMap11p)
            if (n.second.netDevice->GetPhy () == sender) ivbTx = n.first;
          Ptr<MobilityModel> wifiMobility = sender->GetMobility();''')
    anchor = '              if (std::abs(pathLoss) > m_noisePowerThreshold) {'
    tail = replace(tail, anchor, '''              ivb::Interference ("DSRC-to-NR", ivbTx, it->first, pathLoss,
                sender->GetTxPowerStart () - std::abs (pathLoss), "path_loss_db",
                m_noisePowerThreshold, std::abs (pathLoss) <= m_noisePowerThreshold,
                duration.GetNanoSeconds (), "full-overlap");
''' + anchor)
    return before + tail

def nr(s):
    s = '#include "../../automotive/model/TxTracker/ivb-diagnostics.h"\n' + s
    start = s.index('NrSpectrumPhy::StartTxSlCtrlFrames')
    s = s[:start] + replace(s[start:], '        txParams->packetBurst = pb;',
                '        txParams->packetBurst = ivb::Enabled () ? ivb::TagBurst (pb) : pb;', 2)
    anchor = '      if (nrSlCtrlRxParams != 0)'
    s = replace(s, anchor, '''      // Record SINR before SCI filtering, including data without a decoded PSCCH.
      if (ivb::Enabled ())
        {
          ivb::AirTag air;
          bool tagged = params->packetBurst->GetNPackets () > 0 &&
            (*params->packetBurst->Begin ())->PeekPacketTag (air);
          auto stats = GetSinrStats (m_slSinrPerceived.at (i), m_slRxSigParamInfo.at (i).rbBitmap);
          std::ostringstream rb;
          for (auto r : m_slRxSigParamInfo.at (i).rbBitmap) rb << r << ':';
          auto& f = ivb::File ("phy_candidates.csv", "time_ns,tx_time_ns,channel,tx_node,rx_node,payload_hash,tagged,rb,sinr_linear,sinr_min_linear,sinr_db,sinr_ge_10db");
          f << Simulator::Now ().GetNanoSeconds () << ',' << air.time << ','
            << (nrSlCtrlRxParams ? "PSCCH" : "PSSCH") << ',' << params->nodeId << ','
            << GetDevice ()->GetNode ()->GetId () << ',' << air.hash << ',' << tagged
            << ',' << rb.str () << ',' << stats.sinrAvg << ',' << stats.sinrMin << ','
            << 10 * std::log10 (stats.sinrAvg) << ',' << (stats.sinrAvg >= 10.0) << '\\n';
        }

''' + anchor)
    start = s.index('NrSpectrumPhy::RxSlPssch (')
    before, tail = s[:start], s[start:]
    anchor = '''      if (itTb == m_slTransportBlocks.end ())
        {
          continue;
        }'''
    tail = replace(tail, anchor, '''      if (itTb == m_slTransportBlocks.end ())
        {
          if (ivb::Enabled ())
            {
              auto params = m_slRxSigParamInfo.at (pktIndex).params;
              ivb::AirTag air;
              (*params->packetBurst->Begin ())->PeekPacketTag (air);
              auto& f = ivb::File ("phy_skips.csv", "time_ns,tx_time_ns,tx_node,rx_node,payload_hash,reason");
              f << Simulator::Now ().GetNanoSeconds () << ',' << air.time << ','
                << params->nodeId << ',' << GetDevice ()->GetNode ()->GetId () << ','
                << air.hash << ",no_expected_tb\\n";
            }
          continue;
        }''')
    anchor = '''      if ((!m_slDataErrorModelEnabled || isPrevDecoded) && (!m_dropTbOnRbCollisionEnabled || isPrevDecoded))
        {
          continue;
        }'''
    tail = replace(tail, anchor, '''      if ((!m_slDataErrorModelEnabled || isPrevDecoded) && (!m_dropTbOnRbCollisionEnabled || isPrevDecoded))
        {
          if (ivb::Enabled ())
            {
              auto params = m_slRxSigParamInfo.at (tbIt.second.pktIndex).params;
              ivb::AirTag air;
              (*params->packetBurst->Begin ())->PeekPacketTag (air);
              auto& f = ivb::File ("phy_skips.csv", "time_ns,tx_time_ns,tx_node,rx_node,payload_hash,reason");
              f << Simulator::Now ().GetNanoSeconds () << ',' << air.time << ','
                << params->nodeId << ',' << GetDevice ()->GetNode ()->GetId () << ','
                << air.hash << ',' << (isPrevDecoded ? "harq_already_decoded" : "error_model_disabled") << '\\n';
            }
          continue;
        }''')
    s = before + tail
    return s

def example(s):
    s = '#include "../model/TxTracker/ivb-diagnostics.h"\n' + s
    anchor = '\nvoid\nGetSlBitmapFromString'
    callbacks = '''
void IvbCtrlTrace (uint32_t rxNode, SlRxCtrlPacketTraceParams p)
{
  if (!ivb::Enabled ()) return;
  auto& f = ivb::File ("phy_decisions.csv", "time_ns,channel,rx_node,tx_rnti,rx_rnti,frame,subframe,slot,rb_start,rb_end,mcs,tb_size,rv,ndi,sinr_linear,sinr_min_linear,tbler,tbler_sci2,corrupt,sci2_corrupt");
  f << Simulator::Now ().GetNanoSeconds () << ",PSCCH," << rxNode << ',' << p.m_txRnti
    << ',' << p.m_rnti << ',' << p.m_frameNum << ',' << +p.m_subframeNum << ',' << +p.m_slotNum
    << ',' << p.m_rbStart << ',' << p.m_rbEnd << ',' << +p.m_mcs << ',' << p.m_tbSize
    << ",-1,-1," << p.m_sinr << ',' << p.m_sinrMin << ',' << p.m_tbler << ",nan,"
    << p.m_corrupt << ",-1\\n";
}
void IvbDataTrace (uint32_t rxNode, SlRxDataPacketTraceParams p)
{
  if (!ivb::Enabled ()) return;
  auto& f = ivb::File ("phy_decisions.csv", "time_ns,channel,rx_node,tx_rnti,rx_rnti,frame,subframe,slot,rb_start,rb_end,mcs,tb_size,rv,ndi,sinr_linear,sinr_min_linear,tbler,tbler_sci2,corrupt,sci2_corrupt");
  f << Simulator::Now ().GetNanoSeconds () << ",PSSCH," << rxNode << ',' << p.m_txRnti
    << ',' << p.m_rnti << ',' << p.m_frameNum << ',' << +p.m_subframeNum << ',' << +p.m_slotNum
    << ',' << p.m_rbStart << ',' << p.m_rbEnd << ',' << +p.m_mcs << ',' << p.m_tbSize
    << ',' << +p.m_rv << ',' << +p.m_ndi << ',' << p.m_sinr << ',' << p.m_sinrMin
    << ',' << p.m_tbler << ',' << p.m_tblerSci2 << ',' << p.m_corrupt << ',' << p.m_sci2Corrupted << '\\n';
}
'''
    s = replace(s, anchor, callbacks + anchor)
    anchor = '  // When all the configuration is done, explicitly call UpdateConfig ()'
    s = replace(s, anchor, '''  if (ivb::Enabled ())
    for (auto d = allSlUesNetDeviceContainer.Begin (); d != allSlUesNetDeviceContainer.End (); ++d)
      {
        auto phy = DynamicCast<NrUeNetDevice> (*d)->GetPhy (0)->GetSpectrumPhy ();
        NS_ABORT_MSG_UNLESS (phy->TraceConnectWithoutContext ("RxPscchTraceUe",
          MakeBoundCallback (&IvbCtrlTrace, (*d)->GetNode ()->GetId ())), "PSCCH trace missing");
        NS_ABORT_MSG_UNLESS (phy->TraceConnectWithoutContext ("RxPsschTraceUe",
          MakeBoundCallback (&IvbDataTrace, (*d)->GetNode ()->GetId ())), "PSSCH trace missing");
      }

''' + anchor)
    anchor = '    if (type != NodeType::INTERFERING)'
    s = replace(s, anchor, '''    if (ivb::Enabled ())
      {
        auto& f = ivb::File ("nodes.csv", "time_ns,vehicle,node,technology,rnti");
        f << Simulator::Now ().GetNanoSeconds () << ',' << vehicleID << ','
          << netDevice->GetNode ()->GetId () << ',' << (type == NodeType::NR ? "NR-V2X" : "DSRC")
          << ',' << (nrDevice ? nrDevice->GetPhy (0)->GetRnti () : 0) << '\\n';
      }

''' + anchor)
    return s

def connection(s):
    s = '#include "../../automotive/model/TxTracker/ivb-diagnostics.h"\n' + s
    return replace(s, '  int send_statusCode = send(sionna_socket, str.c_str(), str.length(), 0);',
                   '''  std::string payload = str;
  if (ivb::Enabled () && str.rfind ("CALC_REQUEST_", 0) == 0)
    payload += ",DIAG_TIME_NS=" + std::to_string (Simulator::Now ().GetNanoSeconds ());
  int send_statusCode = send(sionna_socket, payload.c_str(), payload.length(), 0);''')

def traci(s):
    s = '#include "../../automotive/model/TxTracker/ivb-diagnostics.h"\n' + s
    s = replace(s, '            mob->SetPosition(Vector(pos.x, pos.y, m_altitude));',
        '            double ivbAltitude = ivb::AntennaHeight (node_ID, m_altitude);\n'
        '            mob->SetPosition(Vector(pos.x, pos.y, ivbAltitude));')
    return replace(s, '              Vector pos_for_sionna = Vector(pos.x, pos.y, m_altitude);',
        '              Vector pos_for_sionna = Vector(pos.x, pos.y, ivbAltitude);')

def main():
    p = argparse.ArgumentParser(); p.add_argument('root', type=Path)
    p.add_argument('--restore', action='store_true'); args = p.parse_args()
    targets = {
        'src/automotive/model/TxTracker/txTracker.cc': tracker,
        'src/nr/model/nr-spectrum-phy.cc': nr,
        'src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc': example,
        'src/sionna/model/sionna-connection-handler.cc': connection,
        'src/traci/model/traci-client.cc': traci,
    }
    backup = HERE / 'backup'; backup.mkdir(exist_ok=True)
    manifest_path = HERE / 'patch-manifest.json'
    previous = {v['path']: v for v in json.loads(manifest_path.read_text())} if manifest_path.exists() else {}
    history = HERE / 'manifests'; history.mkdir(exist_ok=True)
    if manifest_path.exists():
        data = manifest_path.read_bytes()
        (history / (hashlib.sha256(data).hexdigest() + '.json')).write_bytes(data)
    allowed = {}
    for old in history.glob('*.json'):
        for v in json.loads(old.read_text()):
            allowed.setdefault(v['path'], set()).add(v['after_sha256'])
    manifest = []
    # Prepare every transformed file before changing anything.
    updates = []
    for name, transform in targets.items():
        f = args.root / name; b = backup / name
        current = f.read_text()
        if args.restore:
            if not b.exists(): raise RuntimeError(f'No backup: {b}')
            if current != b.read_text() and hashlib.sha256(current.encode()).hexdigest() != previous.get(name, {}).get('after_sha256'):
                raise RuntimeError(f'Unexpected source changes; preserving them: {f}')
            updates.append((f, b.read_text())); continue
        original = b.read_text() if b.exists() else current
        patched = transform(original)
        if current not in (original, patched):
            if hashlib.sha256(current.encode()).hexdigest() not in allowed.get(name, set()):
                raise RuntimeError(f'Unexpected source changes; preserving them: {f}')
        b.parent.mkdir(parents=True, exist_ok=True)
        if not b.exists(): b.write_text(original)
        manifest.append({'path': name, 'before_sha256': hashlib.sha256(original.encode()).hexdigest(),
                         'after_sha256': hashlib.sha256(patched.encode()).hexdigest()})
        if current != patched: updates.append((f, patched))
    for f, content in updates: f.write_text(content)
    if not args.restore:
        shutil.copy2(HERE / 'ivb-diagnostics.h', args.root / 'src/automotive/model/TxTracker/ivb-diagnostics.h')
        if manifest: (HERE / 'patch-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        patch = ''.join(''.join(difflib.unified_diff((backup / n).read_text().splitlines(True),
            (args.root / n).read_text().splitlines(True), fromfile='a/' + n, tofile='b/' + n)) for n in targets)
        (HERE / 'diagnostics.patch').write_text(patch)
    print('restored' if args.restore else 'patched', len(updates), 'files')

if __name__ == '__main__': main()
