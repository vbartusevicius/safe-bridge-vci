## Summary

- What does this PR change and why?

## Type of Change

- [ ] Community procedure verification (`community/verifications/`)
- [ ] OEM platform pack / clean-room procedure update (`software/safebridge/oem/packs/`)
- [ ] Companion software / WebUI (`software/`, `webui/`)
- [ ] Firmware (`firmware/`)
- [ ] Hardware PCB / Mechanical CAD (`hardware/`, `mechanical/`)
- [ ] Documentation / CI

## Verification Checklist

- [ ] No full 17-character VINs or personal data committed
- [ ] Clean-room / open-licensed data only (`LEG-1`); no emissions deletes, downward odometer rollback, or OEM security-gate cracks (`LEG-2` / `LEG-4`)
- [ ] Rebuilt generated artifacts if applicable (`scripts/build_community_matrix.py`, `webui/scripts/pack_webui.py`)
- [ ] Docker verification suites pass (`pytest software/tests/`, `ruff check software/`, firmware CTest)
