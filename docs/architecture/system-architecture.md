# System Architecture Specification (Stage 0)

**Product:** `SafeBridge VCI` — Universal Anti-Brick OBD-II VCI & Guided Part-Replacer
**Form Factor:** Direct-plug J1962 OBD-II dongle with recessed USB-C + Wi-Fi/BLE
**Date:** 2026-12-05
**Status:** Stage-0 Baseline (awaiting Stage-1 silicon lock & mechanical envelope sign-off)

---

## 1. Architectural Mandates

1. **Direct-Plug Compact Mechanical Form Factor with Recessed USB-C:**
   - Integrates a ruggedized automotive-grade **16-pin SAE J1962 male connector** directly onto the main PCB assembly (with mechanical strain-relief ribs transferring extraction/knee-bump loads to the PC/ABS housing, never solely to solder joints).
   - **Recessed / guarded USB-C receptacle** on the rear face (right-angle or low-profile plug clearance) providing high-speed wired host transport for **J2534 / D-PDU flashing**, SocketCAN, firmware updates, and debug.
   - Optional short low-profile J1962 extension cable offered as an accessory for deeply recessed dash OBD ports.
2. **Maximum Classic + Next-Gen OBD-II Read/Clear Compatibility (1996–2030+):**
   - Must physically and logically support **every legislated legacy AND newest 2025–2027+ OBD/EV standard** so L1 read/clear diagnostics work across the entire vehicle fleet:
     - **ISO 15765-4 / CAN 2.0A/B & CAN-FD SIC** (Signal Improvement Capability per **ISO 11898-2:2024**, up to **8 Mbps**, pin-compatible drop-in upgrade path toward CAN XL SIC)
     - **ISO 13400-2:2025 (DoIP Edition 3, protocol version `0x04`) + TLS 1.2/1.3 (port 3496 & 13400)** over 100BASE-TX Ethernet supporting **BOTH ISO 13400-3/-4 Option 1** (`Pins 3/11 RX, 12/13 TX`) **AND Option 2** (`Pins 1/9 RX, 12/13 TX`) with automatic **Pin 8-to-Pin 5 resistance sensing** & switched activation line
     - **SAE J1979-2 (`OBDonUDS`)** and **SAE J1979-3 (`ZEVonUDS` — mandated for 40% of MY2026 and 100% of MY2027+ EVs/PHEVs under CARB CCR §1962.5)** over **both CAN/CAN-FD AND DoIP** (critical because MY2026+ EVs may expose legislated diagnostics over DoIP *only*, without CAN OBD!)
     - **UDS Service `0x29` (Certificate-Based PKI Authentication)** alongside legacy `0x27` SecurityAccess to support 2024–2027+ UNECE R155 gateways (SFD/SFD2, MB ZenZefi, BMW, Hyundai/Kia SGW, GM Global B/VIP) via legal user/shop credentials
     - **ISO 9141-2 & ISO 14230-4 (KWP2000)** K-Line (Pin 7) & L-Line (Pin 15)
     - **SAE J1850 PWM** (Pins 2 & 10 — legacy Ford 1996–2007) & **SAE J1850 VPW** (Pin 2 — legacy GM/Chrysler 1996–2007)
     - **Single-Wire CAN (GMLAN / SW-CAN, Pin 1)** — legacy GM body/chassis
3. **Hardware-Enforced Anti-Brick, Stationary-Write & EV-Safe Guarantees:**
   - **Real-Time VBAT & Ripple Monitor:** Precision voltage divider + high-speed ADC + hardware comparator sampling Pin 16 (`VBAT`, 6 V–32 V rated for 12 V and 24 V vehicles).
   - **Write-Interlock & Stationary-Only Policy:** Firmware refuses ECU coding/flashing/actuation commands if `VBAT < 12.4 V`, if voltage sag exceeds `> 0.3 V / 100 ms`, OR if vehicle speed `> 0 km/h` (hard legal/safety guard for EU PLD 2024/2853 & stationary-use compliance).
   - **Physical User Feedback:** Tri-color high-visibility status LEDs (Power/VBAT health, Bus Activity, Armed/Writing) + miniature piezo buzzer alerting immediately to voltage sag during active flashing.
   - **Onboard Snapshot Vault:** Dedicated **16–32 MB QSPI NOR Flash** (non-volatile, immune to host PC/phone crash) storing pre-write ECU coding / As-Built / adaptation snapshots indexed by VIN + ECU address + UTC timestamp + SHA-256 checksum.
   - **EV-Safe Ultra-Low Sleep (`< 0.5 mA` at 12.6 V):** Load-switched protocol front-end rails + wireless radio shutdown on ignition-off / bus-inactivity timeout so leaving the unit plugged into an EV (e.g., Kia EV6 / Ioniq 5) never depletes the 12 V auxiliary battery.

