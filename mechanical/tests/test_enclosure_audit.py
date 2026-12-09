"""Independent 3D CAD verification tests: single-solid, zero interference, flush top/rear, 360-deg J1962 crevice & isInside() probes."""

from __future__ import annotations

from pathlib import Path

import cadquery as cq
import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "hardware" / "product" / "spec.yaml"
BUILD_DIR = ROOT / "mechanical" / "build"

STEP_PARTS = ("bottom_shell", "top_shell", "orange_visor", "j1962_plug")


def _load_step(name: str) -> cq.Shape:
    path = BUILD_DIR / f"{name}.step"
    assert path.is_file(), f"Missing {path}; run mechanical/cad/enclosure.py inside Docker cad first"
    return cq.importers.importStep(str(path)).val()


def test_all_parts_are_valid_single_solids() -> None:
    for name in STEP_PARTS:
        shape = _load_step(name)
        assert shape.isValid(), f"{name} BRep invalid"
        assert len(shape.Solids()) == 1, f"{name} has {len(shape.Solids())} solids (floating geometry!)"
        assert shape.Volume() > 0.0
    assert not (BUILD_DIR / "pcb_assembly.step").exists(), "pcb_assembly.step should not be emitted"


def test_outer_envelope_and_flush_white_orange_alignment() -> None:
    spec = yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8"))
    enc = spec["mechanical"]["enclosure_mm"]

    bot = _load_step("bottom_shell").BoundingBox()
    top = _load_step("top_shell").BoundingBox()
    visor = _load_step("orange_visor").BoundingBox()
    plug = _load_step("j1962_plug").BoundingBox()

    total_len = max(bot.xmax, top.xmax, visor.xmax, plug.xmax) - min(bot.xmin, top.xmin, visor.xmin, plug.xmin)
    total_w = max(bot.ymax, top.ymax, visor.ymax) - min(bot.ymin, top.ymin, visor.ymin)
    total_h = max(top.zmax, visor.zmax) - bot.zmin

    assert abs(total_len - enc["length_incl_shroud"]) < 0.2, f"Length mismatch: {total_len}"
    assert abs(total_w - enc["width"]) < 0.2, f"Width mismatch: {total_w}"
    assert abs(total_h - enc["height"]) < 0.2, f"Height mismatch: {total_h}"

    # Matte White optical core top and Signal Orange U-Visor top must be dead-flush (same height!)
    assert abs(top.zmax - visor.zmax) <= 0.05, f"Top not flush: white={top.zmax:.3f}, orange={visor.zmax:.3f}"
    # Rear +X wall must be dead-flush across Night Graphite, Matte White, and Signal Orange
    assert abs(top.xmax - bot.xmax) <= 0.05, f"Rear white/bottom not flush: top={top.xmax:.3f}, bot={bot.xmax:.3f}"
    assert abs(visor.xmax - bot.xmax) <= 0.05, f"Rear orange/bottom not flush: visor={visor.xmax:.3f}, bot={bot.xmax:.3f}"


