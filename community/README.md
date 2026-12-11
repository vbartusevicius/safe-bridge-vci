# Community Vehicle Procedure Verifications

This folder is the **single source of truth** for real-vehicle community test results on SafeBridge VCI part-replacement and calibration procedures — inspired by HeishaMon's community-confirmed heat-pump list, scaled to 37 automotive platforms and 1,786 procedures.

## Easiest Way to Contribute (No Git Required — 15 Seconds)

1. Open the **[Procedure Test Report Form](https://github.com/vbartusevicius/safe-bridge-vci/issues/new?template=procedure-report.yml)** (or click **Confirm ↗** next to any procedure in [`COMPATIBILITY.md`](../COMPATIBILITY.md) or the SafeBridge WebUI).
2. Enter your **first 10 VIN characters** (e.g. `WVWZZZAUZJ` — skip the last 7 serial digits), pick the **Procedure**, and select the **Result**.
3. Submit! Once labeled `report:accepted`, CI validates the report, updates `community/verifications/`, rebuilds `COMPATIBILITY.md`, `README.md`, and both WebUIs, and opens a PR automatically.

## Direct PR Format (`community/verifications/<platform_id>/<workflow_id>.yaml`)

```yaml
platform_id: vag_mqb
workflow_id: vag_mqb_epb_service
reports:
  - id: "2026-12-18-yourhandle-01"
    date: "2026-12-18"
    contributor: "@yourhandle"
    verdict: VERIFIED        # VERIFIED | PARTIAL | FAILED | OEM_LOCKED
    vin_prefix: "WVWZZZAUZJ" # First 10 chars only (never full 17-char VIN)
    vehicle: "2018 VW Golf 7.5 2.0 TDI"
    notes: "Retracted rear calipers, swapped pads, closed and calibrated with 0 DTCs."
```

Then rebuild generated artifacts inside Docker:

```bash
python3 scripts/drun.py lint "python3 scripts/build_community_matrix.py"
python3 scripts/drun.py fw "python3 webui/scripts/pack_webui.py"
```
