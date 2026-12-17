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
// Observation-only identity: preserved by Packet copies and header operations.
// Generation time is simulator time, so it does not wrap like CAM's 16-bit field.
class MessageTag : public Tag {
public:
  uint64_t generated = 0;
  uint32_t station = 0;
  uint8_t kind = 0;
  static TypeId GetTypeId () {
    static TypeId t = TypeId ("ns3::IvbMessageTag").SetParent<Tag> ().AddConstructor<MessageTag> ();
    return t;
  }
  TypeId GetInstanceTypeId () const override { return GetTypeId (); }
  uint32_t GetSerializedSize () const override { return 13; }
  void Serialize (TagBuffer b) const override { b.WriteU64 (generated); b.WriteU32 (station); b.WriteU8 (kind); }
  void Deserialize (TagBuffer b) override { generated = b.ReadU64 (); station = b.ReadU32 (); kind = b.ReadU8 (); }
  void Print (std::ostream& o) const override { o << station << ':' << +kind << ':' << generated; }
};
inline void MarkMessage (Ptr<Packet> packet, uint32_t station, uint8_t kind) {
  if (!Enabled ()) return;
  MessageTag tag; tag.station = station; tag.kind = kind;
  tag.generated = Simulator::Now ().GetNanoSeconds ();
  packet->AddPacketTag (tag);
  uint64_t hash = 14695981039346656037ULL;
  std::vector<uint8_t> bytes (packet->GetSize ());
  packet->CopyData (bytes.data (), bytes.size ());
  for (auto b : bytes) { hash ^= b; hash *= 1099511628211ULL; }
  auto& f = File ("generated_messages.csv", "time_ns,message_id,station,message_kind,application_hash,size_bytes");
  f << tag.generated << ','; tag.Print (f);
  f << ',' << station << ',' << +kind << ',' << hash << ',' << packet->GetSize () << '\n';
}
inline std::string MessageKey (Ptr<const Packet> packet) {
  MessageTag tag;
  if (!packet->PeekPacketTag (tag)) return "";
  std::ostringstream out; tag.Print (out); return out.str ();
}
inline uint64_t PacketFingerprint (Ptr<const Packet> packet) {
  uint64_t h = 14695981039346656037ULL;
  std::vector<uint8_t> bytes (packet->GetSize ());
  packet->CopyData (bytes.data (), bytes.size ());
  for (auto b : bytes) { h ^= b; h *= 1099511628211ULL; }
  return h;
}
struct TxContext {
  uint64_t physical = 0;
  std::string message;
  uint32_t attempt = 0;
  uint64_t payload = 0;
};
inline TxContext& CurrentTx () { static TxContext context; return context; }
class TxScope {
  TxContext previous;
public:
  TxScope (const std::string& direction, uint32_t txNode, Time duration,
           const std::string& message = "", uint64_t payload = 0) : previous (CurrentTx ()) {
    if (!Enabled ()) return;
    static std::map<std::pair<std::string, uint32_t>, uint64_t> ordinals;
    static std::map<std::pair<uint32_t, std::string>, uint32_t> attempts;
    auto& c = CurrentTx ();
    c.physical = ++ordinals[std::make_pair (direction, txNode)];
    c.message = message; c.payload = payload;
    c.attempt = message.empty () ? 0 : attempts[std::make_pair (txNode, message)]++;
    auto& f = File ("dispatch.csv", "time_ns,direction,tx_node,physical_id,message_id,message_attempt,payload_hash,duration_ns");
    f << Simulator::Now ().GetNanoSeconds () << ',' << direction << ',' << txNode << ','
      << c.physical << ',' << c.message << ',' << c.attempt << ',' << c.payload << ','
      << duration.GetNanoSeconds () << '\n';
  }
  ~TxScope () { CurrentTx () = previous; }
};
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
  auto& f = File ("interference.csv", "time_ns,direction,tx,rx,path_loss_db,rx_power_dbm,threshold_kind,threshold,included,duration_ns,spectrum,physical_id,message_id,message_attempt,payload_hash");
  f << Simulator::Now ().GetNanoSeconds () << ',' << direction << ',' << tx << ',' << rx
    << ',' << std::abs (pathLoss) << ',' << power << ',' << kind << ',' << threshold
    << ',' << included << ',' << duration << ',' << spectrum << ',' << CurrentTx ().physical
    << ',' << CurrentTx ().message << ',' << CurrentTx ().attempt << ',' << CurrentTx ().payload << '\n';
}
}}
#endif
