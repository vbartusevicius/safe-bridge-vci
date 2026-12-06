# SafeBridge VCI — EVT Rev A Manufacturing Release Pack

Generated automatically by `hardware/eda/release.py` inside Docker `eda` after passing all gates (`DRC: 0 errors`, `0 unrouted`, `0 silk violations`, `0 planar anomalies`, `cad_audit.py: PASS`).

## 1. JLCPCB PCB + SMT Assembly (`board/`)
1. Upload **`board/safebridge_gerbers.zip`** — select **4 layers, `1.6 mm` thickness, FR4, ENIG (recommended for LGA `U2` & WSON-8 `U10`), Green Soldermask, White Silkscreen**.
2. Enable **PCB Assembly → Both Sides (Standard PCBA)** *(required for `U10` W25Q256 WSON-8 & double-sided SMT)*.
3. Upload **`board/safebridge_bom_jlc.csv`** and **`board/safebridge_cpl_jlc.csv`** (**132 SMT parts placed by JLCPCB across 52 unique LCSC lines**).
4. Inspect JLCPCB's 3D Component Placement Viewer before checkout — verify Pin-1 orientation of `U6`, `U10`, `K1–K3`, `J2`, `LED1–LED2`, and diodes `D1–D17`.

## 2. Mandatory Parts Ordered Elsewhere (`order_elsewhere.csv` & `board/safebridge_hand_fit.csv`)
These mandatory parts are **excluded from JLCPCB's BOM/CPL** (not stocked on LCSC) and must be ordered via `order_elsewhere.csv` (consigned to JLCPCB or hand-soldered/reflowed after PCBA delivery):
- **`U1` (`STM32H735VGT6`):** Mandatory 550 MHz Cortex-M7 + HW Crypto MCU (Digi-Key `497-STM32H735VGT6-ND` / Mouser `511-STM32H735VGT6`).
- **`U2` (`ESP32-C6-MINI-1-N8`):** Mandatory 8 MB Flash Wi-Fi 6 / BLE 5.3 Web-UI & OTA Host (Mouser `492-ESP32-C6-MINI-1-N8` / Digi-Key `1965-ESP32-C6-MINI-1-N8-ND`).
- **`J1` (`OBD-M-PCB-16P`):** 16-pin SAE J1962 male OBD-II connector (hand-soldered THT).
- **4× `M2.5 × 14 mm` screws:** Fasten `bottom_shell` through PCB `MH1–MH4` into `top_shell` blind bosses.
- **`J3` (`TC2030-NL-PAD`) & `J4` (`ESP_PROG_PADS_5P`):** Bare PCB pogo/Tag-Connect footprints (DNP — zero BOM part).

## 3. Enclosure 3D Print (`enclosure/` — STEP Only, JLC3DP / MJF)
- Print **`enclosure/bottom_shell.step`** and **`enclosure/top_shell.step`** in **PA12-FR (UL94-V0 flame-retardant MJF nylon)** (`76.4 × 46.0 × 26.0 mm` assembled envelope).
- Inspect exploded assembly stackup in **`enclosure/exploded_view.step`** (plus `enclosure/j1962_plug.step` reference snout).