---

## 2. J1962 16-Pin Electrical Mapping & Dynamic Pin-Mux

| J1962 Pin | Standard / OEM Function | Hardware Interface Requirement |
| :--- | :--- | :--- |
| **1** | GM SW-CAN (GMLAN) / **DoIP Option 2 ETH_RX+** / OEM vendor-specific (VAG/BMW IGN sense) | **Programmable Pin-Mux** routing to SW-CAN transceiver (NCV7356/TH8056 class) OR DoIP Option 2 RX+ + analog IGN sense tap |
| **2** | SAE J1850 Bus+ (PWM / VPW) | J1850 PWM/VPW transceiver circuit (5 V / 8 V VPW TX/RX with bus arbitration) |
| **3** | Ford MS-CAN+ / **DoIP Option 1 ETH_RX+** / Vendor CAN+ | **Programmable Analog Crosspoint / Pin-Mux** routing to CAN-FD SIC Ch2 OR DoIP Option 1 Ethernet PHY magnetics |
| **4** | Chassis Ground | Star-grounded chassis return with reverse-polarity protection |
| **5** | Signal Ground | Clean signal reference ground (Kelvin-tied to Pin 4 at power entry) |
| **6** | ISO 15765 / Primary HS-CAN+ / CAN-FD SIC Ch1+ | Primary **CAN-FD SIC transceiver** (ISO 11898-2:2024, **up to 8 Mbps**, ±58 V bus fault protected, e.g., **NXP `TJA1462A`/`TJA1463A`** or **TI `TCAN1462`**) + software-switchable 120 Ω termination |
| **7** | ISO 9141-2 / ISO 14230-4 K-Line | Automotive K-Line transceiver (e.g. L9637D / MC33660 class, short-to-VBAT protected) |
| **8** | DoIP Activation Line (Ethernet wake) / OEM Ignition | Switched 5 V / 12 V activation driver + **Pin 8-to-Pin 5 resistance sensing** (auto-detects DoIP Option 1 vs Option 2 per ISO 13400-3) |
| **9** | **DoIP Option 2 ETH_RX-** / Vendor CAN or K-Line | **Programmable Pin-Mux** routing to DoIP Option 2 RX- OR CAN-FD SIC Ch2/Ch3 OR K-Line |
| **10** | SAE J1850 Bus- (PWM) | J1850 PWM differential driver/receiver |
| **11** | Ford MS-CAN- / **DoIP Option 1 ETH_RX-** / Vendor CAN- | **Programmable Analog Crosspoint / Pin-Mux** routing to CAN-FD SIC Ch2 OR DoIP Option 1 Ethernet PHY magnetics |
| **12** | DoIP ETH_TX+ (Option 1 & 2) / Vendor CAN+ | **Programmable Pin-Mux** routing to DoIP Ethernet PHY magnetics OR CAN-FD SIC Ch3 |
| **13** | DoIP ETH_TX- (Option 1 & 2) / Pre-2011 Ford 18 V FEPS | **Programmable Pin-Mux** routing to DoIP Ethernet PHY magnetics OR CAN-FD SIC Ch3 *(Stage-1 trade-off: optional 18 V FEPS boost on Pin 13)* |
| **14** | ISO 15765 / Primary HS-CAN- / CAN-FD SIC Ch1- | Primary CAN-FD SIC transceiver Ch1- |
| **15** | ISO 9141-2 / ISO 14230-4 L-Line | Automotive L-Line driver/receiver (paired with K-Line) |
| **16** | Battery Power (`VBAT`, 9 V–32 V nominal) | Reverse-polarity MOSFET + **ISO 7637-2 Pulse 5a/5b load-dump TVS** + polyfuse + precision VBAT/ripple ADC + high-efficiency automotive buck (e.g. TPS54302 / LMR36506 class) |

