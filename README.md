# SafeBridge VCI

**Universal Anti-Brick OBD-II VCI, Pro Telemetry Workbench & Guided Part-Replacer.**

SafeBridge VCI combines a direct-plug SAE J1962 multi-protocol automotive interface (CAN-FD SIC 8 Mbps, DoIP Option 1 & 2 + TLS 1.3, K/L-Line, GM SW-CAN, J1850, flush USB-C, Wi-Fi 6 / BLE 5.3) with hardware-enforced ECU write safety, a 16 MB onboard Snapshot Vault, and a 100% offline diagnostic & part-replacement workbench.

> **Project Status (`STAGE_2_EVT_PROCUREMENT_AND_BRINGUP`):** `0` physical units built to date. Stage-1 hardware, CAD, firmware, and software digital gates are complete and pre-EVT gate reviewed (`GO` for 5× unbranded EVT prototypes; see [`product/reviews/gate-stage1-2026-12-06-final.md`](product/reviews/gate-stage1-2026-12-06-final.md), with `28/28` EDA/SPICE/CPL, `5/5` CAD, `9/9` FW, and `6/6` software tests passing). Physical bench proof (EV deep sleep, DoIP eye, AN2606 OTA, thermal rise, PA12-FR fit) will be committed under `bench/results/` upon EVT bring-up.

---

## Core Design Pillars

- **Anti-Brick Hardware Safety:** Real-time VBAT + AC ripple sensing, RGB LED & 4 kHz piezo alerts, hard write-interlock blocking ECU writes below `12.4 V`, above `300 mV / 100 ms` sag, or while moving (`> 0 km/h`), plus mandatory pre-write backup into the onboard **16 MB SPI NOR Snapshot Vault (`W25Q128JVSIQ`)**.
- **Zero-Subscription, 100% Offline Core:** No cloud serial activation, no forced subscriptions to retain OBD-II, J2534/D-PDU, ELM327/STN, SocketCAN, raw UDS, or local part-replacement workflows.
- **All-in-One Direct-Plug Hardware (`76.4 × 46.0 × 26.0 mm`):** 3× CAN-FD SIC channels, 3× Omron `G6K-2F-Y` pin-mux relays for automatic DoIP Option 1/2 switching, 1650 Vrms DoIP magnetics, K/L-Line, GM SW-CAN, flush USB-C, and load-switched Wi-Fi 6 / BLE 5.3.
- **EV-Safe Deep Sleep (`< 0.50 mA` target):** Shuts down high-current rails and radio on ignition-off / bus-idle so EV 12 V auxiliary batteries are never drained.
- **37 OEM Platform Packs & Honest Security Boundaries:** Clean-room declarative database covering **20 OEM brand groups** (+ universal `1996–2030+` OBD-II / OBDonUDS / ZEVonUDS fallback) and **63 shared maintenance templates**. Cryptographically signed OEM gates (VAG SFD2, BMW Secure Coding 2.0, MB ZenZefi/SCN, EU SERMI) are never bypassed and route cleanly through legal OEM pass-through.

---

## Companion Workbench & HIL Simulator

### 1. Vehicle & ECU Topology (Swiss Daylight Bench)
Connects by VIN (ISO 3780 WMI + ISO 3779 10th-digit model year + VDS routing) and renders every module grouped by physical wire (`HS-CAN-FD`, `MS-CAN`, `DoIP Opt 1/2`, `GM SW-CAN`). Selecting any ECU opens its part/calibration metadata, DTC freeze frames, provenance badges, live PIDs, and OEM pass-through status.

![Vehicle and ECU Topology in Daylight Bench Theme](docs/assets/ui-topology-daylight.png)

### 2. Live Multi-Channel Telemetry & Replay (Night Bay Oscilloscope)
High-DPI 60 fps `<canvas>` waveform engine streaming 10 Hz sensors in stacked or overlaid lanes with a `MIN 12.4 V` redline, inline sparklines, timeline overview scrubber, drive recording, bookmark flags, and CSV export. Notice the top guard badge automatically switching to **`WRITE LOCKED`** whenever vehicle speed is non-zero (`58 km/h`).

