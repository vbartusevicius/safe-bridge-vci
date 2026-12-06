#pragma once

#include <cstddef>
#include <cstdint>

namespace safebridge {

struct DoipHeader {
  uint8_t protocol_version;
  uint16_t payload_type;
  uint32_t payload_length;
};

class DoipFrame {
 public:
  static constexpr size_t kHeaderSize = 8U;
  static constexpr uint8_t kVersionIso2012 = 0x02U;
  static constexpr uint8_t kVersionIso2019 = 0x03U;
  static constexpr uint8_t kVersionIso2025 = 0x04U;
  static constexpr uint8_t kVersionDefault = 0xFFU;

  static constexpr uint16_t kTypeVehicleIdReq = 0x0001U;
  static constexpr uint16_t kTypeVehicleAnnounce = 0x0004U;
  static constexpr uint16_t kTypeRoutingActReq = 0x0005U;
  static constexpr uint16_t kTypeRoutingActResp = 0x0006U;
  static constexpr uint16_t kTypeAliveCheckReq = 0x0007U;
  static constexpr uint16_t kTypeAliveCheckResp = 0x0008U;
  static constexpr uint16_t kTypeDiagnosticMsg = 0x8001U;
  static constexpr uint16_t kTypeDiagnosticPosAck = 0x8002U;
  static constexpr uint16_t kTypeDiagnosticNegAck = 0x8003U;

  static constexpr uint16_t kPortTcpPlain = 13400U;
  static constexpr uint16_t kPortTcpTls = 3496U;

  static bool encodeHeader(const DoipHeader& hdr, uint8_t out[kHeaderSize]);
  static bool decodeHeader(const uint8_t in[kHeaderSize], DoipHeader* out);

  static size_t encodeDiagnosticMessage(uint8_t version, uint16_t source_addr, uint16_t target_addr,
                                        const uint8_t* uds_payload, size_t uds_len, uint8_t* out,
                                        size_t cap);

  static constexpr bool requiresTlsPort(uint8_t protocol_version) {
    return protocol_version >= kVersionIso2019 && protocol_version != kVersionDefault;
  }
};

}  // namespace safebridge
