#pragma once

#include <cstddef>
#include <cstdint>

namespace safebridge {

// Abstract SPI NOR flash interface matching Winbond W25Q256JVEIQ (32 MB, 4 KB sectors)
class FlashStorage {
 public:
  virtual ~FlashStorage() = default;
  virtual uint32_t capacityBytes() const = 0;
  virtual uint32_t sectorSizeBytes() const = 0;
  virtual bool read(uint32_t addr, uint8_t* dst, size_t len) const = 0;
  virtual bool eraseSector(uint32_t addr) = 0;
  virtual bool write(uint32_t addr, const uint8_t* src, size_t len) = 0;
};

struct SnapshotMetadata {
  uint32_t magic;
  uint16_t schema_version;
  uint16_t ecu_address;
  uint16_t block_id;
  uint16_t payload_len;
  uint32_t timestamp_s;
  uint32_t payload_crc32;
  uint32_t header_crc32;
  char vin[17];
  uint8_t reserved[3];
};

static_assert(sizeof(SnapshotMetadata) == 44U, "SnapshotMetadata wire layout must remain stable");

enum class VaultStatus : uint8_t {
  Ok = 0,
  InvalidArgument,
  StorageFull,
  FlashIoError,
  ReadbackMismatch,
  CorruptedRecord,
  NotFound,
};

class SnapshotVault {
 public:
  static constexpr uint32_t kMagic = 0x53425631U;  // "SBV1"
  static constexpr uint16_t kSchemaVersion = 1U;
  static constexpr size_t kMaxPayloadBytes = 3840U;  // Fits comfortably inside 4 KB sector w/ metadata

  explicit SnapshotVault(FlashStorage& flash);

  VaultStatus saveSnapshot(const char vin[17], uint16_t ecu_addr, uint16_t block_id,
                           uint32_t timestamp_s, const uint8_t* payload, size_t payload_len,
                           uint32_t* out_slot_index = nullptr);

  VaultStatus loadSnapshot(uint32_t slot_index, SnapshotMetadata* out_meta, uint8_t* out_payload,
                           size_t out_capacity) const;

  uint32_t countValidSnapshots() const;
  static uint32_t crc32(const uint8_t* data, size_t len);

 private:
  uint32_t totalSlots() const;

  FlashStorage& flash_;
  uint32_t next_slot_ = 0U;
};

}  // namespace safebridge
