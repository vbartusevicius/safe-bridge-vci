# SafeBridge VCI — Software Architecture & Manufacturer Plugin Guidelines

These engineering rules apply to all SafeBridge VCI host, emulator, web-backend, and companion code (`software/`).

---

## 1. Core Engineering Principles (SOLID, OOP, KISS, Strict Types)
1. **Strict Static Typing Everywhere:**
   - Every Python module starts with `from __future__ import annotations`.
   - Zero untyped `dict[str, Any]` domain state: model every concept with `@dataclass(frozen=True)`, `Enum`, `NewType`, or `Protocol` / `ABC`.
2. **SOLID Boundaries:**
   - **SRP:** Domain models (`domain/models.py`), safety policy (`domain/write_guard.py`), OEM plugin loading (`oem/plugin.py`), vehicle/hardware transport (`transport/`), and HTTP serialization (`server/app.py`) live in strictly separate modules. Composition roots wire dependencies only — zero business logic in HTTP handlers.
   - **OCP (Open/Closed):** Adding a new vehicle manufacturer (e.g., Toyota, Mercedes-Benz, Stellantis) MUST require **zero modifications** to core diagnostic services, transport code, or the Web-UI. Drop a validated YAML pack into `software/safebridge/oem/packs/` or register a custom `ManufacturerPlugin` subclass.
   - **LSP (Liskov Substitution):** Any `VciTransport` implementation (`Obd2VehicleEmulator`, future `UsbCSerialTransport`, `WifiSpi2Transport`) and any `ManufacturerPlugin` (`DeclarativeYamlPlugin` or custom protocol subclass) must honor the exact same behavioral contracts without special-case `isinstance()` branching.
   - **ISP (Interface Segregation):** Keep transport, vault, and plugin interfaces narrow and cohesive — callers only depend on the methods they actually invoke.
   - **DIP (Dependency Inversion):** High-level `DiagnosticSessionService` depends only on `VciTransport`, `ManufacturerRegistry`, and `WriteGuard` abstractions — never on concrete emulators or file paths.
3. **KISS & RefactoringGuru Anti-Code-Smell Guardrails:**
   - **No Switch-on-Manufacturer Smell:** Never write `if make == "VAG": ... elif make == "BMW": ...` in services or UI. Delegate through `ManufacturerPlugin` metadata and strategy hooks.
   - **No Long Methods / God Classes:** Keep methods focused (`<= 35` lines) and cohesive. Extract small value objects (`VoltageMv`, `EcuAddress`, `PreconditionCheck`) rather than passing 8 primitive parameters (no *Primitive Obsession* or *Long Parameter Lists*).
   - **No Feature Envy / Law of Demeter:** Ask domain objects for decisions (`guard.evaluate(ctx)`), don't reach through three layers to re-implement safety checks in the UI or server.
   - **Immutable Value Objects:** Domain snapshots, DTCs, ECU descriptors, and workflow definitions are `@dataclass(frozen=True)` so concurrent requests never cause shared-state corruption.

---

## 2. How Manufacturers Plug In Seamlessly (Extension Point Architecture)

Manufacturers integrate through a **two-tier plugin contract**:

### Tier 1 — Zero-Code Declarative YAML Packs (`software/safebridge/oem/packs/*.yaml`)
Covers 90%+ of brands cleanly via `DeclarativeYamlPlugin`:
- **Identity & Auto-Detection:** `id`, `name`, `region`, `wmi_prefixes` (ISO 3780 3-char VIN World Manufacturer Identifiers, e.g., `WVW`, `WAU`, `WBA`, `1FA`, `1G1`, `KNA`, `KMH`) + default demo `sample_vin` and `model_example`.
- **Physical Bus & Mux Topology:** Declares each ECU's `address` (`0x7E0`), `name`, `short_code`, `bus` (`HS_CAN_FD`, `MS_CAN`, `DOIP_OPT1`, `DOIP_OPT2`, `GM_SW_CAN`, `K_LINE`), `required_mux_mode`, `security_gate` (`OPEN`, `UDS_SEED_KEY`, `SGW_SFD1`, `OEM_SFD2_SERMI`), default live `pids`, and realistic sample `dtcs`.
- **Guided Part-Replacement Workflows:** Declares `id`, `title`, `category`, `ecu_address`, `uds_service`, `operation_class` (`STANDARD_REPAIR`, `CLUSTER_UPWARD_SYNC`, `EMISSIONS_DISABLE`), `security_gate`, `preconditions` (e.g., `vbat_min_mv`, `speed_max_kmh`, `ignition_on`, `hood_open`), `steps`, and `coding_block_id` / `new_coding_hex`.

### Tier 2 — Programmatic `ManufacturerPlugin` Subclass (`register_plugin()`)
For manufacturers requiring custom runtime hooks (e.g., proprietary multi-frame seed-key algorithms, custom ISO-TP addressing, or dynamic coding bitfield encoders):
- Subclass `ManufacturerPlugin(ABC)` (or `DeclarativeYamlPlugin`), override `matches_vin()`, `resolve_ecu_topology()`, or `validate_workflow_params()`, and call `registry.register(MyCustomPlugin())`.
- `ManufacturerRegistry.resolve_by_vin(vin)` evaluates registered plugins by WMI prefix specificity and always falls back cleanly to `generic_obd2` (`L1` universal coverage) so **every 1996–2030+ vehicle connects safely even without a brand pack**.
