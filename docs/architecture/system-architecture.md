# System Architecture Specification (Rev A)

**Product:** `SafeBridge VCI` — Universal Anti-Brick OBD-II VCI & Guided Part-Replacer
**Form Factor:** 3-part Wide-Top Exo-Visor direct-plug J1962 OBD-II VCI (`88.9 × 46.8 × 21.4 mm`, `66.0 × 41.0 mm` 4-layer PCB w/ `0805` passives) with flush USB-C + Wi-Fi 4 / BLE 5.0 + native USB OTG (`ESP32-S3`)
**Last Updated:** 2026-12-07
**Status:** Stage-1 Locked & Gate-Reviewed (`GO` for unbranded EVT-5) → Stage-2 EVT Procurement & Bench Bring-Up *(SSOT: `hardware/product/spec.yaml`)*

---

## 1. Architectural Mandates

1. **Direct-Plug Compact Mechanical Form Factor with Flush USB-C:**
   - Integrates a ruggedized automotive-grade **16-pin SAE J1962 male connector (`OBD-M-PCB-16P`)** directly onto the main PCB assembly, with enclosure capture grooves and strain-relief ribs transferring extraction/knee-bump loads to the **PA12-FR (EVT) / PC-ABS UL94-V0 (PVT)** housing rather than solder joints.
   - **Flush rounded pill USB-C receptacle (`TYPE-C-31-M-12`)** on the rear face providing wired host transport for **J2534 / D-PDU flashing**, SocketCAN, firmware updates, and debug.
   - Optional short low-profile J1962 extension cable offered as an accessory for deeply recessed dash OBD ports.
2. **Maximum Classic + Next-Gen OBD-II Read/Clear Compatibility (1996–2030+):**
   - Physically and logically covers **legislated legacy AND newest 2025–2027+ OBD/EV standards** so L1 read/clear diagnostics work across the entire vehicle fleet:
     - **ISO 15765-4 / CAN 2.0A/B & CAN-FD SIC** (Signal Improvement Capability per **ISO 11898-2:2024**, up to **8 Mbps**, pin-compatible drop-in upgrade path toward CAN XL SIC)
     - **ISO 13400-2:2025 (DoIP Edition 3, protocol version `0x04`) + TLS 1.2/1.3 (port 3496 & 13400)** over 100BASE-TX Ethernet supporting **BOTH ISO 13400-3/-4 Option 1** (`Pins 3/11 RX, 12/13 TX`) **AND Option 2** (`Pins 1/9 RX, 12/13 TX`) with automatic **Pin 8-to-Pin 5 resistance sensing** & switched activation line
     - **SAE J1979-2 (`OBDonUDS`)** and **SAE J1979-3 (`ZEVonUDS` — mandated for 40% of MY2026 and 100% of MY2027+ EVs/PHEVs under CARB CCR §1962.5)** over **both CAN/CAN-FD AND DoIP** (critical because MY2026+ EVs may expose legislated diagnostics over DoIP *only*, without CAN OBD)
     - **UDS Service `0x29` (Certificate-Based PKI Authentication)** alongside legacy `0x27` SecurityAccess to support 2024–2027+ UNECE R155 gateways (SFD/SFD2, MB ZenZefi, BMW, Hyundai/Kia SGW, GM Global B/VIP) via legal user/shop credentials
     - **ISO 9141-2 & ISO 14230-4 (KWP2000)** K-Line (Pin 7) & L-Line (Pin 15)
     - **SAE J1850 PWM** (Pins 2 & 10 — legacy Ford 1996–2007) & **SAE J1850 VPW** (Pin 2 — legacy GM/Chrysler 1996–2007) *(Rev A EVT note: pull-down/RX-only validation path; full 8 V high-side VPW TX deferred to Rev B if required)*
     - **Single-Wire CAN (GMLAN / SW-CAN, Pin 1)** — legacy GM body/chassis
