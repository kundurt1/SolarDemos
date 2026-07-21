# CLAUDE.md — Solar Car Node Framework

## What this is
A standalone reconstruction of the manager-worker node framework I built in C on
FreeRTOS for the MSU Solar Car Racing team, plus the integration layer that tied
4 independently-controlled STM32 subsystems into one coordinated vehicle system.

The team's production firmware is private. This repo rebuilds the architecture
against a simulated hardware layer so it compiles, runs, and can be tested on a
host machine (POSIX FreeRTOS port) with no board attached.

**Never present this as the team's shipping code.** The README says
"reconstruction / demonstrator" and it stays that way.

## Vehicle context
Four subsystems, each on its own STM32, each a "worker" node:
- `bms`      — battery management (cell voltages, pack temp, contactor state)
- `mppt`     — solar array charging (per-string current/voltage, tracking state)
- `motor`    — propulsion (throttle setpoint, RPM, controller faults)
- `driver`   — driver controls (throttle/brake input, mode switch, indicators)

One "manager" node owns the schedule: it polls workers on a fixed cycle,
aggregates state into a single vehicle snapshot, arbitrates conflicting
requests, and enforces fault states (e.g. BMS fault → motor torque cut).

## Architecture
```
manager/
  scheduler.c       # fixed-period tick, worker poll order, deadline tracking
  vehicle_state.c   # single aggregated snapshot, one writer, many readers
  arbitrator.c      # fault precedence + torque/charge command arbitration
  faults.c          # fault latching, clear conditions
worker/
  worker.h          # the contract every node implements
  bms_node.c
  mppt_node.c
  motor_node.c
  driver_node.c
transport/
  can_iface.h       # abstract send/recv — real driver or sim behind it
  can_sim.c         # in-process bus for host builds
rtos/
  tasks.c           # task creation, priorities, stack sizes
  queues.c          # inter-task queues, no shared mutable globals
sim/
  vehicle_sim.c     # generates plausible worker responses on host
tests/
```

## The contract every worker implements
```c
typedef struct {
    node_id_t   id;
    uint32_t    period_ms;        // how often the manager expects a report
    node_err_t (*init)(void);
    node_err_t (*poll)(node_report_t *out);   // MUST NOT block
    node_err_t (*apply)(const node_cmd_t *cmd);
    void       (*on_timeout)(void);           // manager missed N reports
} worker_node_t;
```
New subsystems get added by filling this struct and registering it. That's the
point of the framework — the manager doesn't know what a BMS is.

## Invariants — do not violate these
1. `poll()` and `apply()` never block, never malloc, never take a mutex held by
   a lower-priority task. All allocation is static or at init.
2. `vehicle_state` has exactly one writer (the manager task). Workers publish
   into queues; the manager drains them.
3. Fault precedence is fixed and total: `BMS_CRITICAL > MOTOR_FAULT >
   MPPT_FAULT > DRIVER_FAULT`. A higher fault always wins arbitration.
4. Three consecutive missed reports from a worker = that worker is DEAD.
   A dead BMS or motor node forces the vehicle into SAFE state.
5. Stack sizes and task priorities live in `rtos/tasks.c` and nowhere else.

## Build / run / test
```
make host      # POSIX FreeRTOS port + can_sim, runs on Linux/macOS
make test      # Unity tests, all host-side
make lint      # clang-format --dry-run --Werror
# make stm32   # cross-compile target, requires arm-none-eabi-gcc (optional)
```
`make host && ./build/vehicle_sim --duration 60` should print a coherent
60-second run: workers reporting, manager aggregating, no missed deadlines.

## Conventions
- C11, `-Wall -Wextra -Werror`. No warnings, ever.
- snake_case. Types end in `_t`. Every public function returns `node_err_t`.
- No dynamic allocation after init. Anything else is a bug.
- Every file starts with a one-line purpose comment. No file-level essays.

## What "done" looks like for this repo
A reviewer clones it, runs `make host && make test`, watches a simulated run,
reads `worker.h`, and understands in five minutes how a fifth subsystem would
be added. If they can't, the repo has failed regardless of how much code is in it.

## Tasks I want help with
- Fault-injection scenarios in `sim/` (BMS dropout mid-run, MPPT brownout,
  driver node babbling faster than its period).
- Deadline-miss instrumentation: log worst-case manager cycle time.
- A short `docs/ARCHITECTURE.md` with a manager/worker sequence diagram.