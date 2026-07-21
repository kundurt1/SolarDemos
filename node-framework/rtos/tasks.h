/* Task creation entry point. Stack sizes and priorities are defined only
 * in tasks.c — see CLAUDE.md invariant #5. */
#ifndef TASKS_H
#define TASKS_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Creates the manager and telemetry-sim tasks and starts the FreeRTOS
 * scheduler. Blocks until the manager task ends the scheduler after
 * `duration_ms` of simulated run time, then returns. */
void rtos_tasks_create(uint32_t duration_ms);

#ifdef __cplusplus
}
#endif

#endif /* TASKS_H */
