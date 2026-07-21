# Solar Car Node Framework

A standalone **reconstruction / demonstrator** of the manager-worker node
framework built in C on FreeRTOS for the MSU Solar Car Racing team, plus the
integration layer that ties 4 independently-controlled STM32 subsystems into
one coordinated vehicle system.

**This is not the team's shipping code.** The production firmware is
private; this repo rebuilds the architecture against a simulated hardware
layer so it compiles, runs, and can be tested on a host machine (POSIX
FreeRTOS port) with no board attached. See `CLAUDE.md` for the full design
brief this was built from, and `docs/ARCHITECTURE.md` for how it fits
together.

## What's here

- A fixed-period **manager** that polls four **worker** nodes (BMS, MPPT,
  motor, driver controls), aggregates their state, arbitrates faults with a
  fixed precedence order, and forces the vehicle into a SAFE state when it
  has to.
- A simulated in-process **CAN bus** (`transport/can_sim.c`) so the
  manager/worker split is real — workers publish telemetry, the manager only
  ever talks to a generic `worker_node_t` contract, never to "a BMS".
- A **telemetry generator + fault-injection scenarios** (`sim/`) that stand
  in for real hardware on a host build.
- **Unity** unit tests for the fault precedence, latch/clear, and 3-miss
  DEAD-detection logic — no OS required to run them.
- **Deadline-miss instrumentation**: the manager's worst observed cycle time
  and deadline-miss count are tracked and printed.

## Build / run / test

```sh
make host                          # builds ./build/vehicle_sim
./build/vehicle_sim --duration 60   # coherent 60s run, prints a status line every 2s

make test                          # Unity suite, runs on the host, no board/OS needed
make lint                          # clang-format --dry-run --Werror, if installed
```

FreeRTOS is expected at `/Users/sravankundurthi/FreeRTOS/FreeRTOS-Kernel` by
default; override with `make host FREERTOS_KERNEL_DIR=/path/to/FreeRTOS-Kernel`.

### Fault-injection scenarios

```sh
./build/vehicle_sim --duration 3 --scenario bms-dropout    # BMS -> DEAD -> vehicle SAFE
./build/vehicle_sim --duration 2 --scenario mppt-brownout  # MPPT fault latches, clears via debounce
./build/vehicle_sim --duration 2 --scenario driver-babble  # driver publishes 4x its period; manager unaffected
```

## Layout

See `CLAUDE.md` for the full architecture write-up and the invariants this
framework is built to hold. Short version:

```
manager/    scheduler, single-writer vehicle state, fault latch/arbitration
worker/     the worker_node_t contract + the 4 worker shims + the registry
transport/  abstract CAN interface + the in-process simulated bus
rtos/       task creation, priorities, stack sizes (the only place they live)
sim/        plausible telemetry generation, fault-injection scenarios, main()
tests/      Unity suite (vendored under tests/vendor/unity)
docs/       ARCHITECTURE.md
```

## A note on "no dynamic allocation"

`configSUPPORT_DYNAMIC_ALLOCATION` is off — every task, queue, and mutex the
framework itself creates uses the FreeRTOS `*Static()` APIs, with backing
memory defined once in `rtos/tasks.c`. The one exception is a POSIX-port
implementation detail, not this framework: the host **simulator port** backs
each FreeRTOS task with a real pthread and mallocs a 1-byte marker once, at
that pthread's startup, to tag it as "a FreeRTOS thread" — see
`prvMarkAsFreeRTOSThread()` in the kernel's `portable/ThirdParty/GCC/Posix/port.c`.
That happens once per task at creation time, never inside the steady-state
poll/arbitrate/apply cycle, and disappears entirely on a real STM32 target
where tasks are threads on bare silicon, not pthreads.