> **Critical Stage-1 EE Constraint (DoIP vs. CAN-FD on Pins 3/11/12/13):** Standard 100BASE-TX Ethernet (DoIP) demands tightly matched 100 Ω differential impedance and low parasitic capacitance (`< 3 pF`). High-voltage automotive analog muxes add capacitance and must be carefully selected (e.g., high-bandwidth DPST/DPDT signal relays or ultra-low-capacitance automotive high-speed switches isolated behind DoIP magnetics) and verified via SPICE + TDR/S-parameter checks in Stage 1.

---

## 3. Compute & Radio Architecture (Dual-Domain Split)

To guarantee deterministic automotive bus timing (killing the USB/BLE jitter and mid-flash bricking seen on cheap dongles) while fitting a direct-plug OBD-II envelope, the Stage-0 baseline recommends a **two-chip real-time + connectivity split** (to be finalized in Stage 1):

1. **Real-Time Automotive Protocol MCU (Primary):**
   - **Candidate Class:** `STM32H7` (`STM32H723`/`H743`/`H735` with hardware crypto CRYP/HASH/PKA for **DoIP TLS 1.3** & **EU CRA secure boot**) or `STM32H563`/`H573` — requiring **2–3× native FDCAN peripherals (up to 8 Mbps)**, **10/100 Ethernet RMII MAC** for DoIP, **USB HS/FS**, hardware crypto engine for **TLS 1.3 (ISO 13400-2:2025)** & **UDS `0x29` PKI**, multi-UART for K/L-Line, and **16–32 MB QSPI Snapshot Vault**.
   - **Role:** Owns 100% of vehicle bus timing (ISO-TP, CAN-FD SIC up to 8 Mbps, DoIP v2/v3/v4 TCP/UDP + TLS 1.3 stack via lwIP + mbedTLS, J1850, KWP2000), VBAT + `0 km/h` safety interlock, pin-mux control, and onboard snapshot vault.
   - **Why dedicated RT-MCU:** Immune to Wi-Fi/BLE radio interrupt latency, OS scheduling jitter, or host app crashes.
2. **Wireless Companion SoC (Secondary):**
   - **Candidate Class:** `ESP32-C6` or `ESP32-S3` module (pre-certified FCC/CE RED modular approval dramatically lowers EMC/RED certification risk and cost!).
   - **Role:** Provides **Wi-Fi 2.4 GHz (AP + STA) & BLE 5.0** transport to smartphones/tablets/laptops via high-speed SPI/UART bridge to the RT-MCU. Powered down completely (`0 mA`) during USB-C wired J2534 flashing or EV deep sleep.
3. **USB-C Wired Host Interface:**
   - Connected directly to the Real-Time Protocol MCU (with ESD protection + USB-C CC resistors + isolated ground/power management so USB 5 V never back-feeds Pin 16 `VBAT` or creates hazardous ground loops with a mains-grounded shop laptop!).
   - **Safety Note:** Consider digital USB isolation (e.g. ADuM3165/ISOUSB211 class) in Stage 1 to prevent shop laptop ground-loop faults during 100 A battery-maintainer flashing sessions.

---

## 4. Firmware & Host Software Protocol Stack

### Firmware v1.0 (Universal Open Core — Ships on Day 1)
- **Classic + Next-Gen OBD/EV Read Engine:**
  - Full legacy **ISO 15031 / SAE J1979** (Modes `0x01–0x0A`) across CAN, K-Line, and J1850.
  - Native **SAE J1979-2 (`OBDonUDS`)** and **SAE J1979-3 (`ZEVonUDS`)** over **both CAN/CAN-FD AND DoIP** — enabling full unauthenticated EV traction battery SoH, charging/thermal, and propulsion DTC reading on **MY2026–2030+ EVs & PHEVs** (BMW Neue Klasse, MB MB.OS, VAG MEB/PPE, GM Ultium, Ford EV, Hyundai/Kia E-GMP).
