<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-banner-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme-banner-light.svg">
    <img alt="SafeBridge VCI — Anti-Brick OBD-II VCI, Precision Telemetry Instrument and Guided Part-Replacer" src="docs/assets/readme-banner-light.svg" width="840">
  </picture>
</p>

<p align="center">
  <strong>Flash, diagnose, and replace parts on any 1996–2030+ vehicle — with hardware write-interlocks and an onboard backup vault that prevent ECU bricking.</strong>
</p>

> [!CAUTION]
> **EXPERIMENTAL PROJECT — USE ENTIRELY AT YOUR OWN RISK.**
> This repository (hardware schematics/PCB, enclosure CAD, firmware, diagnostic/flashing software, and vehicle procedure definitions) is **experimental** and currently pre-bench (`0` physical EVT units validated on real vehicles). Everything is provided **"AS IS"**, without warranty of any kind, express or implied.
> **The author and contributors are NOT responsible or liable for bricked ECUs/modules, damaged or thermally compromised HV or 12 V batteries, inoperable or damaged vehicles, voided warranties, safety incidents, or any direct or indirect financial or physical loss.** Never modify high-voltage traction systems without proper HV PPE, insulation verification, and factory service manuals, and always verify procedures on spare bench hardware before touching a live vehicle.

<p align="center">
  <a href="LICENSE.md"><img src="https://img.shields.io/badge/Open%20Source-CERN--OHL--S--2.0%20%C2%B7%20GPL--3.0%20%C2%B7%20CC--BY--SA--4.0-2ea043" alt="Open Source: CERN-OHL-S-2.0, GPL-3.0-or-later, CC-BY-SA-4.0"></a>
  <img src="https://img.shields.io/badge/Stage-EVT%20Bring--Up%20(Pre--Bench)-d97706" alt="Stage: EVT Bring-Up Pre-Bench">
  <img src="https://img.shields.io/badge/Verified-28%20EDA%20%C2%B7%205%20CAD%20%C2%B7%20SW%20%C2%B7%20FW%20--Werror-2ea043" alt="Automated verification suites passing">
  <a href="COMPATIBILITY.md"><img src="https://img.shields.io/badge/OEM%20Coverage-37%20Platforms%20%C2%B7%201%2C856%20Procedures-1E50D8" alt="37 OEM platforms and 1,856 procedures"></a>
  <img src="https://img.shields.io/badge/Toolchain-Docker--First-F05A1A" alt="Docker-first toolchain">
</p>

<p align="center">
  <a href="#try-it-in-60-seconds">Try It in 60s</a> ·
  <a href="#community-verified-compatibility">Compatibility</a> ·
  <a href="#workbench--hil-simulator">Workbench UI</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#rev-a-hardware--enclosure">Hardware</a> ·
  <a href="#build--verify">Build &amp; Verify</a> ·
  <a href="#repository-map--documentation">Docs</a>
</p>

<p align="center">
  <img src="docs/assets/ui-telemetry-night.png" alt="SafeBridge VCI Multi-Channel Live Telemetry Oscilloscope in Hybrid Night Bay" width="860">
</p>

| Dimension | Rev A Specification / Status |
| :--- | :--- |
| **Program Stage** | `STAGE_2_EVT_PROCUREMENT_AND_BRINGUP` (`0` physical units built — bench proof lands in `bench/results/` at EVT bring-up; see [`product/reviews/`](product/reviews/)) |
| **Hardware Platform** | `STM32H723VGT6` (`H733VGT6` PVT drop-in, 550 MHz M7) + `ESP32-S3-MINI-1-N8` (Wi-Fi 4 / BLE 5.0 + native USB OTG) · `66.0 × 41.0 mm` 4-Layer PCB (`0805` Basic passives, `DRC = 0`) |
| **Enclosure** | `88.9 × 46.8 × 21.4 mm` 3-part Wide-Top Exo-Visor: Night Graphite base + Matte White optical core + `1.05 mm` Signal Orange U-Visor (`Solids = 1`, `0.0 mm³` interference) |
| **Vehicle Coverage** | `37` OEM platform packs across `20` brand groups (`1,856` procedures) + universal `1996–2030+` OBD-II / OBDonUDS / ZEVonUDS ([`COMPATIBILITY.md`](COMPATIBILITY.md)) |
| **Open-Source License** | 100% open hardware, firmware, software &amp; data: **`CERN-OHL-S-2.0`** (PCB/CAD) · **`GPL-3.0-or-later`** (FW/SW/WebUI) · **`CC-BY-SA-4.0`** (OEM packs &amp; community reports) — [`LICENSE.md`](LICENSE.md) |
| **Offline Sovereignty** | Zero cloud activation, zero forced subscriptions — core OBD-II, J2534/D-PDU, SocketCAN, raw UDS &amp; local workflows run 100% offline |

