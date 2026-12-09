# SafeBridge VCI

**Universal Anti-Brick OBD-II VCI, Precision Telemetry Instrument & Guided Part-Replacer**

SafeBridge VCI is a direct-plug SAE J1962 diagnostic interface and 100% offline workshop workbench engineered to eliminate ECU bricking during coding, flashing, and part replacement. It pairs full `1996–2030+` automotive physical layers (`3× CAN-FD SIC`, `DoIP Option 1/2 + TLS 1.3`, `K/L-Line`, `GM SW-CAN`, `J1850`) with a hardware-enforced voltage/motion write interlock, an onboard `16 MB` NOR backup vault, and a unified companion + on-device instrument UI.

| Dimension | Rev A Specification / Status |
| :--- | :--- |
| **Program Stage** | `STAGE_2_EVT_PROCUREMENT_AND_BRINGUP` (`0` physical units built — pre-EVT Gate Review: **`GO`**) |
| **Hardware Platform** | `STM32H735VGT6` (550 MHz M7) + `ESP32-C6-MINI-1-N8` (Wi-Fi 6 / BLE 5.3) · `56.0 × 41.0 mm` 4-Layer PCB (`137` parts, `162` nets, `DRC = 0`) |
| **Enclosure** | `78.9 × 46.8 × 21.4 mm` 3-part Wide-Top Exo-Visor: Night Graphite base + Matte White flush optical core + glued `1.05 mm` Signal Orange U-Visor (`Solids = 1`, `0.0 mm³` interference) |
| **Vehicle Coverage** | `37` OEM platform packs across `20` brand groups + `63` shared maintenance templates + universal `1996–2030+` OBD-II / OBDonUDS / ZEVonUDS |
| **Offline Sovereignty** | Zero cloud serial activation, zero forced subscriptions — core OBD-II, J2534/D-PDU, SocketCAN, raw UDS & local workflows run offline |

> **Physical Proof & Stage-Gate Honesty:** Digital verification is complete (`28/28` EDA/SPICE/CPL, `5/5` CAD, C++17 ASan/UBSan + Cortex-M7 `-Werror` firmware, and `15/15` companion software tests passing; see [`product/reviews/gate-stage1-2026-12-06-final.md`](product/reviews/gate-stage1-2026-12-06-final.md)). Physical bench validation (EV `< 0.50 mA` deep sleep, 50 MHz RMII clock, DoIP eye diagram, AN2606 OTA recovery, thermal rise, and PA12-FR enclosure fit) will be committed under `bench/results/` upon EVT bring-up.

---

## Core Engineering Pillars

- **Anti-Brick Hardware Safety & Onboard Backup Vault:** Precision `VBAT` + AC ripple sensing, physical RGB LED + `4 kHz` piezo alerts, and a hard write-interlock blocking ECU writes below `12.4 V`, above `300 mV / 100 ms` voltage sag, or while moving (`> 0 km/h`). Every mutating routine saves a CRC-32 / SHA-256 verified backup into the onboard **16 MB SPI NOR Flash (`W25Q128JVSIQ`)** before writing, with 1-click rollback immune to host crashes.
- **Full `1996–2030+` Physical Layer Coverage in One Direct-Plug Body:** `3× NXP TJA1462AT/0Z` CAN-FD SIC transceivers (up to `8 Mbps`), `LAN8742AI` + `1650 Vrms` DoIP magnetics with `3× Omron G6K-2F-Y` mutual-exclusion relays for automatic **DoIP Option 1 & Option 2** switching (`0 mA` coil default), dual `TJA1027T` K/L-Line, `NCV7356` GM SW-CAN, and discrete `SAE J1850` RX.
- **1-Cable USB-C Bring-Up & Deterministic Pass-Through (`U15 FSUSB42MUX`):** A `480 Mbps` USB 2.0 2:1 switch routes the flush USB-C port to `ESP32-C6` native USB-Serial/JTAG by default when `STM32H735` is blank/reset (allowing 1-cable factory flashing and ST AN2606 recovery with zero internal debug headers), then switches directly to `STM32H735` USB OTG FS (`PE1 = HIGH`) for deterministic wired J2534 / D-PDU / DoIP pass-through while powering `ESP32-C6` completely off (`0 µA`).
- **EV-Safe Deep Sleep (`< 0.50 mA` Hard Limit):** Ignition-off / bus-idle power gating shuts down high-current rails and wireless silicon so EV 12 V auxiliary batteries are never drained.
- **Honest OEM Security & Compliance Boundaries:** Cryptographically signed OEM security gates (VAG SFD2, BMW Secure Coding 2.0, MB ZenZefi/SCN, Stellantis/Renault SGW, EU SERMI) are never claimed as bypassed — SafeBridge acts as a clean J2534 / D-PDU / DoIP pass-through bridge while owning L1–L3 diagnostics offline. Emissions defeat and downward odometer rollback are hard-blocked (`LEG-1`..`LEG-7`).

