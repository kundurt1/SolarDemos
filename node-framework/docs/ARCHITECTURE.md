# Architecture

This is a reconstruction of a manager-worker embedded framework, running on
a host machine via the FreeRTOS POSIX port. It is not the team's shipping
firmware — see the repo README and `CLAUDE.md` for that distinction.

## The shape of it

Four subsystems (BMS, MPPT, motor, driver controls) would each run on their
own STM32 in the real vehicle, talking to a manager over CAN. On this host
reconstruction there's no second microcontroller, so the "worker" side of
that CAN link is played by `sim/vehicle_sim.c`'s telemetry generator, and
the manager talks to each worker through a `worker_node_t` shim
(`worker/*_node.c`) that receives/sends over the simulated bus
(`transport/can_sim.c`). The manager itself never touches CAN, never touches
`bms_report_t`-shaped bytes on the wire — it only ever calls
`poll()`/`apply()`/`on_timeout()` on the generic contract.

```mermaid
sequenceDiagram
    participant Sim as sim/vehicle_sim.c<br/>(telemetry_task)
    participant Bus as transport/can_sim.c<br/>(mailboxes)
    participant Shim as worker/bms_node.c<br/>(worker_node_t)
    participant Sched as manager/scheduler.c<br/>(manager_task)
    participant Fault as manager/faults.c<br/>+ arbitrator.c
    participant State as manager/vehicle_state.c

    loop every worker's period_ms
        Sim->>Bus: can_send(CAN_ID_REPORT(BMS), frame)
    end

    loop every MANAGER_CYCLE_PERIOD_MS (10ms)
        Sched->>Shim: poll(&report)   [non-blocking, no malloc]
        Shim->>Bus: can_recv(CAN_ID_REPORT(BMS))
        Bus-->>Shim: latest frame (or NODE_ERR_TIMEOUT)
        Shim-->>Sched: node_report_t or an error

        alt fresh report (seq advanced)
            Sched->>Fault: faults_update(BMS, raw_fault)
        else missed (3rd consecutive)
            Sched->>Shim: on_timeout()
            Note over Sched: worker marked DEAD
        end

        Sched->>Fault: arbitrator_resolve_fault(latched, dead)
        Fault-->>Sched: active_fault, SAFE/RUN
        Sched->>State: vehicle_state_write(snapshot)   [single writer]

        Sched->>Shim: apply(&arbitrated_cmd)   [non-blocking, no malloc]
        Shim->>Bus: can_send(CAN_ID_CMD(BMS), frame)
    end

    Note over State: any task may vehicle_state_read() a copy
```

## Why a "manager-side shim" instead of the worker owning its own struct

`worker/bms_node.c` etc. implement `worker_node_t`, but they're not the
worker's firmware — they're the manager's proxy for talking to that worker.
That's a deliberate simplification for a single-binary host reconstruction:
in production, `bms_node`'s C file would run as separate firmware on its own
STM32, and its `poll()`/`apply()` counterparts here would instead be a real
CAN peripheral driver plus an RTOS task that owns a `bms_report_t` cache. The
`worker_node_t` contract and the manager's use of it are unchanged either
way — only what sits behind `can_send`/`can_recv` differs. This is the
seam described in CLAUDE.md's "New subsystems get added by filling this
struct and registering it" — the manager only ever sees the vtable.

## Where each invariant is enforced

1. **`poll()`/`apply()` never block, never malloc, no low-priority-held
   mutex.** Enforced structurally: they only call `can_send`/`can_recv`,
   which are `xQueueOverwrite`/`xQueuePeek` with a zero timeout — and build
   enforced: `configSUPPORT_DYNAMIC_ALLOCATION` is off, so there is no
   `pvPortMalloc` to call even by accident. See the README for the one
   POSIX-simulator-only exception, which is outside this call path.
2. **`vehicle_state` has exactly one writer.** `manager/vehicle_state.c`
   only exposes `_write()` (called once, from `scheduler_run_cycle()`, which
   itself only runs on the manager task) and `_read()` (a short-timeout
   mutex-guarded copy, safe for any task).
3. **Fixed total fault precedence.** `fault_level_t` in `include/node_types.h`
   is declared in strict numeric order
   (`BMS_CRITICAL > MOTOR_FAULT > MPPT_FAULT > DRIVER_FAULT`), and
   `arbitrator_resolve_fault()` (`manager/arbitrator.c`) is the *only* place
   that picks a winner — by taking the max. `tests/test_arbitrator.c` pins
   this order down explicitly.
4. **3 consecutive missed reports = DEAD; dead BMS/motor forces SAFE.**
   `manager/scheduler.c` tracks a per-worker `miss_streak`, and
   `arbitrator_requires_safe()` treats a dead BMS or motor exactly like that
   worker's own fault — see `tests/test_scheduler.c`.
5. **Stack sizes and task priorities live only in `rtos/tasks.c`.** No other
   file defines a `StackType_t` buffer, a priority macro, or calls
   `xTaskCreateStatic`. `sim/vehicle_sim.c` and `manager/scheduler.c` are
   deliberately unaware of task timing beyond the `now_ms`/`duration_ms`
   values passed into them.

## Deadline-miss instrumentation

`rtos/tasks.c`'s manager task measures each cycle's wall time (in ticks,
which are 1:1 with milliseconds at `configTICK_RATE_HZ = 1000`) and reports
it to `manager/scheduler.c` via `scheduler_record_cycle_duration()`, which
tracks the worst cycle seen and a running deadline-miss count against the
10ms manager cycle budget. Both are printed in `vehicle_sim`'s periodic
status line and final summary. `scheduler.c` itself has no FreeRTOS
dependency — it's handed a duration and a budget, and is fully host-testable
without an OS running.

## Fault-injection scenarios (`sim/scenarios.c`)

- **`bms-dropout`**: `vehicle_sim_publish_tick()` stops sending BMS reports
  for 500ms (> 3 × BMS's 50ms period), which walks through invariant #4 end
  to end: 3 misses → DEAD → SAFE mode → torque cut + contactor-open command.
- **`mppt-brownout`**: MPPT reports are mutated to zero output + `fault =
  true` for 800ms. Demonstrates a latched fault that does *not* force SAFE
  (MPPT isn't BMS/motor) but does disable MPPT tracking via
  `arbitrator_compute_mppt_cmd()`, and clears on its own after
  `FAULT_CLEAR_STREAK` clean reports.
- **`driver-babble`**: the driver publishes at 4x its normal rate for 1s.
  Because `can_sim`'s mailboxes are latest-value overwrite (not a queue),
  extra frames are simply superseded — the manager still only picks up one
  fresh value per its own fixed poll cadence. Demonstrates that a chatty
  producer can't destabilize the manager's fixed-period schedule.
