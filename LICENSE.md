# Licensing — SafeBridge VCI

SafeBridge VCI is a **fully open-source hardware, firmware, software, and community vehicle-data project** using reciprocal (copyleft) open licenses tailored to each engineering domain:

| Scope | Repository Paths | SPDX License | Full Text |
| :--- | :--- | :--- | :--- |
| **Hardware PCB & 3D CAD** | `hardware/`, `mechanical/` | `CERN-OHL-S-2.0` | [`LICENSES/CERN-OHL-S-2.0.txt`](LICENSES/CERN-OHL-S-2.0.txt) |
| **Firmware, Companion Software, WebUI & Scripts** | `firmware/`, `software/safebridge/`, `software/webui/`, `software/simulator-ui/`, `software/tests/`, `webui/`, `scripts/`, `docker/`, `compose.yaml` | `GPL-3.0-or-later` | [`LICENSES/GPL-3.0-or-later.txt`](LICENSES/GPL-3.0-or-later.txt) |
| **OEM Platform Packs, Community Verifications & Documentation** | `software/safebridge/oem/packs/`, `community/`, `docs/`, `README.md`, `COMPATIBILITY.md` | `CC-BY-SA-4.0` | [`LICENSES/CC-BY-SA-4.0.txt`](LICENSES/CC-BY-SA-4.0.txt) |

## Summary of Your Freedoms & Obligations

- **You are free to** study, build, modify, and sell SafeBridge VCI hardware, firmware, software, and vehicle packs.
- **Share-Alike (Copyleft):**
  - If you distribute modified **PCB / enclosure designs** (or products made from them), you must make the Complete Source available under **`CERN-OHL-S-2.0`** (standard off-the-shelf silicon & modules remain *Available Components*).
  - If you distribute modified **firmware, companion software, or WebUI**, you must provide the Corresponding Source under **`GPL-3.0-or-later`**.
  - If you redistribute or build upon the **OEM platform packs or community verification database**, you must provide attribution and share adaptations under **`CC-BY-SA-4.0`**.

## Third-Party Attributions

- **OBDb Community Signalsets (`CC-BY-SA-4.0`):** Selected driver-verified UDS `0x22` DIDs and scaling formulas inside `software/safebridge/oem/packs/` are attributed per-PID to the [OBDb Project](https://github.com/OBDb) (Clutch Engineering). See [`software/docs/oem-data-sources.md`](software/docs/oem-data-sources.md) for the full provenance ledger.
- **Public Standards:** SAE J1979 / J1979-2 / J1979-3, ISO 14229-1 (UDS), ISO 13400-2 (DoIP), and SAE J2411 identifiers are clean-room implementations of public standards.

## Warranty & Automotive Safety Disclaimer

SafeBridge VCI hardware designs, firmware, software, and community-submitted vehicle procedures are provided **"AS IS" WITHOUT WARRANTY OF ANY KIND**. Working on vehicle ECUs, braking, steering, airbag, or high-voltage systems carries physical and financial risk. Always verify battery stability, follow physical safety precautions (e.g., wheel chocks for EPB service), keep pre-write ECU backups, and disconnect before driving unless running a supervised road calibration.