---

## Companion Diagnostic Workbench & HIL Simulator

Both the companion workbench (`software/webui/`) and the embedded ESP32-C6 offline AP console (`webui/src/`, `8.0 KB` gzipped in flash) share a calibrated **Hybrid Tactile Instrument** design system (**Night Bay** matte graphite & **Daylight Bench** warm stone) with strict dual-accent role separation (**Signal Orange** for hardware actions/CTAs; **Precision Blue** for telemetry/selection; **Emerald / Golden Yellow / Crimson** reserved exclusively for vehicle health and safety interlocks).

### 1. Vehicle Network & ECU Topology (Daylight Bench)
Routes automatically by VIN (ISO 3780 WMI + ISO 3779 10th-digit model year + VDS) and renders a Gateway-rooted physical bus diagram (`HS-CAN-FD`, `MS-CAN`, `DoIP Opt 1/2`, `GM SW-CAN`). Selecting any ECU reveals part/calibration IDs, freeze-frame DTCs, **live 10 Hz UDS `0x22` module measurements** with 1-click **`Plot →`** links into the oscilloscope, and unobtrusive provenance attribution.

![SafeBridge VCI Vehicle and ECU Topology in Hybrid Daylight Bench](docs/assets/ui-topology-daylight.png)

### 2. Multi-Channel Oscilloscope & Replay Engine (Night Bay)
High-DPI `60 fps` `<canvas>` waveform engine supporting **Stacked** (scrollable minimum-height lanes with click-to-expand hero focus) and **Overlaid** (adaptive multi-Y-axis real engineering scales with automatic same-unit sharing) views, **`Auto Y` / `Full Y`** `1-2-2.5-5` engineering auto-scaling, inline de-overlapped crosshair value pills, overview viewport scrubber, drive recording, timestamped flags, and CSV export.

![SafeBridge VCI Multi-Channel Live Telemetry Oscilloscope in Hybrid Night Bay](docs/assets/ui-telemetry-night.png)

### 3. Precondition-Guided Part Replacement & Interactive Routine Runner
Evaluates live vehicle preconditions (`VBAT >= 12.4 V`, voltage stability, AC ripple, `0 km/h` stationary lock, ignition KL15, hood latch, and thermal margin) before arming any write. Multi-step calibration routines (EPB pad service, injector IMA coding, DPF ash reset, CKP variation learn, dynamic ADAS camera/radar road calibration) run through a stateful UDS `0x31` routine runner with live criteria tracking, `0x3E` keep-alive, automatic pre-write backup, and safe abort (`0x31 0x02`).

![SafeBridge VCI Precondition-Guided Part Replacement Workbench](docs/assets/ui-part-replacement.png)

### 4. Isolated HIL Vehicle & OBD-II Bench Simulator (`/simulator`)
Kept strictly separate from the workshop User UI (`/`), the HIL simulator exercises all 37 OEM platforms without a physical vehicle—driving virtual gauges across 5 road scenarios, injecting electrical/speed/thermal faults (`11.6 V` weak battery, `9.6 V` crank dip, `580 mV` diode ripple, moving vehicle, `4000 RPM` throttle snap, cold coolant), toggling per-ECU bus faults/DTCs, and signing mock OEM / EU SERMI unlock challenges.

![SafeBridge HIL Vehicle and OBD-II Hardware Bench Simulator](docs/assets/ui-hil-simulator.png)

---

## Rev A Hardware & Mechanical Architecture

### 4-Layer Direct-Plug PCB (`56.0 × 41.0 × 1.6 mm`)
Generated reproducibly from a single source of truth ([`hardware/product/spec.yaml`](hardware/product/spec.yaml)) using SKiDL, 2-stage OR-Tools CP-SAT placement, native FastRoute autorouting, octilinear copper smoothing, and copper-extracted `ngspice` verification (**137 parts, 162 nets, DRC = 0, 0 unrouted, 10/10 ngspice PASS, 0 CPL audit failures**).