---

## Try It in 60 Seconds

Launch the full **Workshop Companion Workbench** and isolated **HIL Vehicle Simulator** (all 37 OEM platforms, fault injection, live 60 fps oscilloscope) in one Docker command — no vehicle or host dependencies required:

```bash
docker compose -f compose.yaml --profile lint run --rm -T -p 127.0.0.1:8765:8765 \
  lint "python3 software/safebridge/server/app.py --host 0.0.0.0 --port 8765"
```

- **Workshop User UI:** `http://127.0.0.1:8765/`
- **Isolated HIL Bench Simulator:** `http://127.0.0.1:8765/simulator`

---

## Community-Verified Compatibility

Inspired by [HeishaMon's community-confirmed heat-pump list](https://github.com/heishamon/HeishaMon/blob/main/HeatPumpType.md), every part-replacement and calibration procedure in SafeBridge VCI tracks real-vehicle community test reports. When you build the **Companion WebUI** or pack the **ESP32-S3 Offline WebUI**, every procedure automatically displays its live community badge (`VERIFIED`, `CAVEATS`, `ISSUE`, `OEM GATE`, or `UNTESTED`).

<!-- COMMUNITY_STATS:START -->
| Metric | Count |
| :--- | :---: |
| **Verified on Real Vehicles (`VERIFIED`)** | **`0` / `1856`** (`0.0%`) |
| **Works with Caveats (`CAVEATS`)** | `0` |
| **Issue Reported (`ISSUE`)** | `0` |
| **OEM Gate Confirmed (`OEM GATE`)** | `0` |
| **Awaiting First Real-Car Test (`UNTESTED`)** | `1856` |
| **Total Community Field Reports** | `0` across `37` platform packs |

Browse the full per-platform matrix in **[`COMPATIBILITY.md`](COMPATIBILITY.md)** or submit a 15-second VIN check via the **[Procedure Test Report Form](https://github.com/vbartusevicius/safe-bridge-vci/issues/new?template=procedure-report.yml)**.
<!-- COMMUNITY_STATS:END -->

**Confirm a procedure on your car in 15 seconds (zero Git needed):**
1. Click **Confirm ↗** next to any procedure in [`COMPATIBILITY.md`](COMPATIBILITY.md) or inside the SafeBridge WebUI (or open the **[Procedure Test Report Form](https://github.com/vbartusevicius/safe-bridge-vci/issues/new?template=procedure-report.yml)** directly).
2. Enter your **first 10 VIN characters** (e.g. `WVWZZZAUZJ` — skip the last 7 serial digits for privacy), confirm the **Procedure**, pick the **Result** (`Works on Vehicle`, `Works with Caveats`, `Failed`, or `Blocked by OEM Gate`), and tick **Tested on a real physical vehicle**.
3. Once labeled `report:accepted`, CI validates your VIN &amp; procedure, appends your report under `community/verifications/`, rebuilds `COMPATIBILITY.md`, `README.md`, and both WebUIs, and opens a PR automatically. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for details.

---

## Workbench & HIL Simulator

Both the companion workbench (`software/webui/`) and the embedded ESP32-S3 offline AP/USB-C console (`webui/src/`, `8.0 KB` gzipped) share the **Hybrid Tactile Instrument** design system (**Night Bay** matte graphite &amp; **Daylight Bench** Braun stone) with Signal Orange actions, Precision Blue telemetry, and Emerald/Yellow/Crimson vehicle-health indicators.

| 1. Vehicle Network &amp; ECU Topology (Daylight Bench) | 2. Precondition-Guided Part Replacement |
| :---: | :---: |
| [<img src="docs/assets/ui-topology-daylight.png" alt="SafeBridge VCI Vehicle and ECU Topology in Hybrid Daylight Bench" width="100%">](docs/assets/ui-topology-daylight.png) | [<img src="docs/assets/ui-part-replacement.png" alt="SafeBridge VCI Precondition-Guided Part Replacement Workbench" width="100%">](docs/assets/ui-part-replacement.png) |
| VIN-routed Gateway bus map, freeze-frame DTCs, live 10 Hz UDS `0x22` data &amp; 1-click **`Plot →`** | Live `VBAT` / ripple / `0 km/h` / KL15 checks, UDS `0x31` runner, pre-write backup &amp; safe abort |
| **3. Multi-Channel 60 fps Oscilloscope (Night Bay)** | **4. Isolated HIL Vehicle Bench Simulator (`/simulator`)** |
| [<img src="docs/assets/ui-telemetry-night.png" alt="SafeBridge VCI Multi-Channel Oscilloscope in Hybrid Night Bay" width="100%">](docs/assets/ui-telemetry-night.png) | [<img src="docs/assets/ui-hil-simulator.png" alt="SafeBridge HIL Vehicle and OBD-II Hardware Bench Simulator" width="100%">](docs/assets/ui-hil-simulator.png) |
| Stacked &amp; Overlaid real-unit Y-axes, `1-2-2.5-5` auto-scale, scrubber, flags &amp; CSV export | Exercises all 37 OEM packs, 5 road scenarios, crank-dip/ripple/speed faults &amp; SERMI mock auth |

---

## How It Works

```mermaid
flowchart LR
  J["Vehicle SAE J1962<br/>1996–2030+ OBD-II"] --> PHY["Physical Layers &amp; Mux<br/>3× CAN-FD SIC · DoIP Opt 1/2<br/>K/L-Line · SW-CAN · Active J1850"]
  PHY --> MCU["STM32H723 / H733 (550 MHz)<br/>Hard Write-Interlock<br/>12.4 V · Sag · 0 km/h"]
  MCU --> NOR["16 MB SPI NOR Vault<br/>Pre-Write ECU Backups"]
  MCU --> USB["U15 USB-C Mux<br/>SEL=0: ESP32 Web-UI · SEL=1: J2534/DoIP"]
  MCU --> ESP["ESP32-S3-MINI-1<br/>Wi-Fi 4 · Native USB OTG Web-UI"]
  USB --> WB["Zero-App Browser UI<br/>&amp; OEM Diagnostic Tools"]
  ESP --> WB
```

- **Anti-Brick Hardware Interlock &amp; Vault:** Blocks ECU writes below `12.4 V`, above `300 mV / 100 ms` sag, or while moving (`> 0 km/h`); saves CRC-32/SHA-256 verified backups to onboard `16 MB` SPI NOR (`W25Q128JVSIQ`) before every mutation.
- **Complete `1996–2030+` Physical Layer:** `3× NXP TJA1462AT/0Z` CAN-FD SIC (`8 Mbps`), `LAN8742AI` + `1650 Vrms` magnetics with `3× Omron G6K-2F-Y` relays for automatic DoIP Option 1/2 (`0 mA` default), dual `TJA1027T` K/L-Line (`0.50 W` high-side pull-up), `NCV7356` GM SW-CAN, and full active `SAE J1850` VPW (`~7.5 V`) + PWM (`~4.6 V / 0.1 V`) TX/RX.
- **Zero-App Wired &amp; Wireless Web-UI (`U15 FSUSB42MUX`):** Defaults USB-C (`SEL = 0`) straight to `ESP32-S3` native USB OTG (`CDC-NCM` browser Web-UI with zero STM32 Web-UI load + 1-cable blank flashing), and switches cleanly to `STM32H723/H733` USB OTG FS (`PE1 = HIGH`) for deterministic wired J2534/DoIP while powering `ESP32-S3` completely off (`0 µA`).
- **EV-Safe Deep Sleep &amp; Legal Red Lines:** `< 0.50 mA` sleep target protects EV 12 V batteries; acts as a legal J2534/D-PDU/DoIP bridge for signed OEM gates (SFD2, Secure Coding 2.0, ZenZefi, SGW, SERMI) while hard-blocking emissions defeats and odometer rollback (`LEG-1`..`LEG-7`).

---

## Rev A Hardware & Enclosure

| 4-Layer Direct-Plug PCB (`66.0 × 41.0 × 1.6 mm`) | 3-Part Wide-Top Exo-Visor (`88.9 × 46.8 × 21.4 mm`) |
| :---: | :---: |
| [<img src="docs/assets/pcb-rev-a-layout.png" alt="SafeBridge VCI Rev A 4-Layer PCB Top and Bottom Layout" width="100%">](docs/assets/pcb-rev-a-layout.png) | [<img src="docs/assets/enclosure-rev-a-cad.png" alt="SafeBridge VCI Rev A Direct-Plug Enclosure Assembled and Exploded CAD" width="100%">](docs/assets/enclosure-rev-a-cad.png) |

- **Automated PCB pipeline:** Generated from [`hardware/product/spec.yaml`](hardware/product/spec.yaml) via SKiDL, 2-stage OR-Tools CP-SAT placement, FastRoute, octilinear smoothing, and copper `ngspice` (**`66.0 × 41.0 mm`, `0805` Basic passives, `DRC = 0`, `0` unrouted, `10/10` copper `ngspice` PASS, `0` CPL failures**).
- **3-part direct-plug shell ([`mechanical/cad/enclosure.py`](mechanical/cad/enclosure.py)):** Locks `360°` into the `OBD2-Shop 110169` J1962 retention crevice (`0` pin load), pairing a Night Graphite base, Matte White flush optical core (`0.45 mm` shine-through RGB skin, C-spring `SW1`, Braun 3×3 `BZ1` dots), and a glued `1.05 mm` Signal Orange (`#F05A1A`) U-Visor (`Solids = 1`, `0.0 mm³` clash).

<details>
<summary><strong>Rev A Hardware Bill of Materials Summary</strong></summary>

<br>

| Subsystem | Rev A Component (`hardware/product/spec.yaml`) | Function |
| :--- | :--- | :--- |
| **Real-Time MCU** | `STM32H723VGT6` (EVT) / `STM32H733VGT6` (PVT drop-in, 550 MHz M7, DS13313 LQFP-100) | 3× FDCAN, RMII Ethernet, USB OTG FS; H733 adds HW CRYP/HASH/PKA (DoIP TLS 1.3 &amp; EU CRA) |
| **Wireless &amp; On-Device UI** | `ESP32-S3-MINI-1-N8` (8 MB Flash, native USB OTG + FSPI IOMUX) | Pre-certified Wi-Fi 4 / BLE 5.0, Zero-App unified Web-UI over Wi-Fi &amp; USB-C, AN2606 OTA |
| **1-Cable USB-C Mux** | `TYPE-C-31-M-12` + `USBLC6-2SC6` + `onsemi FSUSB42MUX` (`U15`) | `SEL=0` routes USB-C straight to `ESP32-S3` OTG Web-UI/JTAG; `PE1=1` switches to `STM32H723/H733` |
| **CAN-FD SIC (×3)** | `3× NXP TJA1462AT/0Z` (SOIC-8, AEC-Q100) | ISO 11898-2:2024 CAN-FD SIC up to `8 Mbps`, `±40 V` bus fault, `2 µA` standby |
| **DoIP Ethernet &amp; Mux** | `LAN8742AI` + `HX1188NLT` (`1650 Vrms`) + `3× Omron G6K-2F-Y` | Automatic DoIP Option 1 (Pins 3/11) &amp; Option 2 (Pins 1/9) `100BASE-TX` switching (`0 mA` default) |
| **Legacy &amp; Single-Wire** | `2× NXP TJA1027T/20/1J` + `onsemi NCV7356` + `TS3A24159` + Active `J1850` VPW/PWM TX/RX | ISO 9141-2 / KWP2000 K/L-Line (`0.50 W` pull-up), GM SW-CAN, full active `SAE J1850` VPW (`~7.5 V`) &amp; PWM (`~4.6 V / 0.1 V`) |
| **Backup Flash Vault** | `Winbond W25Q128JVSIQ` (`16 MB` SPI4 NOR, JLCPCB Basic) | Pre-write ECU coding/adaptation backup &amp; atomic rollback |
| **Automotive Power** | `SP60P11P8` + `5.0SMDJ24CA` (`5 kW` TVS) + `TPS54360BDDAR` + `SY8089AAAC` + `TPS7A1633DGNR` | `6–32 V` (12 V &amp; 24 V vehicles), ISO 7637-2 Pulse 5b clamping, `< 0.50 mA` EV sleep target |

</details>

<details>
<summary><strong>Audited Unit Economics Snapshot</strong> (provisional estimates — <code>product/economics.yaml</code>)</summary>

<br>

| Build Tier | Volume | Landed COGS (Est.) | Gross Margin @ €199 ex-VAT | Enclosure / Build Process |
| :--- | :---: | :---: | :---: | :--- |
| **EVT Prototype** | `5 u` | `€189.00` | `5.0%` | 4L Standard PCBA + external MCU/radio/J1 + JLC3DP PA12-FR |
| **DVT Pilot** | `50 u` | `€80.50` | `59.5%` | 4L Standard PCBA + MJF PA12-FR batch |
| **PVT Production** | `500 u` | `€50.50` | `74.6%` | 4L Standard PCBA + injection-molded PC-ABS UL94-V0 |

</details>

---

## Build & Verify

<details>
<summary><strong>Build community-verified WebUIs &amp; run all Docker-first verification suites</strong></summary>

```bash
# 1. Compile community/verifications/ -> community_matrix.json, COMPATIBILITY.md & README stats
python3 scripts/drun.py lint "python3 scripts/build_community_matrix.py"

# 2. Repack ESP32-S3 offline Web UI (bakes community status badges -> firmware/generated/WebAssets.hpp, < 16 KB gzip)
python3 scripts/drun.py fw "python3 webui/scripts/pack_webui.py"

# 3. Companion software, 37 OEM packs, community matrix, WriteGuard, Guided Procedures & REST API + linter
python3 scripts/drun.py lint "python3 scripts/build_community_matrix.py --check && pytest -q software/tests/ && ruff check software/"

# 4. Hardware EDA: DRC, connectivity, chirality/pin-mux matrix, JLCPCB CPL & 10/10 ngspice (28 suites)
python3 scripts/drun.py eda "pytest -q hardware/tests/"

# 5. Mechanical CAD: single-solid integrity, blind-bore & interference checks (5 suites)
python3 scripts/drun.py cad "pytest -q mechanical/tests/"

# 6. Embedded firmware C++17 core: ASan + UBSan host suites + gzipped WebAssets check
python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build && cmake --build /tmp/fw-build && ctest --test-dir /tmp/fw-build --output-on-failure"
```

</details>

---

## Repository Map & Documentation

| Path | Description |
| :--- | :--- |
| [`LICENSE.md`](LICENSE.md) &amp; [`LICENSES/`](LICENSES/) | Open-source license map (`CERN-OHL-S-2.0` HW/CAD · `GPL-3.0-or-later` FW/SW/WebUI · `CC-BY-SA-4.0` OEM data) |
| [`COMPATIBILITY.md`](COMPATIBILITY.md) &amp; [`community/`](community/) | Auto-generated community-verified vehicle/procedure matrix, JSON schema &amp; real-car field reports |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) &amp; [`SECURITY.md`](SECURITY.md) | 15-second newcomer VIN reporting guide, clean-room PR rules &amp; responsible vulnerability disclosure |
| [`.github/`](.github/) | VIN-first Procedure Test Report Issue Form, CI checks &amp; automated Issue-to-PR community bot |
| [`AGENTS.md`](AGENTS.md) | Engineering &amp; product operating rules, binding pain pillars, and Docker verification contract |
| [`hardware/product/spec.yaml`](hardware/product/spec.yaml) | Single source of truth for Rev A BOM, pinout, `U15` USB-C mux, safety thresholds, and mechanical envelope |
| [`hardware/releases/evt-reva/README.md`](hardware/releases/evt-reva/README.md) | Frozen EVT Rev A manufacturing pack (Gerbers, JLCPCB BOM/CPL, `order_elsewhere.csv`, STEP shells) |
| [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md) | System architecture, J1962 16-pin mapping, dual-MCU split, 1-cable USB-C flashing, and Stage-2 bench gates |
| [`docs/architecture/stage1-silicon-and-bom-spec.md`](docs/architecture/stage1-silicon-and-bom-spec.md) | Locked Rev A silicon BOM, dual-sourcing, pin-mux topology, power/sleep &amp; thermal budgets |
| [`docs/market/competitive-and-pain-analysis.md`](docs/market/competitive-and-pain-analysis.md) | Competitive benchmark matrix, EU 2026/699 &amp; SERMI regulatory reality, and 7 customer pain pillars |
| [`docs/compliance/legal-risk-register.md`](docs/compliance/legal-risk-register.md) | Legal, emissions/odometer, EU PLD 2024/2853, CE/RED/CRA, OSS/CC-BY-SA, and trademark controls |
| [`software/docs/architecture-guidelines.md`](software/docs/architecture-guidelines.md) | SOLID/typed Python architecture and two-tier OEM manufacturer plugin contract |
| [`software/docs/ui-ux-guidelines.md`](software/docs/ui-ux-guidelines.md) | Hybrid Tactile Instrument visual system (Night Bay + Daylight Bench), oscilloscope &amp; guided UX rules |
| [`software/docs/oem-data-sources.md`](software/docs/oem-data-sources.md) | Per-source provenance &amp; licensing ledger for all 37 OEM platform packs &amp; 63 workflow templates |
| [`product/state.yaml`](product/state.yaml) &amp; [`product/economics.yaml`](product/economics.yaml) | Stage-gate ledger, physical proof tracker, open blockers, and audited `5u` / `50u` / `500u` unit economics |
