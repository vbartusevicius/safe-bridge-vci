# Security & Automotive Safety Policy

## Reporting a Vulnerability or Safety Defect

Because SafeBridge VCI interacts directly with vehicle ECUs (including safety-critical braking, steering, and powertrain modules), we treat both **cybersecurity vulnerabilities** (firmware OTA, Wi-Fi/BLE/TLS, DoIP, companion server) and **automotive safety bugs** (write-interlock bypasses, corrupt snapshot backups, unintended ECU writes) with highest priority.

**Please do not open a public GitHub issue for unpatched security vulnerabilities or dangerous write-interlock bugs.**

Instead, please report privately via **GitHub Security Advisories**:
- Go to **Security → Advisories → Report a vulnerability** in `vbartusevicius/safe-bridge-vci`.

Include:
- Affected component (`firmware`, `software/server`, `software/webui`, `webui`, or specific OEM pack/procedure).
- Steps to reproduce (and vehicle platform / masked 10-char VIN prefix if vehicle-specific).
- Observed impact and any suggested mitigation.

## Response Targets

- **Acknowledgement:** within 72 hours.
- **Safety-critical write-interlock / bricking defects:** prioritized immediately; affected procedures are flagged `ISSUE` in `COMPATIBILITY.md` and the WebUI to warn users while a fix is prepared.
- **Coordinated disclosure:** we credit reporters (unless anonymity is requested) once a fix and advisory are published.

## Out-of-Scope / Legal Boundaries

SafeBridge VCI does **not** bypass cryptographically signed OEM security gateways (VAG SFD2, BMW Secure Coding 2.0, MB ZenZefi/SCN, Stellantis/Renault SGW, EU SERMI). Requests or PRs for security-gateway circumvention, emissions deletes, or odometer rollback are out of scope and will be rejected.
