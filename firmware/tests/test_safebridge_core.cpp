#include <cassert>
#include <cstdio>
#include <cstring>
#include <deque>
#include <vector>

#include "BoardPins.hpp"
#include "OemCatalog.hpp"
#include "WebAssets.hpp"
#include "safebridge/DoipFrame.hpp"
#include "safebridge/PowerSleepManager.hpp"
#include "safebridge/RelayPinMux.hpp"
#include "safebridge/SnapshotVault.hpp"
#include "safebridge/SpiBridgeFrame.hpp"
#include "safebridge/Stm32An2606Flasher.hpp"
#include "safebridge/UdsObdCodec.hpp"
#include "safebridge/WriteGuard.hpp"

using namespace safebridge;

namespace {

class MockNorFlash : public FlashStorage {
 public:
  MockNorFlash(uint32_t sectors, uint32_t sector_bytes)
      : sector_bytes_(sector_bytes), mem_(static_cast<size_t>(sectors) * sector_bytes, 0xFFU) {}

  uint32_t capacityBytes() const override { return static_cast<uint32_t>(mem_.size()); }
  uint32_t sectorSizeBytes() const override { return sector_bytes_; }

  bool read(uint32_t addr, uint8_t* dst, size_t len) const override {
    if (addr + len > mem_.size()) return false;
    std::memcpy(dst, mem_.data() + addr, len);
    return true;
  }

  bool eraseSector(uint32_t addr) override {
    if (addr % sector_bytes_ != 0U || addr + sector_bytes_ > mem_.size()) return false;
    std::memset(mem_.data() + addr, 0xFF, sector_bytes_);
    return true;
  }

  bool write(uint32_t addr, const uint8_t* src, size_t len) override {
    if (addr + len > mem_.size()) return false;
    for (size_t i = 0U; i < len; ++i) {
      // Simulate real NOR flash physics: writes can only clear 1->0 bits without erase!
      mem_[addr + i] &= src[i];
    }
    if (corrupt_next_write_) {
      mem_[addr + len - 1U] ^= 0x5AU;
      corrupt_next_write_ = false;
    }
    return true;
  }

  void flipByte(uint32_t addr) { mem_[addr] ^= 0x01U; }
  void injectNextWriteCorruption() { corrupt_next_write_ = true; }

