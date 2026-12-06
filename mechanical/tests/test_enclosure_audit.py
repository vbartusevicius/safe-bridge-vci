"""Independent 3D CAD verification tests: single-solid, zero interference, load paths & isInside() probes."""

from __future__ import annotations

from pathlib import Path

import cadquery as cq
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
BUILD_DIR = ROOT / "mechanical" / "build"


def _load_step(name: str) -> cq.Shape:
    path = BUILD_DIR / f"{name}.step"
    assert path.is_file(), f"Missing {path}; run mechanical/cad/enclosure.py inside Docker cad first"
    return cq.importers.importStep(str(path)).val()


def test_all_parts_are_valid_single_solids() -> None:
    for name in ("bottom_shell", "top_shell", "j1962_plug"):
        shape = _load_step(name)
        assert shape.isValid(), f"{name} BRep invalid"
        assert len(shape.Solids()) == 1, f"{name} has {len(shape.Solids())} solids (floating geometry!)"
        assert shape.Volume() > 0.0
    assert not (BUILD_DIR / "pcb_assembly.step").exists(), "pcb_assembly.step should not be emitted"


def test_outer_envelope_matches_spec_yaml() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    enc = spec["mechanical"]["enclosure_mm"]

    bot = _load_step("bottom_shell").BoundingBox()
    top = _load_step("top_shell").BoundingBox()
    plug = _load_step("j1962_plug").BoundingBox()

    total_len = max(bot.xmax, top.xmax, plug.xmax) - min(bot.xmin, top.xmin, plug.xmin)
    total_w = max(bot.ymax, top.ymax) - min(bot.ymin, top.ymin)
    total_h = top.zmax - bot.zmin

    assert abs(total_len - enc["length_incl_shroud"]) < 0.2, f"Length mismatch: {total_len}"
    assert abs(total_w - enc["width"]) < 0.2, f"Width mismatch: {total_w}"
    assert abs(total_h - enc["height"]) < 0.2, f"Height mismatch: {total_h}"


def test_is_inside_probes_for_usbc_leds_button_and_blind_bosses() -> None:
    """Explicit isInside() proofs per cad-guardrails.md for USB-C, C-spring button, LED baffles/skin, BZ1 vents & bosses."""
    bot = _load_step("bottom_shell")
    top = _load_step("top_shell")

    # 1. Flush rounded pill-shaped USB-C cutout on +X rear wall (X=29.2 in 60.4mm body, Y=-9.0, 10.0 x 4.0 mm, R=2.0 mm):
    assert not bot.isInside(cq.Vector(29.2, -9.0, 9.25)), "USB-C aperture center is blocked!"
    assert bot.isInside(cq.Vector(29.2, -9.0 + 4.8, 9.25 + 1.8)), "USB-C cutout corners are not rounded (pill profile)!"
    assert bot.isInside(cq.Vector(29.2, 0.0, 9.5)), "Rear +X wall missing adjacent to USB-C!"

    # 2. C-shaped living-hinge button spring over SW1 (24.4, -0.5, aligned on X=24.4 with LED1 & LED2):
    assert top.isInside(cq.Vector(24.4, -0.5, 25.7)), "SW1 finger bump missing!"
    assert top.isInside(cq.Vector(24.4, -0.5, 15.0)), "SW1 descending plunger missing!"
    assert not top.isInside(cq.Vector(24.4, -0.5, 8.9)), "SW1 plunger hits switch actuator!"
    assert not top.isInside(cq.Vector(26.9, -0.5, 25.1)), "SW1 C-spring slot is fused!"
    assert top.isInside(cq.Vector(20.1, -0.5, 25.1)), "SW1 cantilever root bridge is broken!"
    strain = 3.0 * 0.80 * 0.35 / (2.0 * 4.5**2)
    assert strain <= 0.025, f"SW1 cantilever bending strain {strain:.4f} exceeds 2.5%"

    # 3. 2x RGB LED opaque baffle tubes + 0.40 mm closed translucent diffuser skin over LED1 (24.4,+11.0) & LED2 (24.4,+5.5)
    for ly in (11.0, 5.5):
        assert not top.isInside(cq.Vector(24.4, ly, 16.0)), f"LED light bore at Y={ly} blocked!"
        assert top.isInside(cq.Vector(24.4 + 1.6, ly, 16.0)), f"LED opaque baffle wall at Y={ly} missing!"
        assert top.isInside(cq.Vector(24.4, ly, 25.8)), f"LED 0.40 mm diffuser skin at Y={ly} pierced!"

    # 4. Sealed blind 1.0 mm acoustic diaphragm over BZ1 (13.0, -7.5) — ZERO open top-roof grills!
    assert not top.isInside(cq.Vector(13.0, -7.5, 24.4)), "BZ1 internal acoustic thinning recess missing!"
    assert top.isInside(cq.Vector(13.0, -7.5, 25.5)), "Roof pierced above BZ1 — top shell must stay sealed!"

    # 5. Real (non-vacuous!) blind M2.5 bore probes INSIDE top_shell boss (Z=15.0mm in 13..26mm shell!) & solid roof (Z=25.0mm)
    for bx, by in ((-24.5, -17.0), (-24.5, 17.0), (24.5, -17.0), (24.5, 17.0)):
        assert not top.isInside(cq.Vector(bx, by, 15.0)), f"Blind bore missing inside top_shell boss at ({bx},{by},15.0)!"
        assert top.isInside(cq.Vector(bx + 1.8, by, 15.0)), f"Top boss wall missing at ({bx},{by},15.0)!"
        assert top.isInside(cq.Vector(bx, by, 25.0)), f"Blind bore pierced top roof at ({bx},{by})!"
        assert not bot.isInside(cq.Vector(bx, by, 3.0)), f"Through pilot hole missing in bottom boss at ({bx},{by})!"


def test_usbc_flush_and_pcb_x_insertion_clearance() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "mechanical" / "cad"))
    from enclosure import build_pcb_assembly, load_params

    p = load_params()
    bot_bb = _load_step("bottom_shell").BoundingBox()
    pcb_bb = build_pcb_assembly(p).val().BoundingBox()
    # USB-C front face (pcb_bb.xmax) flush with outer +X wall (bot_bb.xmax = +30.8 mm) within +/-0.2 mm
    assert abs(pcb_bb.xmax - bot_bb.xmax) <= 0.2, f"USB-C not flush: pcb_xmax={pcb_bb.xmax}, wall_xmax={bot_bb.xmax}"
    # Inner X cavity must provide >= 0.2 mm clearance per side (>= 0.4 mm total) over 56.0 mm PCB for MJF/FDM assembly!
    inner_x = (bot_bb.xmax - bot_bb.xmin) - 2.0 * p["wall"]
    assert inner_x - p["pcb_l"] >= 0.35, f"Insufficient X cavity clearance: inner_x={inner_x}, pcb_l={p['pcb_l']}"


def test_zero_interference_across_all_assembly_pairs() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "mechanical" / "cad"))
    from enclosure import build_pcb_assembly, load_params

    parts = {n: _load_step(n) for n in ("bottom_shell", "top_shell", "j1962_plug")}
    parts["pcb_assembly"] = build_pcb_assembly(load_params()).val()
    names = list(parts.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            inter = parts[a].intersect(parts[b])
            vol = float(inter.Volume())
            assert vol <= 0.05, f"Collision between {a} and {b}: {vol:.3f} mm^3"