3. **Hardware-Enforced Anti-Brick, Stationary-Write & EV-Safe Guarantees:**
   - **Real-Time VBAT & Ripple Monitor:** Load-switched precision voltage divider + 16-bit ADC sampling Pin 16 (`VBAT`, 6 V–32 V rated for 12 V and 24 V vehicles).
   - **Write-Interlock & Stationary-Only Policy:** Firmware refuses ECU coding/flashing/actuation commands if `VBAT < 12.4 V`, if voltage sag exceeds `> 0.3 V / 100 ms`, OR if vehicle speed `> 0 km/h` (hard safety guard for EU PLD 2024/2853 & stationary-use compliance).
   - **Physical User Feedback:** 2× addressable RGB status LEDs (`LED1`, `LED2` behind Matte White light-baffle tubes and `0.45 mm` sealed white shine-through diffuser skin — zero epoxy) + 4 kHz miniature piezo buzzer (`BZ1` under sealed `1.0 mm` blind diaphragm + Braun 3×3 cosmetic dots) alerting immediately to voltage sag during active flashing.
   - **Onboard Snapshot Vault:** Dedicated **16 MB SPI NOR Flash (`W25Q128JVSIQ` Basic on `SPI4`)** (non-volatile, immune to host PC/phone crash) storing pre-write ECU coding / As-Built / adaptation snapshots indexed by VIN + ECU address + UTC timestamp + CRC-32 / SHA-256 checksum.
   - **EV-Safe Ultra-Low Sleep (`< 0.50 mA` hard limit, `< 0.20 mA` design target at 12.6 V):** Load-switched protocol front-end rails + wireless radio shutdown (`P3V3_ESP = 0 µA`) on ignition-off / bus-inactivity timeout so leaving the unit plugged into an EV (e.g., Kia EV6 / Ioniq 5) never depletes the 12 V auxiliary battery.

---

## 2. J1962 16-Pin Electrical Mapping & Dynamic Pin-Mux

| J1962 Pin | Standard / OEM Function | Locked Rev A Hardware Interface (`spec.yaml`) |
| :--- | :--- | :--- |
| **1** | GM SW-CAN (GMLAN) / **DoIP Option 2 ETH_RX+** / OEM IGN sense | **Relay K2 (`G6K-2F-Y`)**: NC → GM SW-CAN (`NCV7356D1R2G` via `TS3A24159` FDCAN3 mux) + analog IGN sense tap (`PA5`); NO → DoIP Option 2 RX+ (`HX1188NLT`) |
| **2** | SAE J1850 Bus+ (PWM / VPW) | Discrete automotive J1850 circuit driven/captured by STM32H723/H733 TIM1 (`PE9`/`PE11`/`PE12`) *(EVT Rev A: pull-down/RX-only)* |
| **3** | Ford MS-CAN+ / **DoIP Option 1 ETH_RX+** / Vendor CAN+ | **Relay K1 (`G6K-2F-Y`)**: NC → CAN-FD SIC Ch2 (`TJA1462AT/0Z`, `U4`); NO → DoIP Option 1 RX+ (`HX1188NLT`) |
| **4** | Chassis Ground | Star-grounded chassis return with `-60 V` P-MOSFET (`SP60P11P8`) reverse-polarity protection |
| **5** | Signal Ground | Clean signal reference ground (Kelvin-tied to Pin 4 at power entry) |
| **6** | ISO 15765 / Primary HS-CAN+ / CAN-FD SIC Ch1+ | Primary **CAN-FD SIC transceiver** (`TJA1462AT/0Z`, `U3`, ISO 11898-2:2024, **up to 8 Mbps**, ±40 V bus fault) *(EVT A/B test: depopulate `R8/R9` 120 Ω on 2 of 5 boards)* |
| **7** | ISO 9141-2 / ISO 14230-4 K-Line | Automotive LIN/K-Line transceiver **`NXP TJA1027T/20/1J`** (`U7`, **no TXD dominant timeout** for reliable 5-baud init) |
| **8** | DoIP Activation Line (Ethernet wake) / OEM Ignition | Switched 5 V activation driver (`Q11`/`Q7`) + **Pin 8-to-Pin 5 resistance sensing** (`PA4`) auto-detecting DoIP Option 1 vs Option 2 per ISO 13400-3 |
| **9** | **DoIP Option 2 ETH_RX-** / Vendor CAN or K-Line | **Relay K2 (`G6K-2F-Y`)**: NC → Vendor tap; NO → DoIP Option 2 RX- (`HX1188NLT`) |
| **10** | SAE J1850 Bus- (PWM) | Discrete J1850 PWM bus- interface |
| **11** | Ford MS-CAN- / **DoIP Option 1 ETH_RX-** / Vendor CAN- | **Relay K1 (`G6K-2F-Y`)**: NC → CAN-FD SIC Ch2 (`U4`); NO → DoIP Option 1 RX- (`HX1188NLT`) |
| **12** | DoIP ETH_TX+ (Option 1 & 2) / Vendor CAN+ | **Relay K3 (`G6K-2F-Y`)**: NC → CAN-FD SIC Ch3 (`U5`, shared w/ SW-CAN via `U13` `TS3A24159`); NO → DoIP TX+ (`HX1188NLT`) |
| **13** | DoIP ETH_TX- (Option 1 & 2) / Pre-2011 Ford FEPS tap | **Relay K3 (`G6K-2F-Y`)**: NC → CAN-FD SIC Ch3 (`U5`); NO → DoIP TX- (`HX1188NLT`) |
| **14** | ISO 15765 / Primary HS-CAN- / CAN-FD SIC Ch1- | Primary CAN-FD SIC transceiver Ch1- (`U3`) |
| **15** | ISO 9141-2 / ISO 14230-4 L-Line | Automotive LIN/L-Line transceiver **`NXP TJA1027T/20/1J`** (`U8`, paired with K-Line) |
| **16** | Battery Power (`VBAT`, 6 V–32 V rated) | Reverse-polarity P-MOSFET (`SP60P11P8`, `Q1`) + **ISO 7637-2 bidirectional 5 kW load-dump TVS (`5.0SMDJ24CA`, `D1`, SMC)** + polyfuse (`F1`) + precision VBAT/ripple ADC (`PA0`/`PA3`) + `TI TPS54360BDDAR` (`U11`) 60 V buck + `TI TPS7A1633DGNR` (`U12`) always-on sleep LDO |