![SafeBridge VCI Rev A 4-Layer PCB Top and Bottom Layout](docs/assets/pcb-rev-a-layout.png)

### Parametric 3-Part Wide-Top Exo-Visor Enclosure (`78.9 × 46.8 × 21.4 mm`)
Parametric CadQuery 3-part direct-plug enclosure ([`mechanical/cad/enclosure.py`](mechanical/cad/enclosure.py)) matching the authentic wide-top trapezoidal `OBD2-Shop 110169` SAE J1962 connector with **360° corpus crevice capture** (`1.56 mm` collar locked into the connector's `1.70 mm` retention groove — zero gap, zero pin load). Pairs a **Night Graphite** base chassis, a **Matte White** flush optical core (`0.45 mm` zero-epoxy white shine-through RGB diffuser skin, C-spring `SW1`, sealed `1.0 mm` `BZ1` diaphragm + Braun 3×3 dots, `4× M2.5` blind bosses), and a thin `1.05 mm` glued **Signal Orange (`#F05A1A`)** U-Visor (`Solids = 1`, `0.0 mm³` interference, flush top & rear wall).

![SafeBridge VCI Rev A Direct-Plug Enclosure Assembled and Exploded CAD](docs/assets/enclosure-rev-a-cad.png)

### Rev A Hardware Bill of Materials Summary

| Subsystem | Rev A Component (`hardware/product/spec.yaml`) | Function |
| :--- | :--- | :--- |
| **Real-Time MCU** | `STM32H735VGT6` (550 MHz Cortex-M7, LQFP-100) | 3× FDCAN, RMII Ethernet, USB OTG FS, HW CRYP/HASH/PKA (DoIP TLS 1.3 & EU CRA) |
| **Wireless & On-Device UI** | `ESP32-C6-MINI-1-N8` (`-H8` alt, 8 MB Flash) | Pre-certified Wi-Fi 6 / BLE 5.3, gzipped offline console (`8.0 KB`), SPI2 bridge & AN2606 OTA |
| **1-Cable USB-C Mux** | `TYPE-C-31-M-12` + `USBLC6-2SC6` + `onsemi FSUSB42MUX` (`U15`) | Default routes USB-C to `ESP32-C6` USB-JTAG for 1-cable blank flashing; `PE1=1` switches to `STM32H735` |
| **CAN-FD SIC (×3)** | `3× NXP TJA1462AT/0Z` (SOIC-8, AEC-Q100) | ISO 11898-2:2024 CAN-FD SIC up to `8 Mbps`, `±40 V` bus fault, `2 µA` standby |
| **DoIP Ethernet & Mux** | `LAN8742AI` + `HX1188NLT` (`1650 Vrms`) + `3× Omron G6K-2F-Y` | Automatic DoIP Option 1 (Pins 3/11) & Option 2 (Pins 1/9) `100BASE-TX` switching (`0 mA` coil default) |
| **Legacy & Single-Wire** | `2× NXP TJA1027T/20/1J` + `onsemi NCV7356` + `TS3A24159` | ISO 9141-2 / KWP2000 K/L-Line, GM SW-CAN, discrete `SAE J1850` RX path |
| **Backup Flash Vault** | `Winbond W25Q128JVSIQ` (`16 MB` SPI4 NOR, JLCPCB Basic) | Pre-write ECU coding/adaptation backup & atomic rollback |
| **Automotive Power** | `SP60P11P8` (`-60 V` FET) + `5.0SMDJ24CA` (`5 kW` TVS) + `TPS54360BDDAR` + `TPS7A1633DGNR` | `6–32 V` (12 V & 24 V vehicles), ISO 7637-2 Pulse 5b clamping, `< 0.50 mA` EV sleep target |

### Audited Unit Economics Snapshot *(Provisional Estimates — `product/economics.yaml`)*

| Build Tier | Volume | Landed COGS (Est.) | Gross Margin @ €199 ex-VAT | Enclosure / Build Process |
| :--- | :---: | :---: | :---: | :--- |
| **EVT Prototype** | `5 u` | `€189.00` | `5.0%` | 4L Standard PCBA + external MCU/radio/J1 + JLC3DP PA12-FR |
| **DVT Pilot** | `50 u` | `€80.50` | `59.5%` | 4L Standard PCBA + MJF PA12-FR batch |
| **PVT Production** | `500 u` | `€50.50` | `74.6%` | 4L Standard PCBA + injection-molded PC-ABS UL94-V0 |

---

## Quick Start & Verification (Docker-First)

All EDA, CAD, firmware, and software toolchains run inside pinned Docker containers via [`compose.yaml`](compose.yaml) and [`scripts/drun.py`](scripts/drun.py)—no host KiCad, CadQuery, or ARM GCC installation is required.

### Launch the Companion Workbench & HIL Simulator
```bash
docker compose -f compose.yaml --profile lint run --rm -T -p 127.0.0.1:8765:8765 \
  lint "python3 software/safebridge/server/app.py --host 0.0.0.0 --port 8765"
```
- **Workshop User UI:** `http://127.0.0.1:8765/`
- **HIL Bench Simulator:** `http://127.0.0.1:8765/simulator`

### Run All Verification Suites
```bash
# 1. Companion software, 37 OEM packs, WriteGuard, Guided Procedures & REST API + linter (15 suites)
python3 scripts/drun.py lint "pytest -q software/tests/ && ruff check software/"

# 2. Hardware EDA: DRC, connectivity, chirality/pin-mux matrix, JLCPCB CPL & 10/10 ngspice (28 suites)
python3 scripts/drun.py eda "pytest -q hardware/tests/"

# 3. Mechanical CAD: single-solid integrity, blind-bore & interference checks (5 suites)
python3 scripts/drun.py cad "pytest -q mechanical/tests/"

# 4. Embedded firmware C++17 core: ASan + UBSan host suites + gzipped WebAssets check
python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build && cmake --build /tmp/fw-build && ctest --test-dir /tmp/fw-build --output-on-failure"

# 5. Repack ESP32-C6 offline Web UI -> firmware/generated/WebAssets.hpp (must stay < 16 KB gzip)
python3 scripts/drun.py fw "python3 webui/scripts/pack_webui.py"
```

---

## Repository Map & Documentation

| Path | Description |
| :--- | :--- |
| [`AGENTS.md`](AGENTS.md) | Engineering & product operating rules, binding pain pillars, and Docker verification contract |
| [`hardware/product/spec.yaml`](hardware/product/spec.yaml) | Single source of truth for Rev A BOM, pinout, `U15` USB-C mux, safety thresholds, and mechanical envelope |
| [`hardware/releases/evt-reva/README.md`](hardware/releases/evt-reva/README.md) | Frozen EVT Rev A manufacturing pack (Gerbers, JLCPCB BOM/CPL, `order_elsewhere.csv`, STEP shells) |
| [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md) | System architecture, J1962 16-pin mapping, dual-MCU split, 1-cable USB-C flashing, and Stage-2 bench gates |
| [`docs/architecture/stage1-silicon-and-bom-spec.md`](docs/architecture/stage1-silicon-and-bom-spec.md) | Locked Rev A silicon BOM, dual-sourcing, pin-mux topology, power/sleep & thermal budgets |
| [`docs/market/competitive-and-pain-analysis.md`](docs/market/competitive-and-pain-analysis.md) | Competitive benchmark matrix, EU 2026/699 & SERMI regulatory reality, and 7 customer pain pillars |
| [`docs/compliance/legal-risk-register.md`](docs/compliance/legal-risk-register.md) | Legal, emissions/odometer, EU PLD 2024/2853, CE/RED/CRA, OSS/CC-BY-SA, and trademark controls |
| [`software/docs/architecture-guidelines.md`](software/docs/architecture-guidelines.md) | SOLID/typed Python architecture and two-tier OEM manufacturer plugin contract |
| [`software/docs/ui-ux-guidelines.md`](software/docs/ui-ux-guidelines.md) | Hybrid Tactile Instrument visual system (Night Bay + Daylight Bench), oscilloscope & guided UX rules |
| [`software/docs/oem-data-sources.md`](software/docs/oem-data-sources.md) | Per-source provenance & licensing ledger for all 37 OEM platform packs & 63 workflow templates |
| [`product/state.yaml`](product/state.yaml) & [`product/economics.yaml`](product/economics.yaml) | Stage-gate ledger, physical proof tracker, open blockers, and audited `5u` / `50u` / `500u` unit economics |
