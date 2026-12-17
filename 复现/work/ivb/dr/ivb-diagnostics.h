#ifndef IVB_DIAGNOSTICS_H
#define IVB_DIAGNOSTICS_H
#include "ns3/simulator.h"
#include "ns3/tag.h"
#include "ns3/packet.h"
#include "ns3/packet-burst.h"
#include <cstdlib>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <map>
#include <memory>
#include <sstream>
#include <vector>
namespace ns3 { namespace ivb {
inline bool Enabled () { return std::getenv ("IVB_DIAG_DIR") != nullptr; }
inline double AntennaHeight (const std::string& vehicle, double fallback) {
  const char* setting = std::getenv ("IVB_ANTENNA_HEIGHTS");
  if (!setting) return fallback;
  std::istringstream stream (setting); std::string item;
  while (std::getline (stream, item, ',')) {
    auto colon = item.find (':');
    if (colon != std::string::npos && item.substr (0, colon) == vehicle)
      return std::stod (item.substr (colon + 1));
  }
  return fallback;
}
inline std::ostream& File (const std::string& name, const std::string& header) {
  static std::map<std::string, std::unique_ptr<std::ofstream>> files;
  auto& f = files[name];
  if (!f) {
    const char* dir = std::getenv ("IVB_DIAG_DIR");
    NS_ABORT_MSG_IF (!dir, "IVB_DIAG_DIR missing");
    f.reset (new std::ofstream (std::string (dir) + "/" + name, std::ios::app));
    NS_ABORT_MSG_IF (!*f, "Cannot open diagnostic output " << name);
    if (f->tellp () == 0) *f << header << '\n';
    *f << std::setprecision (17);
  }
  return *f;
}
inline uint64_t Fingerprint (Ptr<const PacketBurst> burst) {
  uint64_t h = 14695981039346656037ULL;
  for (auto p = burst->Begin (); p != burst->End (); ++p) {
    std::vector<uint8_t> data ((*p)->GetSize ());
    (*p)->CopyData (data.data (), data.size ());
    for (auto b : data) { h ^= b; h *= 1099511628211ULL; }
    h ^= data.size (); h *= 1099511628211ULL;
  }
  return h;
}
// Attached only to copies sent through the spectrum channel; no packet bytes or RNG change.
class AirTag : public Tag {
public:
  int64_t time = 0;
  uint64_t hash = 0;
  static TypeId GetTypeId () {
    static TypeId t = TypeId ("ns3::IvbAirTag").SetParent<Tag> ().AddConstructor<AirTag> ();
    return t;
  }
  TypeId GetInstanceTypeId () const override { return GetTypeId (); }
  uint32_t GetSerializedSize () const override { return 16; }
  void Serialize (TagBuffer b) const override { b.WriteU64 (time); b.WriteU64 (hash); }
  void Deserialize (TagBuffer b) override { time = b.ReadU64 (); hash = b.ReadU64 (); }
  void Print (std::ostream& o) const override { o << time << ':' << hash; }
};
inline Ptr<PacketBurst> TagBurst (Ptr<PacketBurst> burst) {
  auto copy = burst->Copy ();
  AirTag tag; tag.time = Simulator::Now ().GetNanoSeconds (); tag.hash = Fingerprint (burst);
  for (auto p = copy->Begin (); p != copy->End (); ++p) {
    AirTag old; (*p)->RemovePacketTag (old); (*p)->AddPacketTag (tag);
  }
  return copy;
}
inline void Interference (const std::string& direction, const std::string& tx,
                         const std::string& rx, double pathLoss, double power,
                         const std::string& kind, double threshold, bool included,
                         int64_t duration, const std::string& spectrum) {
  if (!Enabled ()) return;
  auto& f = File ("interference.csv", "time_ns,direction,tx,rx,path_loss_db,rx_power_dbm,threshold_kind,threshold,included,duration_ns,spectrum");
  f << Simulator::Now ().GetNanoSeconds () << ',' << direction << ',' << tx << ',' << rx
    << ',' << std::abs (pathLoss) << ',' << power << ',' << kind << ',' << threshold
    << ',' << included << ',' << duration << ',' << spectrum << '\n';
}
}}
#endif