> **DoIP vs. CAN-FD Signal Integrity:** Using 3× Omron `G6K-2F-Y DC5` miniature DPDT relays (`< 1 pF` contact capacitance, Telcordia 2500 V) cleanly isolates 100BASE-TX DoIP magnetics (`Pulse HX1188NLT`, 1650 Vrms) from CAN-FD / SW-CAN with `0 mA` coil draw in default CAN mode. Live `50 MHz` `REFCLKO` and 100BASE-TX DoIP eye diagram verification are tracked as Stage-2 bench bring-up tests (`bench/results/`).

---

## 3. Compute & Radio Architecture (Locked Rev A Dual-Domain Split)

To guarantee deterministic automotive bus timing (eliminating USB/BLE jitter and mid-flash bricking seen on cheap dongles) while fitting a compact `88.9 × 46.8 × 21.4 mm` direct-plug envelope, Rev A implements a **two-chip real-time + wireless split**:

1. **Real-Time Automotive Protocol MCU (`U1` — `STM32H723VGT6`, DS13313 LDO-only LQFP-100; pin-identical `STM32H733VGT6` HW-CRYP drop-in):**
   - **Specs:** 550 MHz Cortex-M7, 1 MB Flash, 564 KB SRAM, 80 I/O LDO-only LQFP-100 (`STM32H733VGT6` adds hardware `CRYP` AES-GCM / `HASH` / `PKA` for DoIP TLS 1.3 & EU CRA on the exact same pinout), **3× native FDCAN (up to 8 Mbps)**, **10/100 RMII Ethernet MAC** (paired with `LAN8742AI-CZ-TR` industrial PHY), embedded USB OTG FS, multi-UART for K/L-Line & AN2606 OTA, `J3` Tag-Connect `TC2030` SWD, and **16 MB SPI4 Snapshot Vault (`W25Q128JVSIQ`)**.
   - **Role:** Owns 100% of vehicle bus timing (ISO-TP, CAN-FD SIC, DoIP v2/v3/v4 TCP/UDP + TLS 1.3, KWP2000, J1850), VBAT + `0 km/h` safety interlock, relay pin-mux mutual exclusion, and onboard Snapshot Vault. Runs **zero HTTP / zero Web-UI / zero USB Ethernet bridging**.
   - **Why dedicated RT-MCU:** Completely immune to Wi-Fi/BLE/Web-UI interrupt latency, OS scheduling jitter, or host browser crashes.
