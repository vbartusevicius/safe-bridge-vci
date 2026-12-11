# Contributing to SafeBridge VCI

Thank you for helping build a truly open, zero-subscription OBD-II VCI and community-verified part-replacement database!

---

## 1. Never Used Git? Confirm a Procedure in 15 Seconds

You do **not** need to know Git, Python, or YAML to confirm whether a replacement or calibration procedure worked on your car:

1. Open the **[Procedure Test Report Form](https://github.com/vbartusevicius/safe-bridge-vci/issues/new?template=procedure-report.yml)** (or click **Confirm ↗** next to any procedure in [`COMPATIBILITY.md`](COMPATIBILITY.md) or inside the SafeBridge WebUI).
2. Fill in **3 quick fields**:
   - **VIN (first 10 characters, e.g. `WVWZZZAUZJ`)** — automatically identifies your exact vehicle platform and model year. Skip the last 7 serial digits for your privacy.
   - **Procedure** — pre-filled if you clicked from the WebUI or `COMPATIBILITY.md`, or type the procedure ID / name (e.g. `vag_mqb_epb_service` or `EPB rear brake pad`).
   - **Result** — pick `Works on Vehicle`, `Works with Caveats`, `Failed (ECU Rejected)`, or `Blocked by OEM Gate`.
3. Optionally add a 1-line note (e.g. *"Worked on 2018 Golf 7.5, hood had to be open"* or an error code), tick **Tested on a real physical vehicle**, and click **Submit**.

Once a maintainer applies the `report:accepted` label, our GitHub Action automatically validates your report, appends it to `community/verifications/`, rebuilds `COMPATIBILITY.md`, `README.md`, and both WebUIs, and opens a PR crediting you.

### Result Status Meanings

| Verdict | When to choose it |
| :--- | :--- |
| **`Works on Vehicle`** | Completed end-to-end on a real car, ECU accepted the command, expected physical/diagnostic outcome confirmed, no unintended faults. |
| **`Works with Caveats`** | Worked, but needed an extra precondition, manual step, or model-year workaround (mention it in Notes). |
| **`Failed (ECU Rejected)`** | Did not complete (e.g. UDS `NRC 0x31` / `0x33`, wrong routine ID, timeout) — safely aborted. Include any NRC code in Notes if shown. |
| **`Blocked by OEM Gate`** | Vehicle ECU requires OEM portal / SFD2 / SGW / ZenZefi / SERMI pass-through on your model year. |

> **Simulator rule:** Please only submit reports tested on a **real physical vehicle**. Runs against the built-in HIL simulator are great for testing the UI, but must not be submitted as vehicle verifications.

---

## 2. Direct Pull Request (Power Users)

If you prefer opening a PR directly (or editing via the GitHub web UI):

1. Create or append to `community/verifications/<platform_id>/<workflow_id>.yaml` following [`community/README.md`](community/README.md).
2. Run the Docker-first build & verification suite:

```bash
# Rebuild community_matrix.json, COMPATIBILITY.md, README stats & ESP32 WebAssets.hpp
python3 scripts/drun.py lint "python3 scripts/build_community_matrix.py"
python3 scripts/drun.py fw "python3 webui/scripts/pack_webui.py"

# Run full software, community & lint test suites
python3 scripts/drun.py lint "pytest -q software/tests/ && ruff check software/"

# Run C++17 firmware sanitized tests
python3 scripts/drun.py fw "cmake -S firmware -B /tmp/fw-build && cmake --build /tmp/fw-build && ctest --test-dir /tmp/fw-build --output-on-failure"
```

---

## 3. Adding a New Vehicle Platform or Procedure

- Platform packs live under `software/safebridge/oem/packs/<brand>/<platform>.yaml`.
- Shared composable maintenance procedures live in `software/safebridge/oem/packs/_shared/workflow_templates.yaml`.
- **Clean-room rule (`LEG-1`):** Every ECU address, PID, and routine must come from public standards, clean-room bench/vehicle captures, or explicitly licensed open datasets (such as OBDb `CC-BY-SA-4.0`). Never extract or copy proprietary dealer databases (ODIS, ISTA, VIDA, XENTRY, FDRS, PIWIS, TOPIx, Autel).
- **Legal red lines (`LEG-2` / `LEG-4`):** Emissions defeat workflows, downward odometer rollbacks, and cryptographic security bypasses (SFD2/SGW/SERMI cracks) will not be merged.

---

## 4. Licensing of Contributions

By contributing to SafeBridge VCI, you agree that your contributions are licensed under the matching project license in [`LICENSE.md`](LICENSE.md):
- `hardware/`, `mechanical/` → **`CERN-OHL-S-2.0`**
- `firmware/`, `software/` (code), `webui/`, `scripts/` → **`GPL-3.0-or-later`**
- `software/safebridge/oem/packs/`, `community/`, `docs/` → **`CC-BY-SA-4.0`**