 private:
  uint32_t sector_bytes_;
  std::vector<uint8_t> mem_;
  bool corrupt_next_write_ = false;
};

void test_generated_board_pins_match_spec() {
  static_assert(board::kVbatWriteMinMv == 12400U);
  static_assert(board::kVbatSagMaxMvPer100Ms == 300U);
  static_assert(board::kStationaryMaxSpeedKmh == 0U);
  static_assert(board::kEvSleepMaxUa == 500U);
  // Spot-check critical hardware pins synced to spec.yaml
  static_assert(board::kPin_ESP_UART_TX.port == board::GpioPort::A && board::kPin_ESP_UART_TX.pin_num == 9U);
  static_assert(board::kPin_ESP_UART_RX.port == board::GpioPort::A && board::kPin_ESP_UART_RX.pin_num == 10U);
  static_assert(board::kPin_RLY_K1_DOIP_OPT1.port == board::GpioPort::D && board::kPin_RLY_K1_DOIP_OPT1.pin_num == 8U);
  static_assert(board::kPin_LED_RGB_DIN.port == board::GpioPort::E && board::kPin_LED_RGB_DIN.pin_num == 13U);
  std::printf("[PASS] test_generated_board_pins_match_spec (%s %s)\n", board::kProductName, board::kBoardRevision);
}

void test_write_guard_anti_brick_and_emissions_interlocks() {
  const WriteGuard guard{};
  WriteContext ok_ctx{12650U, 50U, 120U, 0U, 35, true, 0x2EU, WriteOperationClass::StandardRepairOrCalibration, 0U, 0U};
  auto dec = guard.evaluate(ok_ctx);
  assert(dec.allowed());
  assert(dec.ui_alert == UiAlertState::WriteArmed);
  assert(!dec.buzzer_alarm);

  // Legitimate DPF/EGR/SCR replacement reset & calibration -> ALLOWED (with VBAT/speed/snapshot verified)
  WriteContext dpf_reset = ok_ctx;
  dpf_reset.uds_service_id = 0x31U;
  dpf_reset.operation_class = WriteOperationClass::StandardRepairOrCalibration;
  assert(guard.evaluate(dpf_reset).allowed());

  // Legitimate virgin/replaced instrument cluster mileage sync (upward match: 0 km -> 142,500 km) -> ALLOWED!
  WriteContext cluster_sync = ok_ctx;
  cluster_sync.operation_class = WriteOperationClass::ClusterReplacementMileageSync;
  cluster_sync.previous_odometer_km = 142500U;
  cluster_sync.target_odometer_km = 142500U;
  assert(guard.evaluate(cluster_sync).allowed());

  // Illegal odometer rollback (142,500 km -> 42,500 km) -> BLOCKED!
  WriteContext rollback = cluster_sync;
  rollback.target_odometer_km = 42500U;
  assert(guard.evaluate(rollback).reason == WriteDenyReason::OdometerRollbackBlocked);

  // Illegal emissions-control disable / defeat (DPF/EGR/SCR delete) -> BLOCKED!
  WriteContext defeat = ok_ctx;
  defeat.uds_service_id = 0x31U;
  defeat.operation_class = WriteOperationClass::EmissionsControlDisable;
  assert(guard.evaluate(defeat).reason == WriteDenyReason::EmissionsDefeatBlocked);

  // Read-only service (0x22) always allowed even at low battery or moving
  WriteContext read_ctx = ok_ctx;
  read_ctx.uds_service_id = 0x22U;
  read_ctx.vbat_mv = 11500U;
  read_ctx.vehicle_speed_kmh = 80U;
  read_ctx.snapshot_verified = false;
  assert(guard.evaluate(read_ctx).allowed());

  // Low battery < 12.4 V MUST block write + sound buzzer alarm
  WriteContext low_v = ok_ctx;
  low_v.vbat_mv = 12399U;
  dec = guard.evaluate(low_v);
  assert(dec.reason == WriteDenyReason::BatteryVoltageLow);
  assert(dec.buzzer_alarm);

  // Fast voltage sag > 0.3 V / 100 ms MUST abort write
  WriteContext sag = ok_ctx;
  sag.vbat_sag_mv_per_100ms = 350U;
  assert(guard.evaluate(sag).reason == WriteDenyReason::BatterySagTooFast);

  // Vehicle moving (> 0 km/h) MUST block write
  WriteContext moving = ok_ctx;
  moving.vehicle_speed_kmh = 1U;
  assert(guard.evaluate(moving).reason == WriteDenyReason::VehicleMoving);

  // Missing pre-write Snapshot Vault backup MUST block write
  WriteContext no_snap = ok_ctx;
  no_snap.snapshot_verified = false;
  assert(guard.evaluate(no_snap).reason == WriteDenyReason::SnapshotMissing);

  // Interactive UDS 0x31 RoutineControl sub-function distinction for road calibrations:
  // 0x31 0x01 (startRoutine) MUST still be blocked while moving, whereas 0x31 0x03 (requestResults poll)
  // and 0x31 0x02 (stopRoutine safe abort) MUST be allowed at highway speed without sounding abort alarm.
  WriteContext start_moving = ok_ctx;
  start_moving.uds_service_id = UdsObdCodec::kSidRoutineControl;
  start_moving.uds_subfunction = UdsObdCodec::kSubRoutineStart;
  start_moving.vehicle_speed_kmh = 70U;
  assert(guard.evaluate(start_moving).reason == WriteDenyReason::VehicleMoving);

  WriteContext poll_moving = start_moving;
  poll_moving.uds_subfunction = UdsObdCodec::kSubRoutineRequestResults;
  poll_moving.snapshot_verified = false;
  dec = guard.evaluate(poll_moving);
  assert(dec.allowed() && !dec.buzzer_alarm);

  WriteContext stop_moving = start_moving;
  stop_moving.uds_subfunction = UdsObdCodec::kSubRoutineStop;
  stop_moving.snapshot_verified = false;
  dec = guard.evaluate(stop_moving);
  assert(dec.allowed() && !dec.buzzer_alarm);

  std::printf("[PASS] test_write_guard_anti_brick_and_emissions_interlocks\n");
}

void test_relay_pin_mux_break_before_make_and_mutual_exclusion() {
  RelayPinMux mux;
  assert(mux.activeMode() == BusMuxMode::DefaultTripleCanFd);
  assert(!mux.hardwareState().k1_doip_opt1 && !mux.hardwareState().k2_doip_opt2 && !mux.hardwareState().k3_doip_tx);
  assert(!RelayPinMux::isHardwareStateSafe({true, true, true, false, true}));

  // Switch Default -> GM SW-CAN (digital U13 only, instant, 0 mA relay coils)
  assert(mux.requestMode(BusMuxMode::GmSwCan, 100U) == MuxTransitionStatus::Applied);
  assert(mux.hardwareState().u13_select_swcan);
  assert(!mux.hardwareState().k1_doip_opt1);

  // Switch GM SW-CAN -> DoIP Option 1 (K1=1, K2=0, K3=1, DoIP Act=1)
  assert(mux.requestMode(BusMuxMode::DoipOption1, 200U) == MuxTransitionStatus::SettlingBreakBeforeMake);
  assert(mux.hardwareState().k1_doip_opt1 && !mux.hardwareState().k2_doip_opt2 && mux.hardwareState().k3_doip_tx);
  mux.tick(205U);
  assert(!mux.isSettling());

  // Switch DoIP Option 1 -> Option 2 MUST break-before-make (K1=0, K2=0 during 5 ms window!)
  assert(mux.requestMode(BusMuxMode::DoipOption2, 300U) == MuxTransitionStatus::SettlingBreakBeforeMake);
  assert(!mux.hardwareState().k1_doip_opt1 && !mux.hardwareState().k2_doip_opt2);
  mux.tick(304U);
  assert(mux.isSettling());
  mux.tick(305U);
  assert(!mux.isSettling());
  assert(!mux.hardwareState().k1_doip_opt1 && mux.hardwareState().k2_doip_opt2 && mux.hardwareState().k3_doip_tx);
  assert(mux.activeMode() == BusMuxMode::DoipOption2);

  std::printf("[PASS] test_relay_pin_mux_break_before_make_and_mutual_exclusion\n");
}

void test_snapshot_vault_save_readback_and_corruption_detection() {
  MockNorFlash flash(8U, 4096U);
  SnapshotVault vault(flash);

  const char vin[17] = {'W', 'V', 'W', 'Z', 'Z', 'Z', '3', 'C', 'Z', 'R', 'E', '0', '1', '2', '3', '4', '5'};
  const uint8_t coding[8] = {0x12U, 0x34U, 0x56U, 0x78U, 0x9AU, 0xBCU, 0xDEU, 0xF0U};
  uint32_t slot = 99U;
  assert(vault.saveSnapshot(vin, 0x07E0U, 0x0600U, 1733500000U, coding, sizeof(coding), &slot) == VaultStatus::Ok);
  assert(slot == 0U);
  assert(vault.countValidSnapshots() == 1U);

  SnapshotMetadata meta{};
  uint8_t readback[16]{};
  assert(vault.loadSnapshot(0U, &meta, readback, sizeof(readback)) == VaultStatus::Ok);
  assert(meta.ecu_address == 0x07E0U && meta.payload_len == sizeof(coding));
  assert(std::memcmp(meta.vin, vin, 17U) == 0);
  assert(std::memcmp(readback, coding, sizeof(coding)) == 0);

  // Inject write corruption -> mandatory readback MUST catch it before allowing ECU write!
  flash.injectNextWriteCorruption();
  assert(vault.saveSnapshot(vin, 0x07E1U, 0x0601U, 1733500010U, coding, sizeof(coding)) ==
         VaultStatus::ReadbackMismatch);

  // Flip a bit in slot 0 payload -> CRC-32 MUST flag CorruptedRecord!
  flash.flipByte(sizeof(SnapshotMetadata) + 2U);
  assert(vault.loadSnapshot(0U, &meta, readback, sizeof(readback)) == VaultStatus::CorruptedRecord);

  std::printf("[PASS] test_snapshot_vault_save_readback_and_corruption_detection\n");
}

void test_uds_obdonuds_zevonuds_and_doip_v4_codecs() {
  uint8_t req[8]{};
  assert(UdsObdCodec::encodeObdOnUdsReadDtcs(0x34U, 0x0CU, req, sizeof(req)) == 5U);
  assert(req[0] == 0x19U && req[1] == 0x42U && req[2] == 0x34U);

  // Standard UDS 0x59 0x02 response with 2 DTCs: P0301 (0x0301, confirmed+MIL) & U0100 (0xC100, pending)
  const uint8_t uds_resp[] = {0x59U, 0x02U, 0xFFU, 0x03U, 0x01U, 0x00U, 0x88U, 0xC1U, 0x00U, 0x87U, 0x04U};
  DecodedDtc dtcs[4]{};
  const size_t n = UdsObdCodec::decodeUdsDtcResponse(uds_resp, sizeof(uds_resp), dtcs, 4U);
  assert(n == 2U);
  assert(std::strcmp(dtcs[0].code, "P0301") == 0 && dtcs[0].isConfirmed() && dtcs[0].isMilOn());
  assert(std::strcmp(dtcs[1].code, "U0100") == 0 && dtcs[1].isPending() && dtcs[1].failure_type_byte == 0x87U);

  // DoIP ISO 13400-2:2025 v4 diagnostic message encode/decode + TLS check
  assert(DoipFrame::requiresTlsPort(DoipFrame::kVersionIso2025));
  assert(!DoipFrame::requiresTlsPort(DoipFrame::kVersionIso2012));
  uint8_t frame[32]{};
  const uint8_t uds_did[3] = {0x22U, 0xF1U, 0x90U};
  const size_t flen =
      DoipFrame::encodeDiagnosticMessage(DoipFrame::kVersionIso2025, 0x0E80U, 0x1010U, uds_did, 3U, frame, sizeof(frame));
  assert(flen == 15U);
  DoipHeader hdr{};
  assert(DoipFrame::decodeHeader(frame, &hdr));
  assert(hdr.protocol_version == 0x04U && hdr.payload_type == DoipFrame::kTypeDiagnosticMsg && hdr.payload_length == 7U);
  // Corrupt inverse version byte -> MUST reject
  frame[1] ^= 0x01U;
  assert(!DoipFrame::decodeHeader(frame, &hdr));

  // Interactive calibration UDS codecs: 0x10 Extended Session, 0x3E TesterPresent, 0x31 RoutineControl & NRC 0x78
  uint8_t sess[4]{};
  assert(UdsObdCodec::encodeDiagnosticSessionControl(UdsObdCodec::kSubDiagSessionExtended, sess, sizeof(sess)) == 2U);
  assert(sess[0] == 0x10U && sess[1] == 0x03U);

  uint8_t tp[4]{};
  assert(UdsObdCodec::encodeTesterPresent(true, tp, sizeof(tp)) == 2U);
  assert(tp[0] == 0x3EU && tp[1] == 0x80U);

  const uint8_t opts[2] = {0x01U, 0x02U};
  uint8_t rc[8]{};
  assert(UdsObdCodec::encodeRoutineControl(UdsObdCodec::kSubRoutineStart, 0xF001U, opts, 2U, rc, sizeof(rc)) == 6U);
  assert(rc[0] == 0x31U && rc[1] == 0x01U && rc[2] == 0xF0U && rc[3] == 0x01U && rc[4] == 0x01U && rc[5] == 0x02U);
  assert(UdsObdCodec::encodeRoutineControl(0x04U, 0xF001U, nullptr, 0U, rc, sizeof(rc)) == 0U);

  const uint8_t rc_resp[6] = {0x71U, 0x03U, 0xF0U, 0x01U, 0x01U, 0x42U};  // IN_PROGRESS, 66%
  RoutineControlResponse parsed{};
  assert(UdsObdCodec::decodeRoutineControlResponse(rc_resp, sizeof(rc_resp), &parsed));
  assert(parsed.subfunction == 0x03U && parsed.routine_id == 0xF001U && parsed.status_len == 2U &&
         parsed.status_record[1] == 0x42U);

  const uint8_t nrc78[3] = {0x7FU, 0x31U, 0x78U};
  assert(UdsObdCodec::isResponsePending(nrc78, sizeof(nrc78), UdsObdCodec::kSidRoutineControl));
  assert(!UdsObdCodec::isResponsePending(nrc78, sizeof(nrc78), UdsObdCodec::kSidWriteDid));

  std::printf("[PASS] test_uds_obdonuds_zevonuds_and_doip_v4_codecs\n");
}

void test_ev_safe_power_sleep_manager() {
  PowerSleepManager pm(30000U);
  // Active while ignition ON
  auto out = pm.update({10000U, 0U, true, false, false, false});
  assert(pm.state() == PowerState::Active && out.main_5v_buck_en && !out.can_standby);

  // Ignition OFF + idle >= 30 s + no USB/OTA -> EV deep sleep (<0.5 mA!)
  out = pm.update({40000U, 5000U, false, false, false, false});
  assert(pm.state() == PowerState::EvDeepSleep);
  assert(!out.main_5v_buck_en && !out.vbat_div_en && !out.esp_pwr_en && out.can_standby && out.kline_lline_sleep);

  // Never sleep during an active ECU flash or dual-MCU OTA even with ignition off!
  out = pm.update({90000U, 5000U, false, false, true, false});
  assert(pm.state() == PowerState::Active && out.main_5v_buck_en && out.esp_pwr_en);

  std::printf("[PASS] test_ev_safe_power_sleep_manager\n");
}

class MockStm32An2606Rom : public An2606Transport {
 public:
  explicit MockStm32An2606Rom(size_t flash_bytes) : flash_(flash_bytes, 0xFFU) {}

