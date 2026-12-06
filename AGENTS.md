# SafeBridge VCI — Engineering & Product Operating Rules

This repository is governed by `hardware-product-os`. All core laws in the plugin operating charter apply, plus the product-specific rules below.

## Binding Product Requirements (Customer Pain Pillars)

Every hardware, firmware, mechanical, and software decision must uphold these non-negotiable pillars documented in `docs/market/competitive-and-pain-analysis.md`:

1. **Anti-Brick Hardware Safety:** Precision VBAT + ripple sensing, physical LED/buzzer alerts, firmware write-interlock below `12.4 V`, and mandatory pre-write local backup into the onboard Snapshot Vault (QSPI Flash) before mutating ECU memory.
2. **Zero-Subscription Core & 100% Offline Sovereignty:** No cloud serial activation, no forced subscriptions to retain core OBD-II, J2534/D-PDU, ELM327/STN, SocketCAN, or purchased local workflows.
3. **Direct-Plug Form Factor with Recessed USB-C:** Compact J1962 direct-plug housing with mechanical strain relief and guarded USB-C for wired flashing + Wi-Fi/BLE for wireless diagnostics.
4. **Maximum Classic OBD-II Read Coverage:** Full physical-layer coverage (CAN, CAN-FD, DoIP, K/L-Line, J1850 PWM/VPW, GM SW-CAN) for universal L1 read/clear across 1996–2026+ vehicles.
5. **EV-Safe Deep Sleep (`< 0.5 mA`):** Auto-sleep on ignition-off / bus-idle so EV 12 V auxiliary batteries are never drained.
6. **Honest OEM Security Disclosure:** Never claim bypass of cryptographically signed OEM gates (VAG SFD2, BMW Secure Coding 2.0, MB SCN/ZenZefi, EU SERMI anti-theft); serve as the cleanest legal J2534/D-PDU/DoIP bridge for L4 while owning L1–L3 offline.

## Repository Contract & Verification

- Product ledgers: `product/state.yaml` and `product/economics.yaml`
- Validate ledgers: run `validate_product_repo.py` from `hardware-product-os`
- Docker-first workflow: once EDA/CAD/FW toolchains are added, all build/sim/DRC/CAD/test commands must run inside pinned Docker containers via `compose.yaml` / `scripts/drun.py` (`HOST_OK=1` only for physical USB flashing or bench test instruments).
- Stage gates pass **only** on real bench measurements committed under `bench/results/` or cited datasheets/vendor quotes.
