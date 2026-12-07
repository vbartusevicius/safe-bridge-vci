"""Interactive multi-step UDS 0x31 / guided calibration procedure state machine (SRP, zero I/O)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from safebridge.domain.models import (
    LiveCriterion,
    ProcedurePhase,
    ProcedureStepKind,
    ProcedureStepSpec,
    VehicleTelemetry,
    WorkflowDefinition,
)
from safebridge.domain.write_guard import WriteEvaluation


@dataclass(frozen=True)
class CriterionStatus:
    channel: str
    label: str
    unit: str
    current: float | None
    target: str
    met: bool
    guidance: str


@dataclass(frozen=True)
class ProcedureStepSummary:
    id: str
    kind: str
    title: str
    status: str  # "pending" | "active" | "done" | "aborted" | "failed"


@dataclass(frozen=True)
class ProcedureSnapshot:
    session_id: str
    workflow_id: str
    workflow_title: str
    ecu_address: str
    phase: ProcedurePhase
    step_index: int
    total_steps: int
    current_step_id: str
    current_step_kind: str
    current_step_title: str
    instruction: str
    action_label: str
    safety_warning: str
    real_world_duration: str
    guidance: str
    step_progress_pct: float
    overall_progress_pct: float
    elapsed_s: float
    criteria_status: tuple[CriterionStatus, ...]
    steps_summary: tuple[ProcedureStepSummary, ...]
    vault_slot: int | None
    previous_coding_hex: str | None
    new_coding_hex: str | None
    tester_present_count: int
    poll_count: int
    uds_last_frame: str
    can_confirm: bool
    can_abort: bool
    allow_while_moving: bool
    result_message: str


@dataclass(frozen=True)
class ProcedureHooks:
    """Dependency-inverted callbacks into the VCI transport (Emulator or physical STM32H735)."""

    evaluate_guard: Callable[[int], WriteEvaluation]
    save_backup: Callable[[], tuple[int, str]]
    commit_write: Callable[[str], str]
    clear_ecu_dtcs: Callable[[], int]
    log_bus: Callable[[str], None]


def _format_target_range(c: LiveCriterion) -> str:
    if c.min_val is not None and c.max_val is not None:
        return f"{c.min_val:g}–{c.max_val:g} {c.unit}".strip()
    if c.min_val is not None:
        return f">= {c.min_val:g} {c.unit}".strip()
    if c.max_val is not None:
        return f"<= {c.max_val:g} {c.unit}".strip()
    return c.unit


def evaluate_criterion(c: LiveCriterion, live_values: dict[str, float]) -> CriterionStatus:
    val = live_values.get(c.channel)
    target = _format_target_range(c)
    if val is None:
        return CriterionStatus(c.channel, c.label, c.unit, None, target, False, f"Waiting for {c.label} sensor reading.")
    if c.min_val is not None and val < c.min_val:
        msg = c.guidance_low or f"Increase {c.label} to at least {c.min_val:g} {c.unit} (currently {val:.1f})."
        return CriterionStatus(c.channel, c.label, c.unit, round(val, 2), target, False, msg)
    if c.max_val is not None and val > c.max_val:
        msg = c.guidance_high or f"Reduce {c.label} below {c.max_val:g} {c.unit} (currently {val:.1f})."
        return CriterionStatus(c.channel, c.label, c.unit, round(val, 2), target, False, msg)
    return CriterionStatus(c.channel, c.label, c.unit, round(val, 2), target, True, "")


def synthesize_steps(workflow: WorkflowDefinition) -> tuple[ProcedureStepSpec, ...]:
    """Return declared interactive procedure steps or synthesize a canonical 3-step atomic flow."""
    if workflow.procedure_steps:
        return workflow.procedure_steps
    return (
        ProcedureStepSpec(
            id="precheck",
            kind=ProcedureStepKind.PRECONDITION_CHECK,
            title="Verify Live Preconditions",
            instruction="Check electrical, safety, and OEM security preconditions before writing.",
        ),
        ProcedureStepSpec(
            id="backup",
            kind=ProcedureStepKind.SNAPSHOT_BACKUP,
            title="Save Verified ECU Backup",
            instruction=f"Snapshot ECU {workflow.ecu_address} block {workflow.coding_block_id} with CRC-32 verification.",
        ),
        ProcedureStepSpec(
            id="commit",
            kind=ProcedureStepKind.UDS_ROUTINE_START,
            title=workflow.title,
            instruction=f"Execute UDS 0x{workflow.uds_service:02X} on {workflow.ecu_address} and clear post-service DTCs.",
            routine_sub_id=workflow.routine_id or workflow.coding_block_id,
        ),
    )


class ProcedureRunner:
    """Stateful ISO 14229-1 guided calibration & multi-step service procedure engine."""

    _TERMINAL_PHASES = (ProcedurePhase.COMPLETED, ProcedurePhase.ABORTED, ProcedurePhase.FAILED)

    def __init__(
        self,
        session_id: str,
        workflow: WorkflowDefinition,
        hooks: ProcedureHooks,
        *,
        params: dict[str, str] | None = None,
    ) -> None:
        self._session_id = session_id
        self._workflow = workflow
        self._hooks = hooks
        self._params = dict(params or {})
        self._steps = synthesize_steps(workflow)
        self._step_idx = 0
        self._step_states = ["pending"] * len(self._steps)
        self._phase = ProcedurePhase.IDLE
        self._elapsed_s = 0.0
        self._step_hold_s = 0.0
        self._tp_accum_s = 0.0
        self._poll_accum_s = 0.0
        self._tp_count = 0
        self._poll_count = 0
        self._vault_slot: int | None = None
        self._prev_hex: str | None = None
        self._new_hex: str | None = None
        self._last_frame = ""
        self._guidance = ""
        self._result_message = ""
        self._last_criteria: tuple[CriterionStatus, ...] = ()
        self._routine_started = False

    @property
    def is_active(self) -> bool:
        return self._phase not in self._TERMINAL_PHASES and self._phase != ProcedurePhase.IDLE

    @property
    def phase(self) -> ProcedurePhase:
        return self._phase

    def start(self, telemetry: VehicleTelemetry, live_values: dict[str, float]) -> ProcedureSnapshot:
        ev = self._hooks.evaluate_guard(0x01)
        if not ev.allowed:
            self._phase = ProcedurePhase.FAILED
            self._step_states[0] = "failed"
            self._result_message = f"Blocked by WriteGuard: {ev.deny_code}"
            self._guidance = next((c.remediation for c in ev.checks if not c.passed), self._result_message)
            self._hooks.log_bus(f"PROCEDURE BLOCKED '{self._workflow.id}' ({ev.deny_code})")
            return self.snapshot()

        self._phase = ProcedurePhase.RUNNING
        self._hooks.log_bus(
            f"PROCEDURE START [{self._session_id}] '{self._workflow.id}' on {self._workflow.ecu_address} "
            f"({len(self._steps)} steps; UDS 0x10 0x03 Extended Session)"
        )
        self._last_frame = f"TX {self._workflow.ecu_address}: 10 03 -> RX 50 03 (Extended Session)"
        self._advance_automatic(telemetry, live_values)
        return self.snapshot()

    def confirm_user_step(self, telemetry: VehicleTelemetry, live_values: dict[str, float]) -> ProcedureSnapshot:
        if self._phase != ProcedurePhase.WAITING_USER:
            return self.snapshot()
        step = self._steps[self._step_idx]
        if step.criteria:
            statuses = tuple(evaluate_criterion(c, live_values) for c in step.criteria)
            self._last_criteria = statuses
            unmet = [s for s in statuses if not s.met]
            if unmet:
                self._guidance = unmet[0].guidance
                return self.snapshot()

        # If the next step initiates a stationary UDS 0x31 0x01 write, verify WriteGuard before advancing
        # so the technician can correct VBAT/speed/ignition and retry without losing their session!
        if self._step_idx + 1 < len(self._steps):
            nxt = self._steps[self._step_idx + 1]
            if nxt.kind == ProcedureStepKind.UDS_ROUTINE_START and not nxt.allow_while_moving:
                ev = self._hooks.evaluate_guard(0x01)
                if not ev.allowed:
                    fix = next((c.remediation for c in ev.checks if not c.passed and c.remediation), ev.deny_code)
                    self._guidance = f"Cannot start next ECU command ({ev.deny_code}): {fix}"
                    return self.snapshot()

        self._hooks.log_bus(f"PROCEDURE USER CONFIRMED [{self._session_id}] step '{step.id}': {step.title}")
        self._step_states[self._step_idx] = "done"
        self._step_idx += 1
        self._step_hold_s = 0.0
        self._last_criteria = ()
        self._guidance = ""
        self._phase = ProcedurePhase.RUNNING
        self._advance_automatic(telemetry, live_values)
        return self.snapshot()

    def tick(self, dt_s: float, telemetry: VehicleTelemetry, live_values: dict[str, float]) -> ProcedureSnapshot:
        if self._phase == ProcedurePhase.WAITING_USER:
            step = self._steps[self._step_idx]
            if step.criteria:
                statuses = tuple(evaluate_criterion(c, live_values) for c in step.criteria)
                self._last_criteria = statuses
                unmet = [s for s in statuses if not s.met]
                self._guidance = unmet[0].guidance if unmet else ""
            elif self._guidance.startswith("Cannot start next ECU command"):
                ev = self._hooks.evaluate_guard(0x01)
                if ev.allowed:
                    self._guidance = ""
            return self.snapshot()
        if self._phase not in (ProcedurePhase.POLLING_ECU, ProcedurePhase.PAUSED_CRITERIA):
            return self.snapshot()

        step = self._steps[self._step_idx]
        self._elapsed_s += dt_s

        if self._workflow.preconditions.require_ignition_on and not telemetry.ignition_on:
            self._fail_active_step("Ignition turned OFF during active calibration — routine aborted by ECU.")
            return self.snapshot()

        if step.require_tester_present:
            self._tp_accum_s += dt_s
            if self._tp_accum_s >= 2.0:
                self._tp_accum_s -= 2.0
                self._tp_count += 1
                self._hooks.log_bus(
                    f"UDS 0x3E 0x80 TesterPresent -> {self._workflow.ecu_address} (keep-alive #{self._tp_count})"
                )

        # Evaluate live criteria (speed band, RPM peak, stationary lock, coolant temp, etc.)
        statuses = tuple(evaluate_criterion(c, live_values) for c in step.criteria)
        self._last_criteria = statuses

        for crit, st in zip(step.criteria, statuses):
            if not st.met and crit.abort_on_violation:
                self._send_stop_routine(reason=f"Safety criterion violated ({crit.label})")
                self._fail_active_step(st.guidance)
                return self.snapshot()

        all_met = all(s.met for s in statuses)
        target_dur = max(0.5, step.duration_s)

        if all_met:
            self._phase = ProcedurePhase.POLLING_ECU
            if step.trigger_mode == "PEAK_EVENT":
                self._step_hold_s = target_dur
            else:
                self._step_hold_s = min(target_dur, self._step_hold_s + dt_s)
            pct = min(100.0, (self._step_hold_s / target_dur) * 100.0)
            self._guidance = f"In progress ({pct:.0f}%) — maintain conditions until ECU completes."
        else:
            self._phase = ProcedurePhase.PAUSED_CRITERIA
            first_unmet = next(s for s in statuses if not s.met)
            self._guidance = first_unmet.guidance

        self._poll_accum_s += dt_s
        if self._poll_accum_s >= 1.0:
            self._poll_accum_s -= 1.0
            self._poll_count += 1
            sub_tag = step.routine_sub_id or self._workflow.routine_id or "0x31"
            pct = min(100.0, (self._step_hold_s / target_dur) * 100.0)
            state_lbl = "IN_PROGRESS" if all_met else "PAUSED_WAIT_CONDITIONS"
            # Explicitly verify WriteGuard permits 0x31 0x03 polling even while vehicle is moving
            self._hooks.evaluate_guard(0x03)
            self._last_frame = (
                f"TX {self._workflow.ecu_address}: 31 03 ({sub_tag}) -> "
                f"RX 71 03 ({state_lbl} {pct:.0f}%)"
            )
            self._hooks.log_bus(f"UDS 0x31 0x03 Poll {self._workflow.ecu_address} ({sub_tag}): {state_lbl} {pct:.0f}%")

        if self._step_hold_s >= target_dur:
            self._step_states[self._step_idx] = "done"
            self._step_idx += 1
            self._step_hold_s = 0.0
            self._poll_accum_s = 0.0
            self._last_criteria = ()
            self._phase = ProcedurePhase.RUNNING
            self._advance_automatic(telemetry, live_values)

        return self.snapshot()

    def abort(self, reason: str = "Aborted by technician") -> ProcedureSnapshot:
        if self._phase in self._TERMINAL_PHASES:
            return self.snapshot()
        if self._routine_started:
            self._send_stop_routine(reason=reason)
        if 0 <= self._step_idx < len(self._step_states):
            self._step_states[self._step_idx] = "aborted"
        self._phase = ProcedurePhase.ABORTED
        self._result_message = f"{reason}. Pre-write backup #{self._vault_slot} remains intact for 1-click Restore."
        self._guidance = "Procedure safely stopped via UDS 0x31 0x02 (stopRoutine)."
        return self.snapshot()

    def _send_stop_routine(self, reason: str) -> None:
        # WriteGuard always allows UDS 0x31 0x02 (stopRoutine) as a safe abort, even while moving!
        self._hooks.evaluate_guard(0x02)
        sub_tag = self._workflow.routine_id or "0x31"
        self._last_frame = f"TX {self._workflow.ecu_address}: 31 02 ({sub_tag}) -> RX 71 02 (STOPPED)"
        self._hooks.log_bus(f"UDS 0x31 0x02 StopRoutine {self._workflow.ecu_address} ({sub_tag}): {reason}")
        self._routine_started = False

    def _fail_active_step(self, message: str) -> None:
        if 0 <= self._step_idx < len(self._step_states):
            self._step_states[self._step_idx] = "failed"
        self._phase = ProcedurePhase.FAILED
        self._result_message = message
        self._guidance = message
        self._hooks.log_bus(f"PROCEDURE FAILED [{self._session_id}]: {message}")

    def _advance_automatic(self, telemetry: VehicleTelemetry, live_values: dict[str, float]) -> None:
        while self._step_idx < len(self._steps):
            step = self._steps[self._step_idx]
            self._step_states[self._step_idx] = "active"

            if step.kind == ProcedureStepKind.PRECONDITION_CHECK:
                ev = self._hooks.evaluate_guard(0x01)
                if not ev.allowed:
                    self._fail_active_step(f"Blocked by WriteGuard: {ev.deny_code}")
                    return
                if step.criteria:
                    statuses = tuple(evaluate_criterion(c, live_values) for c in step.criteria)
                    unmet = [s for s in statuses if not s.met]
                    if unmet:
                        self._last_criteria = statuses
                        self._fail_active_step(unmet[0].guidance)
                        return
                self._step_states[self._step_idx] = "done"
                self._step_idx += 1
                continue

            if step.kind == ProcedureStepKind.SNAPSHOT_BACKUP:
                slot, prev_hex = self._hooks.save_backup()
                self._vault_slot = slot
                self._prev_hex = prev_hex
                self._last_frame = f"VAULT SLOT #{slot}: CRC-32 verified backup ({prev_hex})"
                self._step_states[self._step_idx] = "done"
                self._step_idx += 1
                continue

            if step.kind == ProcedureStepKind.UDS_ROUTINE_START:
                if not step.allow_while_moving:
                    ev = self._hooks.evaluate_guard(0x01)
                    if not ev.allowed:
                        self._fail_active_step(f"Blocked before UDS 0x31 0x01 start: {ev.deny_code}")
                        return
                sub_tag = step.routine_sub_id or self._workflow.routine_id or self._workflow.coding_block_id
                self._new_hex = self._hooks.commit_write(sub_tag)
                self._routine_started = self._workflow.uds_service == 0x31
                if self._workflow.uds_service == 0x31:
                    self._last_frame = f"TX {self._workflow.ecu_address}: 31 01 ({sub_tag}) -> RX 71 01 (STARTED)"
                    self._hooks.log_bus(
                        f"UDS 0x31 0x01 StartRoutine {self._workflow.ecu_address} ({sub_tag}) -> ACCEPTED"
                    )
                else:
                    self._last_frame = (
                        f"TX {self._workflow.ecu_address}: 2E {self._workflow.coding_block_id} -> RX 6E (WRITTEN)"
                    )
                self._step_states[self._step_idx] = "done"
                self._step_idx += 1
                continue

            if step.kind == ProcedureStepKind.UDS_ROUTINE_STOP:
                self._send_stop_routine(reason="Normal completion")
                self._step_states[self._step_idx] = "done"
                self._step_idx += 1
                continue

            if step.kind == ProcedureStepKind.VERIFY_DTCS:
                cleared = self._hooks.clear_ecu_dtcs()
                self._last_frame = f"TX {self._workflow.ecu_address}: 14 FF FF FF -> RX 54 ({cleared} DTCs cleared)"
                self._step_states[self._step_idx] = "done"
                self._step_idx += 1
                continue

            if step.kind == ProcedureStepKind.USER_ACTION:
                self._phase = ProcedurePhase.WAITING_USER
                statuses = tuple(evaluate_criterion(c, live_values) for c in step.criteria)
                self._last_criteria = statuses
                unmet = [s for s in statuses if not s.met]
                self._guidance = unmet[0].guidance if unmet else ""
                self._hooks.log_bus(f"PROCEDURE WAIT_USER [{self._session_id}]: {step.title}")
                return

            if step.kind == ProcedureStepKind.LIVE_POLL:
                self._step_hold_s = 0.0
                self._poll_accum_s = 0.0
                self._tp_accum_s = 0.0
                statuses = tuple(evaluate_criterion(c, live_values) for c in step.criteria)
                self._last_criteria = statuses
                all_met = all(s.met for s in statuses)
                self._phase = ProcedurePhase.POLLING_ECU if all_met else ProcedurePhase.PAUSED_CRITERIA
                self._guidance = (
                    "ECU routine active — monitoring live progress via UDS 0x31 0x03..."
                    if all_met
                    else next(s.guidance for s in statuses if not s.met)
                )
                self._hooks.log_bus(
                    f"PROCEDURE LIVE_POLL [{self._session_id}]: {step.title} (duration={step.duration_s:.1f}s)"
                )
                return

        # All steps finished cleanly!
        self._phase = ProcedurePhase.COMPLETED
        self._routine_started = False
        self._guidance = "Procedure completed and verified."
        slot_txt = f"Backup #{self._vault_slot} verified & " if self._vault_slot is not None else ""
        self._result_message = f"{slot_txt}'{self._workflow.title}' completed cleanly."
        self._hooks.log_bus(f"PROCEDURE COMPLETED [{self._session_id}] '{self._workflow.id}'")

    def snapshot(self) -> ProcedureSnapshot:
        total = len(self._steps)
        done_count = sum(1 for s in self._step_states if s == "done")
        cur_idx = min(self._step_idx, total - 1) if total else 0
        cur = self._steps[cur_idx]

        step_pct = 100.0 if self._phase == ProcedurePhase.COMPLETED else 0.0
        if self._phase in (ProcedurePhase.POLLING_ECU, ProcedurePhase.PAUSED_CRITERIA) and cur.duration_s > 0:
            step_pct = min(100.0, (self._step_hold_s / max(0.5, cur.duration_s)) * 100.0)

        overall_pct = 100.0 if self._phase == ProcedurePhase.COMPLETED else (
            min(99.0, ((done_count + step_pct / 100.0) / max(1, total)) * 100.0)
        )
        summaries = tuple(
            ProcedureStepSummary(id=s.id, kind=s.kind.value, title=s.title, status=st)
            for s, st in zip(self._steps, self._step_states)
        )
        return ProcedureSnapshot(
            session_id=self._session_id,
            workflow_id=self._workflow.id,
            workflow_title=self._workflow.title,
            ecu_address=self._workflow.ecu_address,
            phase=self._phase,
            step_index=cur_idx,
            total_steps=total,
            current_step_id=cur.id,
            current_step_kind=cur.kind.value,
            current_step_title=cur.title,
            instruction=cur.instruction,
            action_label=cur.action_label,
            safety_warning=cur.safety_warning,
            real_world_duration=cur.real_world_duration,
            guidance=self._guidance,
            step_progress_pct=round(step_pct, 1),
            overall_progress_pct=round(overall_pct, 1),
            elapsed_s=round(self._elapsed_s, 1),
            criteria_status=self._last_criteria,
            steps_summary=summaries,
            vault_slot=self._vault_slot,
            previous_coding_hex=self._prev_hex,
            new_coding_hex=self._new_hex,
            tester_present_count=self._tp_count,
            poll_count=self._poll_count,
            uds_last_frame=self._last_frame,
            can_confirm=(self._phase == ProcedurePhase.WAITING_USER),
            can_abort=self.is_active,
            allow_while_moving=cur.allow_while_moving,
            result_message=self._result_message,
        )
