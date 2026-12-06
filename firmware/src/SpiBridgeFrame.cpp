#include "safebridge/SpiBridgeFrame.hpp"

#include <cstring>

#include "safebridge/SnapshotVault.hpp"

namespace safebridge {

size_t SpiBridgeFrame::encode(const SpiBridgeHeader& hdr, const uint8_t* payload, uint8_t* out,
                              size_t cap) {
  if (out == nullptr || hdr.payload_len > kMaxPayloadBytes) {
    return 0U;
  }
  if (hdr.payload_len > 0U && payload == nullptr) {
    return 0U;
  }
  const size_t total = kOverheadBytes + hdr.payload_len;
  if (cap < total) {
    return 0U;
  }

  out[0] = kSync0;
  out[1] = kSync1;
  out[2] = hdr.version;
  out[3] = static_cast<uint8_t>(hdr.msg_type);
  out[4] = static_cast<uint8_t>(hdr.seq & 0xFFU);
  out[5] = static_cast<uint8_t>((hdr.seq >> 8U) & 0xFFU);
  out[6] = static_cast<uint8_t>(hdr.payload_len & 0xFFU);
  out[7] = static_cast<uint8_t>((hdr.payload_len >> 8U) & 0xFFU);
  if (hdr.payload_len > 0U) {
    std::memcpy(out + kHeaderBytes, payload, hdr.payload_len);
  }

  const uint32_t crc = SnapshotVault::crc32(out, kHeaderBytes + hdr.payload_len);
  const size_t crc_off = kHeaderBytes + hdr.payload_len;
  out[crc_off] = static_cast<uint8_t>(crc & 0xFFU);
  out[crc_off + 1U] = static_cast<uint8_t>((crc >> 8U) & 0xFFU);
  out[crc_off + 2U] = static_cast<uint8_t>((crc >> 16U) & 0xFFU);
  out[crc_off + 3U] = static_cast<uint8_t>((crc >> 24U) & 0xFFU);
  return total;
}

bool SpiBridgeFrame::decode(const uint8_t* frame, size_t frame_len, SpiBridgeHeader* out_hdr,
                            const uint8_t** out_payload) {
  if (frame == nullptr || out_hdr == nullptr || frame_len < kOverheadBytes) {
    return false;
  }
  if (frame[0] != kSync0 || frame[1] != kSync1 || frame[2] != kProtocolVersion) {
    return false;
  }
  const uint16_t plen = static_cast<uint16_t>(frame[6] | (static_cast<uint16_t>(frame[7]) << 8U));
  if (plen > kMaxPayloadBytes || frame_len != kOverheadBytes + plen) {
    return false;
  }
  const size_t crc_off = kHeaderBytes + plen;
  const uint32_t expected_crc = SnapshotVault::crc32(frame, crc_off);
  const uint32_t wire_crc = static_cast<uint32_t>(frame[crc_off]) |
                            (static_cast<uint32_t>(frame[crc_off + 1U]) << 8U) |
                            (static_cast<uint32_t>(frame[crc_off + 2U]) << 16U) |
                            (static_cast<uint32_t>(frame[crc_off + 3U]) << 24U);
  if (expected_crc != wire_crc) {
    return false;
  }

  out_hdr->version = frame[2];
  out_hdr->msg_type = static_cast<SpiMsgType>(frame[3]);
  out_hdr->seq = static_cast<uint16_t>(frame[4] | (static_cast<uint16_t>(frame[5]) << 8U));
  out_hdr->payload_len = plen;
  if (out_payload != nullptr) {
    *out_payload = (plen > 0U) ? (frame + kHeaderBytes) : nullptr;
  }
  return true;
}

}  // namespace safebridge