2. **Wireless Companion & Direct Zero-App Web-UI Host (`U2` — `ESP32-S3-MINI-1-N8`, 8 MB Flash, 512 KB SRAM; pin-identical `-N4R2` 2 MB PSRAM alt):**
   - **Specs:** Pre-certified **CE RED** & **FCC `2AC7Z-ESP32S3MINI1`**, dual-core LX7, Wi-Fi 4 (2.4 GHz AP+STA) + BLE 5.0, **native programmable USB OTG + USB-Serial/JTAG (`IO19 D-` / `IO20 D+`)**, native **`SPI2` (FSPI) IOMUX (`IO10–IO13`)** + 2-pin hardware handshake (`ESP_IRQ` `IO4` + `ESP_HANDSHAKE` `IO5`), and open-drain `Q12` reset isolation to `U1` `MCU_NRST`.
   - **Role:** Runs the **single unified HTTP/WebSocket Web-UI server** for **both** wireless Wi-Fi (`192.168.4.1` / STA) and **direct wired USB-C** (`192.168.7.1` via TinyUSB `CDC-NCM` directly on `ESP32-S3` USB OTG, Wi-Fi/BLE radio OFF in software) — **zero user-installed apps and zero Web-UI load on `STM32`**. Hosts pre-compiled gzipped Pro Web-UI (`~60 KB` gz) and lazy per-platform `.json.gz` OEM packs (`~148 KB` gz total), exchanges compact binary diagnostic commands with `U1` over `20+ MHz` native FSPI `SPI2` (`SpiBridgeFrame`), and supports 1-cable recovery/OTA flashing of `U1` via `USART1` (`PA9`/`PA10`, ST AN2606). Hard-powered OFF (`0 µA` via `Q3` `ESP_PWR_EN`) during wired external J2534/DoIP pass-through or EV deep sleep.
3. **USB-C Wired Host & 1-Cable Dual-MCU Flashing (`J2` + `U15` `FSUSB42MUX`, `C11355`):**
   - `J2` (`TYPE-C-31-M-12`) feeds `USBLC6-2SC6` (`D8`) ESD + strict power-OR isolation (`D7`, `< 0.1 V` backfeed to `VBAT`) into **`U15` (`onsemi FSUSB42MUX`, 480 Mbps USB 2.0 2:1 switch, MSOP-10, `-40..+85 °C`)**:
     - **`USB_MUX_SEL = 0` (Default via `R47` `100 kΩ` pull-down):** Routes `J2` directly to **`U2` (`ESP32-S3` Pin 23 `IO19/D-` & Pin 24 `IO20/D+`)** for **both** Zero-App wired browser Web-UI (`CDC-NCM` USB Ethernet + Microsoft OS 2.0 descriptor `http://192.168.7.1`, zero STM32 involvement) **and** 1-cable blank-board flashing + wired ST AN2606 OTA of `U1` over `USART1` (Web-UI stays live throughout STM32 OTA!).
     - **`USB_MUX_SEL = 1` (Driven by `U1` `PE1` when Pass-Through armed):** Routes `J2` directly to **`U1` (`STM32H723`/`H733` embedded USB OTG Full-Speed `PA11`/`PA12`, `12 Mbps` signaling / `~7–8 Mbps` effective payload)** for deterministic wired third-party **J2534 / D-PDU / DoIP** OEM flashing while **`U2` is powered completely OFF (`0 µA`)**. Vehicle DoIP (`169.254.x.x` on `LAN8742AI`) stays strictly isolated from `U2`'s Web-UI subnet (`192.168.7.x`).
   - DoIP Ethernet provides 1650 Vrms galvanic isolation via `T1` (`HX1188NLT`).

---

## 4. Firmware & Host Software Stack

