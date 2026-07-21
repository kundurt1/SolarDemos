/* Entry points rtos/tasks.c calls into for the telemetry-sim task. */
#ifndef VEHICLE_SIM_H
#define VEHICLE_SIM_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

void vehicle_sim_task_init(uint32_t now_ms);
void vehicle_sim_publish_tick(uint32_t now_ms);

/* Prints a one-line status snapshot every couple of simulated seconds, so a
 * reviewer watching `make host && ./build/vehicle_sim` sees the run
 * progress rather than just a final summary. */
void vehicle_sim_maybe_log(uint32_t now_ms);

#ifdef __cplusplus
}
#endif

#endif /* VEHICLE_SIM_H */
