#include "safebridge/SnapshotVault.hpp"

#include <cstring>

namespace safebridge {

uint32_t SnapshotVault::crc32(const uint8_t* data, size_t len) {
  uint32_t crc = 0xFFFFFFFFU;
  for (size_t i = 0U; i < len; ++i) {
    crc ^= data[i];
    for (int bit = 0; bit < 8; ++bit) {
      const uint32_t mask = static_cast<uint32_t>(-(static_cast<int32_t>(crc & 1U)));
      crc = (crc >> 1U) ^ (0xEDB88320U & mask);
    }
  }
  return ~crc;
}

SnapshotVault::SnapshotVault(FlashStorage& flash) : flash_(flash) {
  const uint32_t slots = totalSlots();
  for (uint32_t i = 0U; i < slots; ++i) {
    SnapshotMetadata meta{};
    if (loadSnapshot(i, &meta, nullptr, 0U) == VaultStatus::Ok) {
      next_slot_ = i + 1U;
    } else {
      break;
    }
  }
}

uint32_t SnapshotVault::totalSlots() const {
  const uint32_t sector = flash_.sectorSizeBytes();
  return (sector == 0U) ? 0U : (flash_.capacityBytes() / sector);
}

VaultStatus SnapshotVault::saveSnapshot(const char vin[17], uint16_t ecu_addr, uint16_t block_id,
                                        uint32_t timestamp_s, const uint8_t* payload,
                                        size_t payload_len, uint32_t* out_slot_index) {
  if (vin == nullptr || payload == nullptr || payload_len == 0U || payload_len > kMaxPayloadBytes) {
    return VaultStatus::InvalidArgument;
  }
  const uint32_t slots = totalSlots();
  if (next_slot_ >= slots) {
    return VaultStatus::StorageFull;
  }

  const uint32_t slot = next_slot_;
  const uint32_t base_addr = slot * flash_.sectorSizeBytes();

  SnapshotMetadata meta{};
  meta.magic = kMagic;
  meta.schema_version = kSchemaVersion;
  meta.ecu_address = ecu_addr;
  meta.block_id = block_id;
  meta.payload_len = static_cast<uint16_t>(payload_len);
  meta.timestamp_s = timestamp_s;
  meta.payload_crc32 = crc32(payload, payload_len);
  std::memcpy(meta.vin, vin, 17U);
  meta.header_crc32 = 0U;
  meta.header_crc32 = crc32(reinterpret_cast<const uint8_t*>(&meta), sizeof(meta));

  if (!flash_.eraseSector(base_addr)) {
    return VaultStatus::FlashIoError;
  }
  if (!flash_.write(base_addr, reinterpret_cast<const uint8_t*>(&meta), sizeof(meta))) {
    return VaultStatus::FlashIoError;
  }
  if (!flash_.write(base_addr + sizeof(meta), payload, payload_len)) {
    return VaultStatus::FlashIoError;
  }

  // Mandatory readback verification before declaring snapshot safe for WriteGuard
  uint8_t verify_buf[kMaxPayloadBytes]{};
  SnapshotMetadata rb_meta{};
  const VaultStatus rb = loadSnapshot(slot, &rb_meta, verify_buf, payload_len);
  if (rb != VaultStatus::Ok || std::memcmp(verify_buf, payload, payload_len) != 0) {
    return VaultStatus::ReadbackMismatch;
  }

  ++next_slot_;
  if (out_slot_index != nullptr) {
    *out_slot_index = slot;
  }
  return VaultStatus::Ok;
}

VaultStatus SnapshotVault::loadSnapshot(uint32_t slot_index, SnapshotMetadata* out_meta,
                                        uint8_t* out_payload, size_t out_capacity) const {
  if (slot_index >= totalSlots()) {
    return VaultStatus::NotFound;
  }
  const uint32_t base_addr = slot_index * flash_.sectorSizeBytes();
  SnapshotMetadata meta{};
  if (!flash_.read(base_addr, reinterpret_cast<uint8_t*>(&meta), sizeof(meta))) {
    return VaultStatus::FlashIoError;
  }
  if (meta.magic == 0xFFFFFFFFU) {
    return VaultStatus::NotFound;
  }
  if (meta.magic != kMagic || meta.schema_version != kSchemaVersion ||
      meta.payload_len == 0U || meta.payload_len > kMaxPayloadBytes) {
    return VaultStatus::CorruptedRecord;
  }

  const uint32_t stored_hdr_crc = meta.header_crc32;
  meta.header_crc32 = 0U;
  if (crc32(reinterpret_cast<const uint8_t*>(&meta), sizeof(meta)) != stored_hdr_crc) {
    return VaultStatus::CorruptedRecord;
  }
  meta.header_crc32 = stored_hdr_crc;

  if (out_payload != nullptr) {
    if (out_capacity < meta.payload_len) {
      return VaultStatus::InvalidArgument;
    }
    if (!flash_.read(base_addr + sizeof(meta), out_payload, meta.payload_len)) {
      return VaultStatus::FlashIoError;
    }
    if (crc32(out_payload, meta.payload_len) != meta.payload_crc32) {
      return VaultStatus::CorruptedRecord;
    }
  }

  if (out_meta != nullptr) {
    *out_meta = meta;
  }
  return VaultStatus::Ok;
}

uint32_t SnapshotVault::countValidSnapshots() const {
  uint32_t count = 0U;
  const uint32_t slots = totalSlots();
  for (uint32_t i = 0U; i < slots; ++i) {
    if (loadSnapshot(i, nullptr, nullptr, 0U) == VaultStatus::Ok) {
      ++count;
    }
  }
  return count;
}

}  // namespace safebridge
