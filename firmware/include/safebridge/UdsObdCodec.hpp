#pragma once

#include <cstddef>
#include <cstdint>

namespace safebridge {

struct DecodedDtc {
  char code[6];  // e.g. "P0301\0"
  uint8_t failure_type_byte;
  uint8_t status_mask;

  constexpr bool isConfirmed() const { return (status_mask & 0x08U) != 0U; }
  constexpr bool isPending() const { return (status_mask & 0x04U) != 0U; }
  constexpr bool isMilOn() const { return (status_mask & 0x80U) != 0U; }
};

class UdsObdCodec {
 public:
  static constexpr uint8_t kSidDiagSessionControl = 0x10U;
  static constexpr uint8_t kSidClearDtc = 0x14U;
  static constexpr uint8_t kSidReadDtcInfo = 0x19U;
  static constexpr uint8_t kSidReadDid = 0x22U;
  static constexpr uint8_t kSidAuthentication = 0x29U;  // Legal OEM PKI pass-through only
  static constexpr uint8_t kSidWriteDid = 0x2EU;
  static constexpr uint8_t kSidRoutineControl = 0x31U;
  static constexpr uint8_t kSidNegativeResponse = 0x7FU;

  // OBDonUDS (SAE J1979-2) & ZEVonUDS (SAE J1979-3) ReadDTCInformation sub-functions
  static constexpr uint8_t kSubReportDtcByStatusMask = 0x02U;
  static constexpr uint8_t kSubReportWwhObdDtcByMask = 0x42U;
  static constexpr uint8_t kSubReportWwhObdDtcWithPermStatus = 0x55U;
  static constexpr uint8_t kSubReportDtcByReadinessGroup = 0x56U;

  static size_t encodeReadDid(uint16_t did, uint8_t* out, size_t cap);
  static size_t encodeClearAllDtcs(uint8_t* out, size_t cap);
  static size_t encodeObdOnUdsReadDtcs(uint8_t functional_group, uint8_t status_mask, uint8_t* out,
                                       size_t cap);

  // Decodes a 16-bit SAE J2012 DTC word (e.g., 0x0301 -> "P0301", 0xC100 -> "U0100")
  static void formatDtcCode(uint16_t raw_dtc, char out[6]);

  // Parses UDS 0x59 0x02 / 0x59 0x42 / 0x59 0x56 positive DTC responses
  static size_t decodeUdsDtcResponse(const uint8_t* resp, size_t len, DecodedDtc* out_dtcs,
                                     size_t max_dtcs);
};

}  // namespace safebridge
