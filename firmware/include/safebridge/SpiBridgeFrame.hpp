#pragma once

#include <cstddef>
#include <cstdint>

namespace safebridge {

enum class SpiMsgType : uint8_t {
  TelemetrySnapshot = 0x01U,  // U1 -> U2: VBAT, ripple, speed, temp, WriteGuard state
  DtcScanRequest = 0x10U,     // U2 -> U1: Trigger OBD/UDS/OBDonUDS/ZEVonUDS scan
  DtcScanResult = 0x11U,      // U1 -> U2: Decoded DTC list
  VaultListReq = 0x20U,       // U2 -> U1: List 16 MB W25Q128 snapshots
  VaultReadChunk = 0x21U,     // U1 -> U2: Snapshot chunk for browser download
  VaultRollbackReq = 0x22U,   // U2 -> U1: Trigger verified rollback
  RelayMuxSet = 0x30U,        // U2 -> U1: Switch OBD-II K1-K3/U13 mode
  WorkflowExecute = 0x40U,    // U2 -> U1: Execute guided part-replacement workflow
  EthFrameToEsp = 0x50U,      // U1 -> U2: Optional L2 Ethernet frame to ESP32-S3 esp_netif
  EthFrameFromEsp = 0x51U,    // U2 -> U1: Optional ESP32-S3 TX L2 Ethernet frame
  EthLinkStatus = 0x52U,      // U1 -> U2: USB-C link state (up/down) & radio-off hint
  FlowReady = 0x53U,          // U2 -> U1: ESP_IRQ + ESP_HANDSHAKE credit on native FSPI SPI2 slave
  Ack = 0xF0U,
  Nack = 0xFFU,
};

struct SpiBridgeHeader {
  uint8_t version;
  SpiMsgType msg_type;
  uint16_t seq;
  uint16_t payload_len;
};

// Wire format: [0x53, 0x42 ("SB"), ver, type, seqLo, seqHi, lenLo, lenHi, payload..., crc32(4B LE)]
class SpiBridgeFrame {
 public:
  static constexpr uint8_t kSync0 = 0x53U;  // 'S'
  static constexpr uint8_t kSync1 = 0x42U;  // 'B'
  static constexpr uint8_t kProtocolVersion = 1U;
  static constexpr size_t kHeaderBytes = 8U;
  static constexpr size_t kTrailerBytes = 4U;
  static constexpr size_t kOverheadBytes = kHeaderBytes + kTrailerBytes;
  static constexpr size_t kEthMtuBytes = 1500U;
  static constexpr size_t kMaxEthFrameBytes = 1518U;
  static constexpr size_t kMaxPayloadBytes = 1536U;

  static size_t encode(const SpiBridgeHeader& hdr, const uint8_t* payload, uint8_t* out, size_t cap);
  static bool decode(const uint8_t* frame, size_t frame_len, SpiBridgeHeader* out_hdr,
                     const uint8_t** out_payload);
};

}  // namespace safebridge