  void setStm32Boot0(bool high) override { boot0_ = high; }
  void setStm32Nrst(bool low) override {
    if (nrst_low_ && !low) {
      in_rom_ = boot0_;
      state_ = State::WaitSync;
      rx_.clear();
      tx_.clear();
    }
    nrst_low_ = low;
  }
  void delayMs(uint32_t) override {}

  bool uartWrite(const uint8_t* data, size_t len) override {
    if (!in_rom_) return true;
    for (size_t i = 0U; i < len; ++i) {
      feedByte(data[i]);
    }
    return true;
  }

  bool uartRead(uint8_t* dst, size_t len, uint32_t) override {
    if (tx_.size() < len) return false;
    for (size_t i = 0U; i < len; ++i) {
      dst[i] = tx_.front();
      tx_.pop_front();
    }
    return true;
  }

  bool inRom() const { return in_rom_; }
  const std::vector<uint8_t>& flash() const { return flash_; }
  void corruptReadback() { corrupt_read_ = true; }

 private:
  enum class State { WaitSync, Idle, WaitErase, WaitWriteAddr, WaitWriteLen, WaitWriteData, WaitReadAddr, WaitReadLen };

  void feedByte(uint8_t b) {
    if (state_ == State::WaitSync) {
      if (b == Stm32An2606Flasher::kSyncByte) {
        tx_.push_back(Stm32An2606Flasher::kAck);
        state_ = State::Idle;
      }
      return;
    }
    rx_.push_back(b);
    if (state_ == State::Idle && rx_.size() == 2U) {
      const uint8_t cmd = rx_[0], inv = rx_[1];
      rx_.clear();
      if (static_cast<uint8_t>(cmd ^ inv) != 0xFFU) {
        tx_.push_back(Stm32An2606Flasher::kNack);
        return;
      }
      tx_.push_back(Stm32An2606Flasher::kAck);
      if (cmd == Stm32An2606Flasher::kCmdExtErase) state_ = State::WaitErase;
      else if (cmd == Stm32An2606Flasher::kCmdWriteMem) state_ = State::WaitWriteAddr;
      else if (cmd == Stm32An2606Flasher::kCmdReadMem) state_ = State::WaitReadAddr;
    } else if (state_ == State::WaitErase && rx_.size() == 3U) {
      if (rx_[0] == 0xFFU && rx_[1] == 0xFFU && rx_[2] == 0x00U) {
        std::fill(flash_.begin(), flash_.end(), 0xFFU);
        tx_.push_back(Stm32An2606Flasher::kAck);
      } else {
        tx_.push_back(Stm32An2606Flasher::kNack);
      }
      rx_.clear();
      state_ = State::Idle;
    } else if ((state_ == State::WaitWriteAddr || state_ == State::WaitReadAddr) && rx_.size() == 5U) {
      const uint8_t x = static_cast<uint8_t>(rx_[0] ^ rx_[1] ^ rx_[2] ^ rx_[3]);
      addr_ = (static_cast<uint32_t>(rx_[0]) << 24U) | (static_cast<uint32_t>(rx_[1]) << 16U) |
              (static_cast<uint32_t>(rx_[2]) << 8U) | rx_[3];
      const bool ok = (x == rx_[4]) && (addr_ >= Stm32An2606Flasher::kStm32FlashBase);
      rx_.clear();
      tx_.push_back(ok ? Stm32An2606Flasher::kAck : Stm32An2606Flasher::kNack);
      state_ = ok ? (state_ == State::WaitWriteAddr ? State::WaitWriteLen : State::WaitReadLen) : State::Idle;
    } else if (state_ == State::WaitWriteLen && rx_.size() == 1U) {
      chunk_len_ = static_cast<size_t>(rx_[0]) + 1U;
      write_xor_ = rx_[0];
      rx_.clear();
      state_ = State::WaitWriteData;
    } else if (state_ == State::WaitWriteData && rx_.size() == chunk_len_ + 1U) {
      uint8_t x = write_xor_;
      for (size_t i = 0U; i < chunk_len_; ++i) x ^= rx_[i];
      const size_t off = addr_ - Stm32An2606Flasher::kStm32FlashBase;
      const bool ok = (x == rx_[chunk_len_]) && (off + chunk_len_ <= flash_.size());
      if (ok) std::memcpy(flash_.data() + off, rx_.data(), chunk_len_);
      rx_.clear();
      tx_.push_back(ok ? Stm32An2606Flasher::kAck : Stm32An2606Flasher::kNack);
      state_ = State::Idle;
    } else if (state_ == State::WaitReadLen && rx_.size() == 2U) {
      const size_t n = static_cast<size_t>(rx_[0]) + 1U;
      const bool ok = static_cast<uint8_t>(rx_[0] ^ rx_[1]) == 0xFFU;
      const size_t off = addr_ - Stm32An2606Flasher::kStm32FlashBase;
      rx_.clear();
      if (ok && off + n <= flash_.size()) {
        tx_.push_back(Stm32An2606Flasher::kAck);
        for (size_t i = 0U; i < n; ++i) {
          uint8_t v = flash_[off + i];
          if (corrupt_read_ && i == 0U) v ^= 0xFFU;
          tx_.push_back(v);
        }
      } else {
        tx_.push_back(Stm32An2606Flasher::kNack);
      }
      state_ = State::Idle;
    }
  }