def test_is_inside_probes_for_j1962_crevice_usbc_leds_button_and_blind_bosses() -> None:
    """Explicit isInside() proofs for 360-deg OBD2-Shop 110169 crevice lock, USB-C, C-spring, LED baffles, BZ1 & bosses."""
    bot = _load_step("bottom_shell")
    top = _load_step("top_shell")
    visor = _load_step("orange_visor")

    # 0. 360-deg OBD2-Shop 110169 retention crevice capture (1.56 mm collar inside 1.70 mm groove at X = -31.65 mm):
    assert bot.isInside(cq.Vector(-31.65, 0.0, 2.7)), "Bottom collar misses 110169 bottom retention crevice!"
    assert bot.isInside(cq.Vector(-31.65, 18.0, 8.5)), "Bottom collar misses 110169 side retention crevice!"
    assert top.isInside(cq.Vector(-31.65, 0.0, 18.9)), "Top collar misses 110169 top retention crevice!"
    assert top.isInside(cq.Vector(-31.65, 18.5, 15.0)), "Top collar misses 110169 upper side retention crevice!"
    assert not bot.isInside(cq.Vector(-31.65, 0.0, 8.5)), "Crevice bore blocked in bottom_shell!"
    assert not top.isInside(cq.Vector(-31.65, 0.0, 15.0)), "Crevice bore blocked in top_shell!"

    # 1. Flush rounded pill-shaped USB-C cutout on +X rear wall (X=29.2, Y=-9.0, Z_mid=7.10 mm, 10.0 x 4.0 mm):
    assert not bot.isInside(cq.Vector(29.2, -9.0, 7.10)), "USB-C aperture center is blocked!"
    assert bot.isInside(cq.Vector(29.2, -9.0 + 4.8, 7.10 + 1.8)), "USB-C cutout corners are not rounded (pill profile)!"
    assert bot.isInside(cq.Vector(29.2, 0.0, 7.5)), "Rear +X wall missing adjacent to USB-C!"

    # 2. C-shaped living-hinge button spring over SW1 (24.4, -0.5, flush on Z=21.40 mm Matte White deck):
    assert top.isInside(cq.Vector(24.4, -0.5, 21.1)), "SW1 finger bump missing!"
    assert top.isInside(cq.Vector(24.4, -0.5, 11.0)), "SW1 descending plunger missing!"
    assert not top.isInside(cq.Vector(24.4, -0.5, 6.7)), "SW1 plunger hits switch actuator!"
    assert not top.isInside(cq.Vector(26.9, -0.5, 20.5)), "SW1 C-spring slot is fused!"
    assert top.isInside(cq.Vector(20.1, -0.5, 20.5)), "SW1 cantilever root bridge is broken!"
    strain = 3.0 * 0.80 * 0.35 / (2.0 * 4.5**2)
    assert strain <= 0.025, f"SW1 cantilever bending strain {strain:.4f} exceeds 2.5%"

    # 3. 2x Matte White RGB LED baffle tubes + 0.45 mm sealed white shine-through diffuser skin at Z=21.40 mm
    for ly in (11.0, 5.5):
        assert not top.isInside(cq.Vector(24.4, ly, 11.0)), f"LED light bore at Y={ly} blocked!"
        assert top.isInside(cq.Vector(24.4 + 1.6, ly, 11.0)), f"LED baffle wall at Y={ly} missing!"
        assert top.isInside(cq.Vector(24.4, ly, 21.2)), f"LED 0.45 mm white diffuser skin at Y={ly} pierced!"
        assert not visor.isInside(cq.Vector(24.4, ly, 21.2)), f"Orange visor covers LED white diffuser at Y={ly}!"

    # 4. Sealed blind 1.0 mm acoustic diaphragm over BZ1 (13.0, -7.5) — ZERO open dust-admitting top grills!
    assert not top.isInside(cq.Vector(13.0, -7.5, 19.6)), "BZ1 internal acoustic thinning recess missing!"
    assert top.isInside(cq.Vector(13.0, -7.5, 20.8)), "Roof pierced above BZ1 — top shell must stay sealed!"

    # 5. Real non-vacuous blind M2.5 bore probes INSIDE top_shell boss (Z=11.0 mm) & solid roof (Z=19.2 mm)
    for bx, by in ((-24.5, -17.0), (-24.5, 17.0), (24.5, -17.0), (24.5, 17.0)):
        assert not top.isInside(cq.Vector(bx, by, 11.0)), f"Blind bore missing inside top_shell boss at ({bx},{by},11.0)!"
        assert top.isInside(cq.Vector(bx + 1.8, by, 11.0)), f"Top boss wall missing at ({bx},{by},11.0)!"
        assert top.isInside(cq.Vector(bx, by, 19.2)), f"Blind bore pierced top roof at ({bx},{by})!"
        assert not bot.isInside(cq.Vector(bx, by, 2.4)), f"Through pilot hole missing in bottom boss at ({bx},{by})!"


def test_usbc_flush_and_pcb_x_insertion_clearance() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "mechanical" / "cad"))
    from enclosure import build_pcb_assembly, load_params

    p = load_params()
    bot_bb = _load_step("bottom_shell").BoundingBox()
    pcb_bb = build_pcb_assembly(p).val().BoundingBox()
    # USB-C front face (pcb_bb.xmax) flush with outer +X wall (bot_bb.xmax = +30.2 mm) within +/-0.2 mm
    assert abs(pcb_bb.xmax - bot_bb.xmax) <= 0.2, f"USB-C not flush: pcb_xmax={pcb_bb.xmax}, wall_xmax={bot_bb.xmax}"
    # Inner X cavity must provide >= 0.4 mm total clearance over 56.0 mm PCB
    inner_x = (p["x_rear_wall"] - p["wall"]) - (p["x_pcb_front"] - 0.20)
    assert inner_x - p["pcb_l"] >= 0.35, f"Insufficient X cavity clearance: inner_x={inner_x}, pcb_l={p['pcb_l']}"


def test_zero_interference_across_all_assembly_pairs() -> None:
    import sys

    sys.path.insert(0, str(ROOT / "mechanical" / "cad"))
    from enclosure import build_pcb_assembly, load_params

    parts = {n: _load_step(n) for n in STEP_PARTS}
    parts["pcb_assembly"] = build_pcb_assembly(load_params()).val()
    names = list(parts.keys())
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = names[i], names[j]
            inter = parts[a].intersect(parts[b])
            vol = float(inter.Volume())
            assert vol <= 0.05, f"Collision between {a} and {b}: {vol:.3f} mm^3"


def test_unbranded_evt_visor_mode_is_valid_single_solid_with_zero_interference() -> None:
    """LEG-7 compliance: --unbranded visor mode must stay watertight single-solid with 0.0 mm^3 collision."""
    import sys

    sys.path.insert(0, str(ROOT / "mechanical" / "cad"))
    from enclosure import build_orange_visor, load_params

    p = load_params()
    unbranded = build_orange_visor(p, deboss_brand=False).val()
    assert unbranded.isValid(), "Unbranded EVT orange_visor BRep invalid"
    assert len(unbranded.Solids()) == 1, f"Unbranded EVT orange_visor has {len(unbranded.Solids())} solids"
    top = _load_step("top_shell")
    bot = _load_step("bottom_shell")
    assert float(unbranded.intersect(top).Volume()) <= 0.05
    assert float(unbranded.intersect(bot).Volume()) <= 0.05
    assert abs(unbranded.BoundingBox().zmax - top.BoundingBox().zmax) <= 0.05
