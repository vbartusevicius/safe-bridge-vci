#include "safebridge/UdsObdCodec.hpp"

#include <cstring>

namespace safebridge {

namespace {

constexpr char kHexDigits[16] = {'0', '1', '2', '3', '4', '5', '6', '7',
                                 '8', '9', 'A', 'B', 'C', 'D', 'E', 'F'};
constexpr char kDtcPrefix[4] = {'P', 'C', 'B', 'U'};

}  // namespace

size_t UdsObdCodec::encodeDiagnosticSessionControl(uint8_t session_type, uint8_t* out, size_t cap) {
  if (out == nullptr || cap < 2U) {
    return 0U;
  }
  out[0] = kSidDiagSessionControl;
  out[1] = session_type;
  return 2U;
}

size_t UdsObdCodec::encodeTesterPresent(bool suppress_pos_rsp, uint8_t* out, size_t cap) {
  if (out == nullptr || cap < 2U) {
    return 0U;
  }
  out[0] = kSidTesterPresent;
  out[1] = suppress_pos_rsp ? kSubTesterPresentSuppressPosRsp : kSubTesterPresentReply;
  return 2U;
}

size_t UdsObdCodec::encodeRoutineControl(uint8_t subfunction, uint16_t routine_id,
                                         const uint8_t* option_record, size_t option_len,
                                         uint8_t* out, size_t cap) {
  if (out == nullptr || (option_len > 0U && option_record == nullptr) || cap < 4U + option_len) {
    return 0U;
  }
  if (subfunction != kSubRoutineStart && subfunction != kSubRoutineStop &&
      subfunction != kSubRoutineRequestResults) {
    return 0U;
  }
  out[0] = kSidRoutineControl;
  out[1] = subfunction;
  out[2] = static_cast<uint8_t>((routine_id >> 8U) & 0xFFU);
  out[3] = static_cast<uint8_t>(routine_id & 0xFFU);
  if (option_len > 0U) {
    std::memcpy(out + 4U, option_record, option_len);
  }
  return 4U + option_len;
}

bool UdsObdCodec::decodeRoutineControlResponse(const uint8_t* resp, size_t len,
                                               RoutineControlResponse* out) {
  if (resp == nullptr || out == nullptr || len < 4U || resp[0] != 0x71U) {
    return false;
  }
  out->subfunction = resp[1];
  out->routine_id = static_cast<uint16_t>((static_cast<uint16_t>(resp[2]) << 8U) | resp[3]);
  out->status_record = (len > 4U) ? (resp + 4U) : nullptr;
  out->status_len = len - 4U;
  return true;
}

bool UdsObdCodec::isResponsePending(const uint8_t* resp, size_t len, uint8_t expected_sid) {
  return resp != nullptr && len >= 3U && resp[0] == kSidNegativeResponse &&
         resp[1] == expected_sid && resp[2] == kNrcResponsePending;
}

size_t UdsObdCodec::encodeReadDid(uint16_t did, uint8_t* out, size_t cap) {
  if (out == nullptr || cap < 3U) {
    return 0U;
  }
  out[0] = kSidReadDid;
  out[1] = static_cast<uint8_t>((did >> 8U) & 0xFFU);
  out[2] = static_cast<uint8_t>(did & 0xFFU);
  return 3U;
}

size_t UdsObdCodec::encodeClearAllDtcs(uint8_t* out, size_t cap) {
  if (out == nullptr || cap < 4U) {
    return 0U;
  }
  out[0] = kSidClearDtc;
  out[1] = 0xFFU;
  out[2] = 0xFFU;
  out[3] = 0xFFU;
  return 4U;
}

size_t UdsObdCodec::encodeObdOnUdsReadDtcs(uint8_t functional_group, uint8_t status_mask,
                                           uint8_t* out, size_t cap) {
  if (out == nullptr || cap < 5U) {
    return 0U;
  }
  out[0] = kSidReadDtcInfo;
  out[1] = kSubReportWwhObdDtcByMask;
  out[2] = functional_group;  // e.g. 0x33 emissions, 0x34 ZEVonUDS propulsion/HV battery
  out[3] = status_mask;
  out[4] = 0xFFU;  // All severity classes
  return 5U;
}

void UdsObdCodec::formatDtcCode(uint16_t raw_dtc, char out[6]) {
  out[0] = kDtcPrefix[(raw_dtc >> 14U) & 0x03U];
  out[1] = kHexDigits[(raw_dtc >> 12U) & 0x03U];
  out[2] = kHexDigits[(raw_dtc >> 8U) & 0x0FU];
  out[3] = kHexDigits[(raw_dtc >> 4U) & 0x0FU];
  out[4] = kHexDigits[raw_dtc & 0x0FU];
  out[5] = '\0';
}

size_t UdsObdCodec::decodeUdsDtcResponse(const uint8_t* resp, size_t len, DecodedDtc* out_dtcs,
                                         size_t max_dtcs) {
  if (resp == nullptr || out_dtcs == nullptr || len < 3U || resp[0] != 0x59U) {
    return 0U;
  }
  const uint8_t sub = resp[1];
  size_t offset = 0U;
  size_t stride = 4U;
  if (sub == kSubReportDtcByStatusMask) {
    offset = 3U;  // [0x59, 0x02, availMask, dtcHi, dtcMid, dtcLo(FTB), status...]
    stride = 4U;
  } else if (sub == kSubReportWwhObdDtcByMask) {
    offset = 5U;  // [0x59, 0x42, group, availMask, sevMask, sevByte, dtcHi, dtcMid, dtcLo, status...]
    stride = 5U;
  } else if (sub == kSubReportDtcByReadinessGroup) {
    offset = 5U;  // [0x59, 0x56, group, availMask, formatId, dtcHi, dtcMid, dtcLo, status...]
    stride = 4U;
  } else {
    return 0U;
  }

  size_t count = 0U;
  while (offset + stride <= len && count < max_dtcs) {
    const size_t dtc_base = (stride == 5U) ? (offset + 1U) : offset;
    const uint16_t raw_dtc =
        static_cast<uint16_t>((static_cast<uint16_t>(resp[dtc_base]) << 8U) | resp[dtc_base + 1U]);
    formatDtcCode(raw_dtc, out_dtcs[count].code);
    out_dtcs[count].failure_type_byte = resp[dtc_base + 2U];
    out_dtcs[count].status_mask = resp[dtc_base + 3U];
    ++count;
    offset += stride;
  }
  return count;
}

}  // namespace safebridge
