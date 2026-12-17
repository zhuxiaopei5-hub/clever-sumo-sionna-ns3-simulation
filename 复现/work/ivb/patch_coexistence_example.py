#!/usr/bin/env python3
"""Patch v2v-coexistence-80211p-nrv2x.cc for the Section IV-B experiments.

Upstream hard-codes interference=false and writes logs to fixed paths without
a per-packet key. This adds command-line switches and logs the message type and
generation time so receptions can be matched across runs for the DR metric.
"""
import sys
from pathlib import Path

path = Path(sys.argv[1])
text = path.read_text()

MARKER = "IV-B experiment patch"
if MARKER in text:
    sys.exit("already patched")


def replace(old, new, count):
    global text
    found = text.count(old)
    if found != count:
        sys.exit(f"expected {count} of {old!r}, found {found}")
    text = text.replace(old, new)


replace(
    "bool use_sionna = false;",
    "bool use_sionna = false;\n"
    f"// {MARKER}: output locations set from the command line\n"
    'std::string g_rx_log = "src/sinr_ni.csv";\n'
    'std::string g_prr_prefix = "src/prr_latency_ns3_coexistence";',
    1,
)
replace('camFileHeader("src/sinr_ni.csv")', "camFileHeader(g_rx_log)", 1)
replace('cpmFileHeader("src/sinr_ni.csv")', "cpmFileHeader(g_rx_log)", 1)
replace('camFile.open("src/sinr_ni.csv"', "camFile.open(g_rx_log", 1)
replace('cpmFile.open("src/sinr_ni.csv"', "cpmFile.open(g_rx_log", 1)
replace('"time,rx,tx,', '"time,msg,gen,rx,tx,', 2)
replace(
    'camFile << time << ","',
    'camFile << time << ",CAM," << asn1cpp::getField(cam->cam.generationDeltaTime, long) << ","',
    1,
)
replace(
    'cpmFile << time << ","',
    'cpmFile << time << ",CPM," << asn1cpp::getField(cpm->payload.managementContainer.referenceTime, long) << ","',
    1,
)
replace(
    'file.open("src/prr_latency_ns3_coexistence_nrv2x.csv"',
    'file.open(g_prr_prefix + "_nrv2x.csv"',
    1,
)
replace(
    'file.open("src/prr_latency_ns3_coexistence_11p.csv"',
    'file.open(g_prr_prefix + "_11p.csv"',
    1,
)
replace(
    '  cmd.AddValue ("sionna", "Enable SIONNA usage", sionna);',
    '  cmd.AddValue ("sionna", "Enable SIONNA usage", sionna);\n'
    '  cmd.AddValue ("interference", "Enable the TxTracker coexistence module", interference);\n'
    '  cmd.AddValue ("rx-log", "Per-packet reception log (CSV)", g_rx_log);\n'
    '  cmd.AddValue ("prr-prefix", "Prefix of the per-node PRR files", g_prr_prefix);',
    1,
)

path.write_text(text)
print("patched", path)