![Live Multi-Channel Telemetry in Night Bay Theme](docs/assets/ui-telemetry-night.png)

### 3. Precondition-Guided Part Replacement
Every mutating procedure (injector IMA coding, EPB service mode, BMS registration, DPF replacement ash reset, Haldex/DCT calibration, SAS zero-point) evaluates live vehicle preconditions (`VBAT >= 12.4 V`, voltage stability, alternator ripple, `0 km/h` stationary state, KL15 ignition, thermal margin) and automatically writes a verified pre-change snapshot before execution.

![Precondition-Guided Part Replacement Workbench](docs/assets/ui-part-replacement.png)

### 4. Isolated HIL Vehicle & OBD-II Bench Simulator (`/simulator`)
Kept strictly separate from the workshop User UI (`/`), the HIL simulator lets engineers test all 37 OEM platforms without a car—driving virtual instrument gauges across 5 road scenarios, injecting electrical/speed faults (`11.6 V` weak battery, `9.6 V` crank dip, `580 mV` diode ripple, moving vehicle), toggling ECU faults/DTCs, and signing mock OEM/EU SERMI challenges.

![HIL Vehicle and OBD-II Hardware Bench Simulator](docs/assets/ui-hil-simulator.png)

---

## Rev A Hardware & Mechanical Design

### 4-Layer Direct-Plug PCB (`56.0 × 41.0 × 1.6 mm`)
Designed from a single source of truth ([`hardware/product/spec.yaml`](hardware/product/spec.yaml)) using SKiDL, OR-Tools CP-SAT placement, FastRoute autorouting, and copper-extracted `ngspice` verification (**137 parts, 159 nets, DRC = 0, 0 unrouted, 10/10 ngspice PASS**).

![SafeBridge VCI Rev A 4-Layer PCB Top and Bottom Layout](docs/assets/pcb-rev-a-layout.png)

### Direct-Plug PA12-FR Enclosure (`76.4 × 46.0 × 26.0 mm`)
Parametric CadQuery clamshell ([`mechanical/cad/enclosure.py`](mechanical/cad/enclosure.py)) with 6-DOF PCB boss capture (`4× M2.5`), mechanical J1962 strain-relief cradle ribs, flush rounded USB-C bezel, C-shaped living-hinge cantilever button (`SW1`), opaque RGB LED baffle tubes behind a `0.40 mm` diffuser skin, and a sealed `1.0 mm` blind acoustic diaphragm over the 4 kHz buzzer (`Solids = 1`, `0.0 mm³` interference).

![SafeBridge VCI Rev A Direct-Plug Enclosure Assembled and Exploded CAD](docs/assets/enclosure-rev-a-cad.png)

### Locked Rev A Architecture Summary

| Subsystem | Rev A Component (`hardware/product/spec.yaml`) | Role |
| :--- | :--- | :--- |
| **Real-Time MCU** | `STM32H735VGT6` (550 MHz Cortex-M7, LQFP-100) | 3× FDCAN, RMII Ethernet, USB OTG, HW CRYP/HASH/PKA (DoIP TLS 1.3 & EU CRA) |
| **Wireless & On-Device UI** | `ESP32-C6-MINI-1-N8` (`-H8` alt, 8 MB Flash) | Pre-certified Wi-Fi 6 / BLE 5.3, gzipped offline console, SPI2 bridge & AN2606 OTA (`0 µA` when off) |
| **CAN-FD SIC (×3)** | `3× NXP TJA1462AT/0Z` (SOIC-8, AEC-Q100) | ISO 11898-2:2024 CAN-FD SIC up to 8 Mbps, ±40 V bus fault, 2 µA standby |
| **DoIP Ethernet & Mux** | `LAN8742AI` + `HX1188NLT` (1650 Vrms) + `3× Omron G6K-2F-Y` | Auto Option 1 (Pins 3/11) & Option 2 (Pins 1/9) 100BASE-TX switching (`0 mA` coil default) |
| **Legacy & Single-Wire** | `2× NXP TJA1027T/20/1J` + `onsemi NCV7356` + `TS3A24159` | ISO 9141-2 / KWP2000 K/L-Line (no TXD dominant timeout), GM SW-CAN, discrete J1850 RX path |
| **Snapshot Vault** | `Winbond W25Q128JVSIQ` (16 MB SPI4 NOR, Basic) | Pre-write ECU coding/adaptation backup & rollback immune to host crashes |
| **Automotive Power** | `SP60P11P8` (-60 V FET) + `5.0SMDJ24CA` (5 kW SMC TVS) + `TPS54360BDDAR` + `TPS7A1633DGNR` | 6–32 V (12 V & 24 V vehicles), ISO 7637-2 Pulse 5b clamping, `< 0.50 mA` EV sleep target |

