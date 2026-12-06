#pragma once

#include <cstddef>
#include <cstdint>

namespace safebridge {

// Hardware abstraction for ESP32-C6 -> STM32H735 AN2606 ROM flashing over USART1 (PA9/PA10) + IO14/IO15
class An2606Transport {
 public:
  virtual ~An2606Transport() = default;
  virtual void setStm32Boot0(bool high) = 0;  // U2.19 (IO14) -> U1.94 (MCU_BOOT0)
  virtual void setStm32Nrst(bool low) = 0;    // U2.20 (IO15 open-drain) -> U1.14 (MCU_NRST)
  virtual void delayMs(uint32_t ms) = 0;
  virtual bool uartWrite(const uint8_t* data, size_t len) = 0;
  virtual bool uartRead(uint8_t* dst, size_t len, uint32_t timeout_ms) = 0;
};

enum class An2606Status : uint8_t {
  Ok = 0,
  InvalidImage,
  SyncFailed,
  EraseFailed,
  WriteFailed,
  VerifyMismatch,
};

class Stm32An2606Flasher {
 public:
  static constexpr uint8_t kSyncByte = 0x7FU;
  static constexpr uint8_t kAck = 0x79U;
  static constexpr uint8_t kNack = 0x1FU;
  static constexpr uint8_t kCmdReadMem = 0x11U;
  static constexpr uint8_t kCmdWriteMem = 0x31U;
  static constexpr uint8_t kCmdExtErase = 0x44U;
  static constexpr uint32_t kStm32FlashBase = 0x08000000U;
  static constexpr size_t kMaxChunkBytes = 256U;

  explicit Stm32An2606Flasher(An2606Transport& io) : io_(io) {}

  // Enters ROM bootloader (BOOT0=1 + NRST pulse), syncs 0x7F, erases, writes, verifies readback, and reboots into app!
  An2606Status flashAndVerify(uint32_t base_addr, const uint8_t* image, size_t image_len);

 private:
  bool waitAck(uint32_t timeout_ms);
  bool sendCmd(uint8_t cmd);
  bool sendAddr(uint32_t addr);
  bool massErase();
  bool writeChunk(uint32_t addr, const uint8_t* data, size_t len);
  bool readChunk(uint32_t addr, uint8_t* dst, size_t len);
  void rebootToApplication();

  An2606Transport& io_;
};

}  // namespace safebridge
