#include "safebridge/DoipFrame.hpp"

#include <cstring>

namespace safebridge {

bool DoipFrame::encodeHeader(const DoipHeader& hdr, uint8_t out[kHeaderSize]) {
  if (out == nullptr) {
    return false;
  }
  out[0] = hdr.protocol_version;
  out[1] = static_cast<uint8_t>(~hdr.protocol_version);
  out[2] = static_cast<uint8_t>((hdr.payload_type >> 8U) & 0xFFU);
  out[3] = static_cast<uint8_t>(hdr.payload_type & 0xFFU);
  out[4] = static_cast<uint8_t>((hdr.payload_length >> 24U) & 0xFFU);
  out[5] = static_cast<uint8_t>((hdr.payload_length >> 16U) & 0xFFU);
  out[6] = static_cast<uint8_t>((hdr.payload_length >> 8U) & 0xFFU);
  out[7] = static_cast<uint8_t>(hdr.payload_length & 0xFFU);
  return true;
}

bool DoipFrame::decodeHeader(const uint8_t in[kHeaderSize], DoipHeader* out) {
  if (in == nullptr || out == nullptr) {
    return false;
  }
  if (static_cast<uint8_t>(in[0] ^ in[1]) != 0xFFU) {
    return false;
  }
  out->protocol_version = in[0];
  out->payload_type = static_cast<uint16_t>((static_cast<uint16_t>(in[2]) << 8U) | in[3]);
  out->payload_length = (static_cast<uint32_t>(in[4]) << 24U) |
                        (static_cast<uint32_t>(in[5]) << 16U) |
                        (static_cast<uint32_t>(in[6]) << 8U) | static_cast<uint32_t>(in[7]);
  return true;
}

size_t DoipFrame::encodeDiagnosticMessage(uint8_t version, uint16_t source_addr,
                                          uint16_t target_addr, const uint8_t* uds_payload,
                                          size_t uds_len, uint8_t* out, size_t cap) {
  if (uds_payload == nullptr || out == nullptr || uds_len == 0U) {
    return 0U;
  }
  const size_t total = kHeaderSize + 4U + uds_len;
  if (cap < total) {
    return 0U;
  }
  const DoipHeader hdr{version, kTypeDiagnosticMsg, static_cast<uint32_t>(4U + uds_len)};
  encodeHeader(hdr, out);
  out[8] = static_cast<uint8_t>((source_addr >> 8U) & 0xFFU);
  out[9] = static_cast<uint8_t>(source_addr & 0xFFU);
  out[10] = static_cast<uint8_t>((target_addr >> 8U) & 0xFFU);
  out[11] = static_cast<uint8_t>(target_addr & 0xFFU);
  std::memcpy(out + 12U, uds_payload, uds_len);
  return total;
}

}  // namespace safebridge
