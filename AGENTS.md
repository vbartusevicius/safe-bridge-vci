# SafeBridge VCI — Engineering & Product Operating Rules

This repository is governed by `hardware-product-os`. All core laws in the plugin operating charter apply, plus the product-specific rules below.

**Current Stage:** `STAGE_2_EVT_PROCUREMENT_AND_BRINGUP` (`0` physical units built). Stage gates pass **only** on real bench measurements committed under `bench/results/` or cited datasheets/vendor quotes. Keep EVT shells unbranded until EUIPO/trademark clearance is completed (see `docs/compliance/legal-risk-register.md`).

---

## Binding Product Requirements (Customer Pain Pillars)

Every hardware, mechanical, firmware, and software decision must uphold these non-negotiable pillars documented in `docs/market/competitive-and-pain-analysis.md` and `product/state.yaml`:

1. **Anti-Brick Hardware Safety & Onboard Snapshot Vault:** Precision VBAT + ripple sensing, physical RGB LED + 4 kHz buzzer alerts, hard write-interlock blocking ECU writes when `VBAT < 12.4 V`, voltage sag `> 0.3 V / 100 ms`, or `speed > 0 km/h`, and mandatory pre-write local backup into the onboard **16 MB SPI NOR Snapshot Vault** (`W25Q128JVSIQ` Basic on `SPI4`) before mutating ECU memory.
2. **Zero-Subscription Core, Zero-App Web-UI & 100% Offline Sovereignty:** No cloud serial activation, no forced subscriptions, and **no required user-installed apps** — core OBD-II, guided workflows, live telemetry, backups, and OEM packs are served directly from the adapter's unified on-device Web-UI (`ESP32-S3-MINI-1-N8`, `8 MB` Flash, native USB OTG) over both Wi-Fi (`192.168.4.1`) and wired USB-C (`U15 SEL=0`: direct `ESP32-S3` driverless `CDC-NCM` USB-Ethernet `192.168.7.1`, Wi-Fi radio OFF, **zero Web-UI/HTTP interrupt load on STM32**). External third-party J2534/D-PDU/DoIP tools switch `U15 SEL=1` to connect directly to `STM32H723`/`H733` (`ESP32-S3` hard-powered OFF at `0 µA`).
3. **Direct-Plug Form Factor with Flush USB-C:** Wide-top SAE J1962 direct-plug 3-part Exo-Visor (`88.9 × 46.8 × 21.4 mm`, `66.0 × 41.0 mm` 4-layer PCB with rework-friendly `0805` Basic passives: Night Graphite base + Matte White flush optical core + `1.05 mm` Signal Orange U-Visor) with 360° `OBD2-Shop 110169` corpus crevice capture, flush rounded USB-C, Tag-Connect `TC2030` SWD (`J3`), and load-switched Wi-Fi 4 / BLE 5.0 + native USB OTG (`ESP32-S3-MINI-1-N8`).
4. **Maximum Classic + Next-Gen OBD-II Coverage (`1996–2030+`):** Full physical-layer coverage — 3× CAN-FD SIC (up to 8 Mbps), DoIP v2/v3/v4 (`ISO 13400-2:2025` Option 1 & 2 + TLS 1.3), `SAE J1979-2` (`OBDonUDS`) & `SAE J1979-3` (`ZEVonUDS`), K/L-Line (`ISO 9141-2` / `14230-4`), `SAE J1850`, and GM `SW-CAN` — multiplexed via 3× Omron `G6K-2F-Y` relays + `TS3A24159` bus switch.
5. **Precondition-Guided Part Replacement & Unified Flash-to-Calibrate UX:** Live verification of VBAT, ripple, `0 km/h` stationary state, ignition KL15, hood switch, and blocking DTCs with plain-language workshop copy before running any reset, coding, or calibration routine.
6. **EV-Safe Deep Sleep (`< 0.50 mA`):** Auto-sleep on ignition-off / bus-idle (`< 0.20 mA` design target, `< 0.50 mA` hard limit) so EV 12 V auxiliary batteries are never drained.
7. **Honest OEM Security & Legal Red Lines:** Never claim bypass of cryptographically signed OEM gates (VAG SFD2, BMW Secure Coding 2.0, MB SCN/ZenZefi, Stellantis/Renault SGW, EU SERMI anti-theft); serve as a clean legal J2534/D-PDU/DoIP bridge for L4 while owning L1–L3 offline. Hard-block emissions deletes and downward odometer rollback (`LEG-1`..`LEG-7`).

---

## Single Sources of Truth & Repository Layout

- **Hardware Spec (Rev A SSOT):** `hardware/product/spec.yaml` (`STM32H723VGT6` / `H733VGT6` DS13313 LDO-only LQFP-100, `ESP32-S3-MINI-1-N8`/`-N4R2`, `3× TJA1462AT/0Z`, `LAN8742AI`, `HX1188NLT`, `3× G6K-2F-Y DC5`, `2× TJA1027T`, `NCV7356`, `W25Q128JVSIQ`, `TPS54360BDDAR`, `SY8089AAAC`, `TPS7A1633DGNR`, `TS3A24159DRCR`, `FSUSB42MUX`, `5.0SMDJ24CA`, `SP60P11P8`, `TYPE-C-31-M-12`, `OBD-M-PCB-16P`, `TC2030` SWD `J3`).
- **Product Ledgers & Reviews:** `product/state.yaml`, `product/economics.yaml`, `product/reviews/`.
- **Hardware & EVT Release Pack:** `hardware/eda/`, `hardware/tests/`, `hardware/releases/evt-reva/`.
- **Mechanical Enclosure:** `mechanical/cad/enclosure.py`, `mechanical/tests/test_enclosure_audit.py`.
- **Embedded Firmware & On-Device Web-UI:** `firmware/` (C++17 STM32H723/H733 core + generated pin/OEM/WebAsset headers) and `webui/` (gzipped offline ESP32-S3 console).
- **Companion Software, HIL Simulator & OEM Packs:** `software/` (37 OEM platform packs + 63 shared workflow templates). Follow `software/docs/architecture-guidelines.md`, `software/docs/ui-ux-guidelines.md`, and `software/docs/oem-data-sources.md` for all software/OEM changes.

---

## Docker-First Verification Commands

Run all EDA, CAD, firmware, software, and lint commands inside the pinned Docker services via `scripts/drun.py` (`compose.yaml`). Never rely on host toolchains (`HOST_OK=1` is reserved strictly for physical USB flashing or bench instruments).

- **Hardware EDA & SPICE (`28` tests, DRC=0, 0 unrouted, JLCPCB CPL verified):** `python3 scripts/drun.py eda "pytest -q hardware/tests/"`
- **Mechanical CAD (`5` tests + single-solid audit):** `python3 scripts/drun.py cad "pytest -q mechanical/tests/"`
- **Firmware C++17 (ASan/UBSan host suite + Cortex-M7 `-Werror` cross-compile):** `python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build && cmake --build /tmp/fw-build && ctest --test-dir /tmp/fw-build --output-on-failure"`
- **Companion Software, OEM Packs & Lint:** `python3 scripts/drun.py lint "pytest -q software/tests/ && ruff check software/"`
- **Product Ledger Validation:** run `validate_product_repo.py` from `hardware-product-os`.