- **ISO 13400-2:2025 (DoIP Edition 3) Engine:**
  - Supports protocol versions `0x02`, `0x03`, and **`0x04` (2025)**, UDP/TCP port `13400` + **TLS 1.2/1.3 port `3496`**, auto-discovery of Option 1 vs Option 2 pinouts via Pin 8 sensing.
- **Open Standard Emulation & Drivers:**
  - **SAE J2534-1 (v04.04) & J2534-2** (CAN-FD, Pin-Switched CAN, SW-CAN, ISO 15765, ISO 9141, ISO 14230, J1850, DoIP) — EV-code-signed Windows DLL.
  - **ISO 22900-2 (D-PDU API)** — required by modern VAG ODIS, BMW ISTA, and MB XENTRY.
  - **UDS Service `0x29` (PKI Auth)** pass-through support for legal OEM/AutoAuth/SERMI credential sessions.
  - **SocketCAN / gs_usb / slcan** — native Linux & SavvyCAN support.
  - **ELM327 v2.3 / STN2120-compatible AT/ST command set** — Day-1 plug-and-play with FORScan, BimmerCode, BimmerLink, Car Scanner, Torque, and Home Assistant.
- **Anti-Brick Firmware Services:**
  - Continuous VBAT + ripple telemetry stream; hard write-interlock `< 12.4 V`.
  - Onboard Snapshot Vault API (`SNAPSHOT_READ`, `SNAPSHOT_VERIFY`, `SNAPSHOT_RESTORE`).
  - Built-in self-test / loopback verification mode (verifies all CAN-FD channels, pin-mux relays/switches, K-Line, and DoIP PHY without a car).

### Companion App Roadmap (100% Offline-First, Zero Subscription Brick)
- **Wave 1 (Launch):**
  - Universal Classic OBD-II reader/cleaner/live-grapher/freeze-frame/I/M readiness (all 1996–2026+ vehicles).
  - Precondition-checked Guided Part-Replacement & Recalibration workflows (top 8 jobs: **BMS Battery Registration, EPB Rear Brake Service, SAS Calibration, DPF/GPF Regen & Reset, Throttle Body Relearn, ABS Bleed, Injector IMA Coding, Oil/Service Reset**) + **Hyundai/Kia DCT Clutch Relearn & E-GMP ICCU/12 V Diagnostics**, targeting **VAG + Kia/Hyundai** first.
  - One-click **Pre-Write Backup & Diff Viewer** backed by the hardware Snapshot Vault.
- **Wave 2 (Expansion):**
  - Deep native guided part-replacement & safe coding workflows for **BMW/Mercedes-Benz** and **Ford/GM** (including As-Built diff/rollback guardian).

---

## 5. Stage-1 Engineering Open Decisions (Next Gate)

Before drafting SKiDL schematics and CadQuery mechanical enclosures, resolve these 4 Stage-1 architecture choices:

1. **RT-MCU + DoIP PHY Selection:** Confirm exact automotive/industrial MCU with `>= 2× FDCAN` + `RMII Ethernet MAC` + `USB HS/FS` (e.g., `STM32H723/H743` vs `STM32H563` + `LAN8742A` / `DP83848` PHY) vs. LCSC/JLCPCB live stock & Extended-part fee impact.
2. **Legacy J1850 PWM/VPW Strategy:** Dedicated legacy IC (e.g., STN2120/STN2255 hybrid co-processor, noting licensing/cost) vs. discrete J1850 transceiver + RT-MCU timer state machine (zero third-party royalty, full open-source firmware ownership).
3. **18 V FEPS on Pin 13 (Pre-2011 Ford):** Include compact 18 V current-limited boost on Pin 13 (~€0.80 BOM, est.) or defer?
4. **USB Galvanic Isolation & Mechanical Envelope:** Target outer dimensions (e.g., `~62 × 46 × 26 mm` direct-plug envelope) balancing knee clearance, 4-layer PCB area for pin-mux + DoIP magnetics + J1850 + ESP32-C6 antenna keepout, and thermal budget (`< 2.5 W` worst-case continuous load).
