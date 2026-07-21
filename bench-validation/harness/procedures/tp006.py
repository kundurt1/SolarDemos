"""TP-006 Brownout recovery."""

from __future__ import annotations

from typing import ClassVar, Protocol, cast

from harness.capabilities import (
    ConfigStore,
    PacketLink,
    RadioState,
    RadioStateControl,
    SupplyControl,
)
from harness.criteria import Criterion, MetricValue
from harness.procedures.base import Procedure
from harness.procedures.registry import register
from harness.run_record import ProcedureRun, RunContext, RunEvent, Series


@register
class TP006(Procedure):
    id: ClassVar[str] = "TP-006"
    version: ClassVar[str] = "1.0"
    title: ClassVar[str] = "Brownout recovery — supply dips below threshold"
    doc_path: ClassVar[str] = "procedures/TP-006-brownout-recovery.md"
    requires: ClassVar[tuple[type, ...]] = (
        PacketLink,
        RadioStateControl,
        SupplyControl,
        ConfigStore,
    )
    nominal_duration_s: ClassVar[float] = 600.0
    supports_fast: ClassVar[bool] = True

    dip_count: ClassVar[int] = 50
    dip_to_v: ClassVar[float] = 2.80
    dip_duration_s: ClassVar[float] = 0.020

    criteria: ClassVar[tuple[Criterion, ...]] = (
        Criterion(
            id="TP-006-C1",
            statement="Device recovers to a responsive state within 5 s of every supply dip",
            metric="max_recovery_time_s",
            op="<=",
            threshold=5.0,
            unit="s",
            note="measured from supply restored to first correctly-sequenced packet received",
        ),
        Criterion(
            id="TP-006-C2",
            statement="Stored configuration survives every dip intact",
            metric="config_corruptions",
            op="==",
            threshold=0,
            note=(
                "device-computed config CRC must match what the harness wrote. A device that "
                "boots to defaults after a dip is not recovered, it is merely running"
            ),
        ),
        Criterion(
            id="TP-006-C3",
            statement="Device recovers from every dip — none left unresponsive",
            metric="failed_recoveries",
            op="==",
            threshold=0,
            note="a dip the device never came back from is distinct from a slow recovery",
        ),
        Criterion(
            id="TP-006-C4",
            statement="Radio returns to the configured channel after every dip",
            metric="wrong_channel_boots",
            op="==",
            threshold=0,
            note=(
                "the failure mode this procedure exists to catch: a device that comes up "
                "healthy on the wrong channel looks fine on the bench and is silent on track"
            ),
        ),
    )

    nominal_v: ClassVar[float] = 3.30
    recovery_timeout_s: ClassVar[float] = 5.0
    inter_dip_s: ClassVar[float] = 8.0

    def execute(self, ctx: RunContext) -> ProcedureRun:
        dev = cast(BrownoutDevice, ctx.device)

        # Setup step 1, and the procedure turns on it: provision a NON-default
        # channel. Test with the default and a device that loses its config is
        # indistinguishable from one that kept it.
        configured_channel = _configured_channel(dev)
        _provision(dev, configured_channel)
        expected_crc = dev.expected_config_crc32()

        dev.set_radio_state(RadioState.TX)

        events: list[RunEvent] = []
        supply_t: list[float] = []
        supply_v: list[float] = []
        recovery_times: list[float] = []

        corruptions = 0
        failed_recoveries = 0
        wrong_channel = 0
        tear_events = 0
        first_corruption_dip = 0
        config_was_ok = True
        t0 = ctx.clock.now()

        for dip in range(self.dip_count):
            # Dips are not synchronised to device activity. The interesting
            # failures are exactly the ones where the dip lands mid-write, and a
            # dip that always arrives at a convenient moment tests nothing.
            ctx.clock.sleep(self.inter_dip_s * (0.7 + 0.6 * ((dip * 7919 % 97) / 97.0)))

            supply_t.append(ctx.clock.now() - t0)
            supply_v.append(dev.read_supply_v())

            dev.set_supply_v(self.dip_to_v)
            ctx.clock.sleep(self.dip_duration_s)
            supply_t.append(ctx.clock.now() - t0)
            supply_v.append(self.dip_to_v)

            dev.set_supply_v(self.nominal_v)
            restored_at = ctx.clock.now()

            recovered_at = self._await_recovery(dev, ctx, restored_at)
            if recovered_at is None:
                failed_recoveries += 1
                events.append(
                    RunEvent(
                        t_s=restored_at - t0,
                        kind="dip_failed",
                        detail=f"dip {dip + 1}: device did not respond within "
                        f"{self.recovery_timeout_s} s",
                    )
                )
                continue

            recovery_s = recovered_at - restored_at
            recovery_times.append(recovery_s)

            crc_ok = dev.config_crc32() == expected_crc
            channel_ok = _active_channel(dev) == configured_channel

            if not crc_ok:
                # Every dip after the first tear also finds a bad CRC: step 3
                # forbids re-provisioning, and a torn record does not heal. So
                # this counts dips that found the config broken, which is what
                # C2 asks ("survives every dip intact"), not independent tears.
                corruptions += 1
                if config_was_ok:
                    # The dip that actually did it. Recorded separately, because
                    # "27 dips found it corrupt" and "27 dips corrupted it" are
                    # very different sentences and only one of them is true.
                    tear_events += 1
                    first_corruption_dip = dip + 1
            if not channel_ok:
                wrong_channel += 1
            config_was_ok = crc_ok

            supply_t.append(ctx.clock.now() - t0)
            supply_v.append(dev.read_supply_v())

            events.append(
                RunEvent(
                    t_s=restored_at - t0,
                    kind="dip_ok" if crc_ok else "dip_config_corrupt",
                    detail=(
                        f"dip {dip + 1}: recovered in {recovery_s:.2f} s, "
                        f"config CRC {'match' if crc_ok else 'MISMATCH'}, "
                        f"channel {_active_channel(dev)}"
                        f"{'' if channel_ok else f' (expected {configured_channel})'}"
                    ),
                )
            )

        run = ProcedureRun(
            time_basis=ctx.time_basis(self.nominal_duration_s),
            series=[Series(name="supply_v", unit="V", t_s=supply_t, values=supply_v)],
            events=events,
        )
        run.extra.update(
            {
                "dips_commanded": self.dip_count,
                "dip_to_v": self.dip_to_v,
                "dip_duration_s": self.dip_duration_s,
                "configured_channel": configured_channel,
                "expected_config_crc32": expected_crc,
                "config_corruptions": corruptions,
                "tear_events": tear_events,
                "first_corruption_dip": first_corruption_dip,
                "failed_recoveries": failed_recoveries,
                "wrong_channel_boots": wrong_channel,
                "max_recovery_time_s": max(recovery_times) if recovery_times else 0.0,
                "mean_recovery_time_s": (
                    sum(recovery_times) / len(recovery_times) if recovery_times else 0.0
                ),
            }
        )
        return run

    def _await_recovery(
        self, dev: BrownoutDevice, ctx: RunContext, restored_at: float
    ) -> float | None:
        while ctx.clock.now() - restored_at < self.recovery_timeout_s:
            if dev.is_up():
                return ctx.clock.now()
            ctx.clock.sleep(0.05)
        return None

    def derive_metrics(self, run: ProcedureRun) -> dict[str, MetricValue]:
        return {
            "max_recovery_time_s": float(run.extra["max_recovery_time_s"]),
            "mean_recovery_time_s": float(run.extra["mean_recovery_time_s"]),
            "config_corruptions": int(run.extra["config_corruptions"]),
            "tear_events": int(run.extra["tear_events"]),
            "first_corruption_dip": int(run.extra["first_corruption_dip"]),
            "failed_recoveries": int(run.extra["failed_recoveries"]),
            "wrong_channel_boots": int(run.extra["wrong_channel_boots"]),
            "dips_commanded": int(run.extra["dips_commanded"]),
        }


class BrownoutDevice(PacketLink, RadioStateControl, SupplyControl, ConfigStore, Protocol):
    """What TP-006 needs. Narrowed after preflight."""

    def is_up(self) -> bool: ...


def _configured_channel(dev: object) -> int:
    profile = getattr(dev, "profile", None)
    if profile is not None:
        return int(profile.configured_channel)
    return 42


def _provision(dev: object, channel: int) -> None:
    provision = getattr(dev, "provision_config", None)
    if callable(provision):
        provision(channel)


def _active_channel(dev: object) -> int:
    channel = getattr(dev, "channel", None)
    if channel is not None:
        return int(channel)
    return -1