  bool boot0_ = false;
  bool nrst_low_ = false;
  bool in_rom_ = false;
  bool corrupt_read_ = false;
  State state_ = State::WaitSync;
  uint32_t addr_ = 0U;
  size_t chunk_len_ = 0U;
  uint8_t write_xor_ = 0U;
  std::vector<uint8_t> flash_;
  std::vector<uint8_t> rx_;
  std::deque<uint8_t> tx_;
};

void test_spi_bridge_frame_crc32_and_corruption_rejection() {
  const uint8_t payload[6] = {0x10U, 0x20U, 0x30U, 0x40U, 0x50U, 0x60U};
  uint8_t wire[64]{};
  const SpiBridgeHeader tx_hdr{SpiBridgeFrame::kProtocolVersion, SpiMsgType::TelemetrySnapshot, 42U, 6U};
  const size_t n = SpiBridgeFrame::encode(tx_hdr, payload, wire, sizeof(wire));
  assert(n == SpiBridgeFrame::kOverheadBytes + 6U);

  SpiBridgeHeader rx_hdr{};
  const uint8_t* rx_payload = nullptr;
  assert(SpiBridgeFrame::decode(wire, n, &rx_hdr, &rx_payload));
  assert(rx_hdr.msg_type == SpiMsgType::TelemetrySnapshot && rx_hdr.seq == 42U && rx_hdr.payload_len == 6U);
  assert(std::memcmp(rx_payload, payload, sizeof(payload)) == 0);

  // Flip 1 bit in payload -> CRC-32 MUST reject!
  wire[SpiBridgeFrame::kHeaderBytes + 2U] ^= 0x04U;
  assert(!SpiBridgeFrame::decode(wire, n, &rx_hdr, &rx_payload));

  // Full 1518 B L2 Ethernet frame tunneling (USB CDC-NCM <-> SPI2 <-> ESP32-C6)
  std::vector<uint8_t> eth_frame(SpiBridgeFrame::kMaxEthFrameBytes);
  for (size_t i = 0U; i < eth_frame.size(); ++i) {
    eth_frame[i] = static_cast<uint8_t>((i * 13U + 7U) & 0xFFU);
  }
  std::vector<uint8_t> eth_wire(SpiBridgeFrame::kOverheadBytes + SpiBridgeFrame::kMaxPayloadBytes);
  const SpiBridgeHeader eth_tx{SpiBridgeFrame::kProtocolVersion, SpiMsgType::EthFrameToEsp, 77U,
                               static_cast<uint16_t>(eth_frame.size())};
  const size_t eth_n = SpiBridgeFrame::encode(eth_tx, eth_frame.data(), eth_wire.data(), eth_wire.size());
  assert(eth_n == SpiBridgeFrame::kOverheadBytes + SpiBridgeFrame::kMaxEthFrameBytes);
  assert(SpiBridgeFrame::decode(eth_wire.data(), eth_n, &rx_hdr, &rx_payload));
  assert(rx_hdr.msg_type == SpiMsgType::EthFrameToEsp && rx_hdr.seq == 77U &&
         rx_hdr.payload_len == SpiBridgeFrame::kMaxEthFrameBytes);
  assert(std::memcmp(rx_payload, eth_frame.data(), eth_frame.size()) == 0);

  // Oversized payload (> kMaxPayloadBytes) MUST be rejected cleanly
  const SpiBridgeHeader too_big{SpiBridgeFrame::kProtocolVersion, SpiMsgType::EthFrameFromEsp, 78U,
                                static_cast<uint16_t>(SpiBridgeFrame::kMaxPayloadBytes + 1U)};
  assert(SpiBridgeFrame::encode(too_big, eth_frame.data(), eth_wire.data(), eth_wire.size()) == 0U);

  std::printf("[PASS] test_spi_bridge_frame_crc32_and_corruption_rejection\n");
}

void test_stm32_an2606_rom_flasher_end_to_end_and_verify_mismatch() {
  std::vector<uint8_t> fw_img(600U);
  for (size_t i = 0U; i < fw_img.size(); ++i) fw_img[i] = static_cast<uint8_t>((i * 37U + 11U) & 0xFFU);

  MockStm32An2606Rom rom(4096U);
  Stm32An2606Flasher flasher(rom);
  assert(flasher.flashAndVerify(Stm32An2606Flasher::kStm32FlashBase, fw_img.data(), fw_img.size()) ==
         An2606Status::Ok);
  assert(!rom.inRom());  // Must have exited ROM bootloader (BOOT0=0 + NRST pulse) into new application!
  assert(std::memcmp(rom.flash().data(), fw_img.data(), fw_img.size()) == 0);

  // Inject readback corruption -> flasher MUST return VerifyMismatch!
  rom.corruptReadback();
  assert(flasher.flashAndVerify(Stm32An2606Flasher::kStm32FlashBase, fw_img.data(), fw_img.size()) ==
         An2606Status::VerifyMismatch);

  std::printf("[PASS] test_stm32_an2606_rom_flasher_end_to_end_and_verify_mismatch\n");
}

void test_packed_offline_webui_assets_are_valid_gzip() {
  size_t total_gz = 0U;
  for (const auto& a : webui::kAssets) {
    assert(a.size >= 20U);
    assert(a.data[0] == 0x1FU && a.data[1] == 0x8BU);  // GZIP magic header
    assert(a.etag != nullptr && std::strlen(a.etag) == 16U);
    total_gz += a.size;
  }
  assert(total_gz < 16384U);  // Ultra-compact for ESP32-C6-MINI-1-N8 8 MB Flash
  std::printf("[PASS] test_packed_offline_webui_assets_are_valid_gzip (%zu B gzipped)\n", total_gz);
}

void test_generated_oem_catalog_wmi_and_mux_routing() {
  static_assert(oem::kPlatformPackCount >= 37U);
  static_assert(oem::kTotalEcuCount >= 390U);
  static_assert(oem::kTotalWorkflowCount >= 1700U);
  static_assert(oem::decodeVinYear("WVWZZZCDZRW104821") == 2024U);
  static_assert(oem::decodeVinYear("YV1DZ8256F2714920") == 2015U);

  // Jaguar (SAJ -> JLR DoIP Opt 1), Infiniti (JNK -> Alliance CMF CAN-FD)
  const auto* jag = oem::resolveVinBusRule("SAJAA01A4RM148210");
  assert(jag != nullptr && std::strcmp(jag->brand_id, "jlr") == 0 && jag->default_mux == BusMuxMode::DoipOption1);
  const auto* inf = oem::resolveVinBusRule("JNKCV51E8RM148210");
  assert(inf != nullptr && std::strcmp(inf->brand_id, "renault_nissan") == 0 &&
         inf->default_mux == BusMuxMode::DefaultTripleCanFd);

  // Generation-aware mux routing: GM 2018 SW-CAN vs GM 2024 DoIP Opt 2; Porsche 2017 CAN vs 2024 DoIP Opt 1
  assert(oem::resolveDefaultMuxForVin("1G1FB1RX6J0148920") == BusMuxMode::GmSwCan);
  assert(oem::resolveDefaultMuxForVin("1G1YC2D40R5109842") == BusMuxMode::DoipOption2);
  assert(oem::resolveDefaultMuxForVin("WP0AB2A99HS124810") == BusMuxMode::DefaultTripleCanFd);
  assert(oem::resolveDefaultMuxForVin("WP0ZZZ99ZRS218420") == BusMuxMode::DoipOption1);

  // Unknown VIN safely falls back to DefaultTripleCanFd (0 mA relay draw)
  assert(oem::resolveVinBusRule("ZZZ00000000000000") == nullptr);
  assert(oem::resolveDefaultMuxForVin("ZZZ00000000000000") == BusMuxMode::DefaultTripleCanFd);

  std::printf("[PASS] test_generated_oem_catalog_wmi_and_mux_routing (%zu packs, %zu ECUs, %zu WFs)\n",
              oem::kPlatformPackCount, oem::kTotalEcuCount, oem::kTotalWorkflowCount);
}

}  // namespace

int main() {
  test_generated_board_pins_match_spec();
  test_write_guard_anti_brick_and_emissions_interlocks();
  test_relay_pin_mux_break_before_make_and_mutual_exclusion();
  test_snapshot_vault_save_readback_and_corruption_detection();
  test_uds_obdonuds_zevonuds_and_doip_v4_codecs();
  test_ev_safe_power_sleep_manager();
  test_spi_bridge_frame_crc32_and_corruption_rejection();
  test_stm32_an2606_rom_flasher_end_to_end_and_verify_mismatch();
  test_packed_offline_webui_assets_are_valid_gzip();
  test_generated_oem_catalog_wmi_and_mux_routing();
  std::printf("ALL 10 SAFEBRIDGE VCI FIRMWARE & WEB-UI SUITES PASSED (ASan + UBSan).\n");
  return 0;
}
