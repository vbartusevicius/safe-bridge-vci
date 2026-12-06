#include "safebridge/Stm32An2606Flasher.hpp"

#include <cstring>

namespace safebridge {

bool Stm32An2606Flasher::waitAck(uint32_t timeout_ms) {
  uint8_t b = 0U;
  return io_.uartRead(&b, 1U, timeout_ms) && (b == kAck);
}

bool Stm32An2606Flasher::sendCmd(uint8_t cmd) {
  const uint8_t pkt[2] = {cmd, static_cast<uint8_t>(cmd ^ 0xFFU)};
  return io_.uartWrite(pkt, 2U) && waitAck(500U);
}

bool Stm32An2606Flasher::sendAddr(uint32_t addr) {
  uint8_t pkt[5];
  pkt[0] = static_cast<uint8_t>((addr >> 24U) & 0xFFU);
  pkt[1] = static_cast<uint8_t>((addr >> 16U) & 0xFFU);
  pkt[2] = static_cast<uint8_t>((addr >> 8U) & 0xFFU);
  pkt[3] = static_cast<uint8_t>(addr & 0xFFU);
  pkt[4] = static_cast<uint8_t>(pkt[0] ^ pkt[1] ^ pkt[2] ^ pkt[3]);
  return io_.uartWrite(pkt, 5U) && waitAck(500U);
}

bool Stm32An2606Flasher::massErase() {
  if (!sendCmd(kCmdExtErase)) {
    return false;
  }
  // Global mass erase per AN3155 (0xFF, 0xFF, checksum 0x00)
  const uint8_t erase_all[3] = {0xFFU, 0xFFU, 0x00U};
  return io_.uartWrite(erase_all, 3U) && waitAck(10000U);
}

bool Stm32An2606Flasher::writeChunk(uint32_t addr, const uint8_t* data, size_t len) {
  if (len == 0U || len > kMaxChunkBytes) {
    return false;
  }
  if (!sendCmd(kCmdWriteMem) || !sendAddr(addr)) {
    return false;
  }
  const uint8_t n_minus_1 = static_cast<uint8_t>(len - 1U);
  uint8_t checksum = n_minus_1;
  for (size_t i = 0U; i < len; ++i) {
    checksum ^= data[i];
  }
  if (!io_.uartWrite(&n_minus_1, 1U) || !io_.uartWrite(data, len) || !io_.uartWrite(&checksum, 1U)) {
    return false;
  }
  return waitAck(1000U);
}

bool Stm32An2606Flasher::readChunk(uint32_t addr, uint8_t* dst, size_t len) {
  if (len == 0U || len > kMaxChunkBytes) {
    return false;
  }
  if (!sendCmd(kCmdReadMem) || !sendAddr(addr)) {
    return false;
  }
  const uint8_t n_minus_1 = static_cast<uint8_t>(len - 1U);
  const uint8_t req[2] = {n_minus_1, static_cast<uint8_t>(n_minus_1 ^ 0xFFU)};
  return io_.uartWrite(req, 2U) && waitAck(500U) && io_.uartRead(dst, len, 1000U);
}

void Stm32An2606Flasher::rebootToApplication() {
  io_.setStm32Boot0(false);
  io_.delayMs(5U);
  io_.setStm32Nrst(true);
  io_.delayMs(10U);
  io_.setStm32Nrst(false);
}

An2606Status Stm32An2606Flasher::flashAndVerify(uint32_t base_addr, const uint8_t* image,
                                                size_t image_len) {
  if (image == nullptr || image_len == 0U || (base_addr & 0x3U) != 0U) {
    return An2606Status::InvalidImage;
  }

  // 1. Assert BOOT0=1 and pulse NRST low to force immutable ST System Memory ROM bootloader
  io_.setStm32Boot0(true);
  io_.delayMs(5U);
  io_.setStm32Nrst(true);
  io_.delayMs(10U);
  io_.setStm32Nrst(false);
  io_.delayMs(30U);

  const uint8_t sync = kSyncByte;
  if (!io_.uartWrite(&sync, 1U) || !waitAck(500U)) {
    rebootToApplication();
    return An2606Status::SyncFailed;
  }

  // 2. Global mass erase
  if (!massErase()) {
    rebootToApplication();
    return An2606Status::EraseFailed;
  }

  // 3. Program image in 256-byte AN3155 chunks
  for (size_t off = 0U; off < image_len; off += kMaxChunkBytes) {
    const size_t n = (image_len - off < kMaxChunkBytes) ? (image_len - off) : kMaxChunkBytes;
    if (!writeChunk(base_addr + static_cast<uint32_t>(off), image + off, n)) {
      rebootToApplication();
      return An2606Status::WriteFailed;
    }
  }

  // 4. Mandatory byte-for-byte readback verify before rebooting STM32 into new image
  uint8_t verify_buf[kMaxChunkBytes]{};
  for (size_t off = 0U; off < image_len; off += kMaxChunkBytes) {
    const size_t n = (image_len - off < kMaxChunkBytes) ? (image_len - off) : kMaxChunkBytes;
    if (!readChunk(base_addr + static_cast<uint32_t>(off), verify_buf, n) ||
        std::memcmp(verify_buf, image + off, n) != 0) {
      rebootToApplication();
      return An2606Status::VerifyMismatch;
    }
  }

  rebootToApplication();
  return An2606Status::Ok;
}

}  // namespace safebridge