### Embedded Firmware Core (`firmware/` & `webui/`)
- **8 C++17 Zero-Exception/Zero-RTTI Modules (`safebridge_core`):** `WriteGuard`, `RelayPinMux`, `SnapshotVault`, `UdsObdCodec`, `DoipFrame`, `PowerSleepManager`, `SpiBridgeFrame`, `Stm32An2606Flasher` — verified with `9/9` ASan+UBSan suites and `-Werror` Cortex-M7 cross-compilation (`2,793 B .text / 0 B .bss`).
- **Auto-Generated Hardware & OEM Bindings:** `BoardPins.hpp` (from `spec.yaml`), `OemCatalog.hpp` (from `software/safebridge/oem/packs/`), and `WebAssets.hpp` (gzipped offline console from `webui/src/`).
- **Planned Firmware v1.0 Protocol Coverage (on EVT Silicon Bring-Up):**
  - Classic OBD-II (ISO 15031 / SAE J1979 Modes `0x01–0x0A`), **SAE J1979-2 (`OBDonUDS`)**, and **SAE J1979-3 (`ZEVonUDS`)** over CAN/CAN-FD & DoIP.
  - **ISO 13400-2:2025 (DoIP v2/v3/v4)** over ports `13400` & TLS `3496`, auto Option 1/2 detection via Pin 8.
  - **SAE J2534-1/-2** & **ISO 22900-2 (D-PDU)**, **UDS `0x29` PKI pass-through**, **SocketCAN / gs_usb / slcan**, and **ELM327 / STN** AT/ST compatibility.

### Companion Diagnostic Workbench & HIL Simulator (`software/`)
- **Pro Diagnostic & Telemetry Workbench (`software/webui/`):** Offline-first browser instrument with Dual Calibrated Themes (Swiss Daylight Bench + Graphite Night Bay), interactive physical-wire ECU Topology map, 10 Hz multi-channel `<canvas>` telemetry + recording/replay/CSV export, Precondition-Aware Part Replacement, Backups & 1-Click Restore, and OEM Pass-Through workflow.
- **OEM Plugin Database (`software/safebridge/oem/packs/`):** **37 declarative platform packs** across **20 OEM brand groups** (+ `generic_obd2` universal fallback) and **63 shared maintenance/part-replacement workflow templates** with explicit per-item provenance (`VERIFIED_STANDARD`, `COMMUNITY_VERIFIED`, `OEM_DOC_REF`, `REQUIRES_BENCH_VERIFY`).
- **HIL Vehicle & OBD-II Bench Simulator (`software/simulator-ui/` at `/simulator`):** Independent hardware-in-the-loop simulator with virtual gauges, 5 road scenarios, electrical fault sliders/presets (weak battery, crank dip, bad diode ripple, moving speed), per-ECU DTC injection, and mock OEM/EU SERMI token signer.

---

## 5. Resolved Stage-1 Decisions & Stage-2 EVT Bench Gates

All Stage-1 EE, CAD, and firmware digital gates passed (`product/reviews/gate-stage1-2026-12-06-final.md`, `GO` for 5× unbranded EVT prototypes). The following physical proof items must be measured on real EVT Rev A boards and committed under `bench/results/`:

1. **EV Deep Sleep Current:** Measure `< 0.50 mA` across `Q1`, `D1`, `F1`, `U12`, `U1` STOP/STANDBY, and load-switched VBAT divider.
2. **DoIP 100BASE-TX & `50 MHz` `REFCLKO`:** Verify `LAN8742AI` (`U6.14`) → `PA1` clock integrity and 100BASE-TX eye diagram through `G6K-2F-Y` relay contacts.
3. **ISO 7637-2 & Thermal Rise:** Verify Pulse 5b clamping and steady-state enclosure ΔT under simultaneous DoIP + CAN-FD load.
4. **Wireless Dual-MCU OTA:** Verify `ESP32-S3` → `STM32H723`/`H733` AN2606 flashing over `USART1` (`PA9`/`PA10`) + `J3` `TC2030` SWD access.
5. **Physical 3-Part Wide-Top Exo-Visor Fit:** Verify `OBD2-Shop 110169` 360° `1.70 mm` crevice retention, flush USB-C insertion, `SW1` C-spring click life, `LED1`/`LED2` visibility through the `0.45 mm` Matte White diffuser skin, `BZ1` 4 kHz SPL through `1.0 mm` diaphragm, `1.05 mm` Signal Orange U-Visor bonding, and M2.5 blind boss torque.
6. **CAN1 Termination A/B Test:** Compare real-vehicle HS-CAN loading with `R8/R9` 120 Ω populated vs. depopulated on 2 of 5 EVT boards.