---

## Quick Start

All toolchains run inside pinned Docker containers via [`compose.yaml`](compose.yaml) and [`scripts/drun.py`](scripts/drun.py)—no host KiCad, CadQuery, or ARM GCC installation required.

### Launch the Companion Workbench & HIL Simulator
```bash
docker compose -f compose.yaml --profile lint run --rm -T -p 127.0.0.1:8765:8765 \
  lint "python3 software/safebridge/server/app.py --host 0.0.0.0 --port 8765"
```
- **Workshop User UI:** `http://127.0.0.1:8765/`
- **HIL Bench Simulator:** `http://127.0.0.1:8765/simulator`

### Run Verification Suites (Docker-First)
```bash
# Companion software, 37 OEM packs, WriteGuard & REST API (6 suites) + linter
python3 scripts/drun.py lint "pytest -q software/tests/ && ruff check software/"

# Hardware EDA: DRC, connectivity, chirality/pin-mux matrix, JLCPCB CPL & 10/10 ngspice (28 suites)
python3 scripts/drun.py eda "pytest -q hardware/tests/"

# Mechanical CAD: single-solid integrity, blind-bore & interference checks (5 suites)
python3 scripts/drun.py cad "pytest -q mechanical/tests/"

# Firmware C++17 core: ASan + UBSan host suites (9 suites)
python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build && cmake --build /tmp/fw-build && ctest --test-dir /tmp/fw-build --output-on-failure"
```

---

## Repository Map & Documentation

| Path | Description |
| :--- | :--- |
| [`AGENTS.md`](AGENTS.md) | Engineering & product operating rules, binding pain pillars, and Docker verification contract |
| [`hardware/product/spec.yaml`](hardware/product/spec.yaml) | Single source of truth for Rev A BOM, pinout, safety thresholds, and mechanical envelope |
| [`hardware/releases/evt-reva/README.md`](hardware/releases/evt-reva/README.md) | Frozen EVT Rev A manufacturing pack (Gerbers, JLCPCB BOM/CPL, `order_elsewhere.csv`, STEP shells) |
| [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md) | System architecture, J1962 16-pin mapping, dual-MCU split, and Stage-2 bench gates |
| [`docs/architecture/stage1-silicon-and-bom-spec.md`](docs/architecture/stage1-silicon-and-bom-spec.md) | Locked Rev A silicon BOM, dual-sourcing, pin-mux topology, power/sleep & thermal budgets |
| [`docs/market/competitive-and-pain-analysis.md`](docs/market/competitive-and-pain-analysis.md) | Competitive benchmark matrix, EU 2026/699 & SERMI regulatory reality, and 7 customer pain pillars |
| [`docs/compliance/legal-risk-register.md`](docs/compliance/legal-risk-register.md) | Legal, emissions/odometer, EU PLD 2024/2853, CE/RED/CRA, OSS/CC-BY-SA, and trademark controls |
| [`software/docs/architecture-guidelines.md`](software/docs/architecture-guidelines.md) | SOLID/typed Python architecture and two-tier OEM manufacturer plugin contract |
| [`software/docs/ui-ux-guidelines.md`](software/docs/ui-ux-guidelines.md) | Instrument workbench visual system, telemetry/replay UX, and plain workshop copy rules |
| [`software/docs/oem-data-sources.md`](software/docs/oem-data-sources.md) | Per-source provenance & licensing ledger for all 37 OEM platform packs & 63 workflow templates |
| [`product/state.yaml`](product/state.yaml) & [`product/economics.yaml`](product/economics.yaml) | Stage-gate ledger, physical proof tracker, open blockers, and audited 5u/50u/500u unit economics |
