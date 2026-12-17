#!/usr/bin/env python3
"""Revise the known diagnostic tree, preserving all previous results and source backups."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent


def replace(s, old, new):
    if s.count(old) != 1:
        raise ValueError(f'Expected one anchor, got {s.count(old)}: {old[:120]}')
    return s.replace(old, new)


def wifi(s):
    s = '#include "../../automotive/model/TxTracker/ivb-diagnostics.h"\n' + s
    s = replace(s, '''          auto& tracker = TxTracker::GetInstance();
          tracker.AddInterferenceFrom11p (sender, receiverMobility, m_loss, m_delay, copy->GetTxDuration());
''', '')
    return replace(s, '  NS_ASSERT (senderMobility != 0);', '''  NS_ASSERT (senderMobility != 0);
  // Cross-RAT dispatch belongs to the physical transmission, not the Wi-Fi RX loop.
  std::string ivbMessage;
  if (ivb::Enabled ())
    for (std::size_t p = 0; p < ppdu->GetPsdu ()->GetNMpdus (); ++p)
      {
        auto key = ivb::MessageKey (ppdu->GetPsdu ()->GetPayload (p));
        if (key.empty ()) { ivbMessage.clear (); break; }
        if (p) ivbMessage += ";";
        ivbMessage += key;
      }
  ivb::TxScope ivbTransmission ("DSRC-to-NR", sender->GetDevice ()->GetNode ()->GetId (),
    ppdu->GetTxDuration (), ivbMessage,
    ivb::Enabled () ? ivb::PacketFingerprint (ppdu->GetPsdu ()->GetPacket ()) : 0);
  TxTracker::GetInstance ().AddInterferenceFrom11p (sender, senderMobility, m_loss, m_delay,
    ppdu->GetTxDuration ());''')


def spectrum(s):
    s = '#include "../../automotive/model/TxTracker/ivb-diagnostics.h"\n' + s
    s = replace(s, '''              Ptr<SpectrumValue> wifiSignal = Create<SpectrumValue>((this->m_txSpectrumModelInfoMap.begin())->second.m_txSpectrumModel);
              auto& tracker = TxTracker::GetInstance();
              tracker.AddInterferenceFromCV2X(txParams->txPhy->GetDevice(), txParams->psd, m_propagationLoss, txParams->duration);
''', '')
    return replace(s, '  NS_ASSERT (txParams->psd);', '''  NS_ASSERT (txParams->psd);
  // Dispatch independently of same-RAT receiver count, converters and MaxLossDb filtering.
  if (txParams->txPhy->GetDevice () && m_propagationLoss)
    {
      ivb::TxScope ivbTransmission ("NR-to-DSRC", txParams->txPhy->GetDevice ()->GetNode ()->GetId (),
        txParams->duration);
      TxTracker::GetInstance ().AddInterferenceFromCV2X (txParams->txPhy->GetDevice (),
        txParams->psd, m_propagationLoss, txParams->duration);
    }''')


def tracker(s):
    return replace(s, '  // NS_ASSERT_MSG (found, "NetDevice not found in TxTracker.");',
        '  // Only registered NR transmitters belong to this coexistence tracker.\n  if (!found) return;')


def facilities(s, kind):
    s = '#include "../TxTracker/ivb-diagnostics.h"\n' + s
    anchor = '    packet = Create<Packet> ((uint8_t*) encode_result.c_str(), encode_result.size());'
    return replace(s, anchor, anchor + f'\n    ivb::MarkMessage (packet, m_station_id, {kind});')


def example(s):
    s = replace(s, 'double centralFrequencyBandSl = 5.89e9;', 'double centralFrequencyBandSl = 5.9e9;')
    s = replace(s, 'uint16_t slMaxTxTransNumPssch = 5;', 'uint16_t slMaxTxTransNumPssch = 3;')
    s = replace(s, '  YansWifiPhyHelper wifiPhy;', '''  YansWifiPhyHelper wifiPhy;
  wifiPhy.Set ("ChannelSettings", StringValue ("{180, 10, BAND_5GHZ, 0}"));''')
    s = replace(s, '''  SHUTDOWN_FCN shutdownWifiNode = [] (Ptr<Node> exNode, std::string vehicleID)
  {''', '''  SHUTDOWN_FCN shutdownWifiNode = [] (Ptr<Node> exNode, std::string vehicleID)
  {
    if (ivb::Enabled ())
      ivb::File ("vehicle_exits.csv", "time_ns,vehicle")
        << Simulator::Now ().GetNanoSeconds () << ',' << vehicleID << '\\n';''')
    anchor = '  NetDeviceContainer devices = wifi80211p.Install (wifiPhy, wifi80211pMac, wifiNodes);'
    return replace(s, anchor, anchor + '''
  if (ivb::Enabled ())
    {
      auto& f = ivb::File ("paper_parameters.csv", "component,key,value");
      f << "NR,frequency_hz," << centralFrequencyBandSl << "\\nNR,bandwidth_mhz,10\\n"
        << "NR,numerology," << +numerologyBwpSl << "\\nNR,mcs," << +mcs << "\\n"
        << "NR,max_pssch_transmissions," << slMaxTxTransNumPssch << "\\n"
        << "NR,max_reserved_resources," << slMaxNumPerReserve << "\\n"
        << "NR,reservation_period_ms," << reservationPeriod << "\\n"
        << "NR,rsrp_threshold_dbm," << slThresPsschRsrp << "\\nNR,sensing_enabled," << enableSensing << "\\n"
        << "common,tx_power_dbm," << txPower << "\\ncommon,sensitivity_dbm," << sensitivity << "\\n";
      for (auto d = devices.Begin (); d != devices.End (); ++d)
        {
          auto phy = DynamicCast<WifiNetDevice> (*d)->GetPhy ();
          NS_ABORT_MSG_UNLESS (phy->GetFrequency () == 5900 && phy->GetChannelWidth () == 10,
            "Wi-Fi is not on the intended 5.9 GHz / 10 MHz channel");
          f << "WiFi,frequency_mhz," << phy->GetFrequency () << "\\n";
        }
    }
''')


TARGETS = {
    'src/wifi/model/yans-wifi-channel.cc': wifi,
    'src/spectrum/model/multi-model-spectrum-channel.cc': spectrum,
    'src/automotive/model/TxTracker/txTracker.cc': tracker,
    'src/automotive/model/Facilities/caBasicService.cc': lambda s: facilities(s, 1),
    'src/automotive/model/Facilities/cpBasicService.cc': lambda s: facilities(s, 2),
    'src/automotive/examples/v2v-coexistence-80211p-nrv2x.cc': example,
}


def main():
    p = argparse.ArgumentParser(); p.add_argument('root', type=Path)
    p.add_argument('--restore', action='store_true'); args = p.parse_args()
    manifest_path = HERE / 'patch-manifest.json'
    previous = {r['path']: r for r in json.loads(manifest_path.read_text())} if manifest_path.exists() else {}
    history = HERE / 'manifests'; history.mkdir(exist_ok=True)
    if manifest_path.exists():
        content = manifest_path.read_bytes()
        (history / (hashlib.sha256(content).hexdigest() + '.json')).write_bytes(content)
    known = {}
    for old in history.glob('*.json'):
        for row in json.loads(old.read_text()):
            known.setdefault(row['path'], set()).add(row['after_sha256'])
    targets = dict(TARGETS)
    header = 'src/automotive/model/TxTracker/ivb-diagnostics.h'
    targets[header] = lambda _: (HERE / 'ivb-diagnostics.h').read_text()
    updates, manifest, diff = [], [], []
    for name, transform in targets.items():
        path, backup = args.root / name, HERE / 'backup' / name
        current = path.read_text()
        original = backup.read_text() if backup.exists() else current
        patched = transform(original)
        current_hash = hashlib.sha256(current.encode()).hexdigest()
        if current not in (original, patched) and current_hash not in known.get(name, set()):
            raise ValueError(f'Unexpected source changes, preserving {path}')
        if args.restore and not backup.exists(): raise ValueError(f'No backup: {backup}')
        updates.append((path, original if args.restore else patched, backup, original))
        manifest.append({'path': name, 'before_sha256': hashlib.sha256(original.encode()).hexdigest(),
            'after_sha256': hashlib.sha256(patched.encode()).hexdigest()})
        diff.extend(difflib.unified_diff(original.splitlines(True), patched.splitlines(True),
            fromfile='a/' + name, tofile='b/' + name))
    for path, content, backup, original in updates:
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.exists(): backup.write_text(original)
        if path.read_text() != content:
            path.write_text(content)
    if not args.restore:
        manifest_path.write_text(json.dumps(manifest, indent=2) + '\n')
        (HERE / 'fixed.patch').write_text(''.join(diff))
        export = HERE / 'patched-source'
        for path, _, _, _ in updates:
            destination = export / path.relative_to(args.root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
    print('restored' if args.restore else 'patched', len(updates), 'files')


if __name__ == '__main__': main()
