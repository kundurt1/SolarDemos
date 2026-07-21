/* Test-only stand-ins for sim/vehicle_sim.c's telemetry hooks. rtos/tasks.c
 * is linked into the test binary for its FreeRTOS static-allocation hooks
 * (vApplicationGetIdleTaskMemory, app_assert_failed); the real telemetry
 * generator isn't, since it owns main() and the test runner supplies its
 * own. These no-ops satisfy the link without pulling that in. */
#include "vehicle_sim.h"

void vehicle_sim_task_init(uint32_t now_ms)
{
    (void)now_ms;
}

void vehicle_sim_publish_tick(uint32_t now_ms)
{
    (void)now_ms;
}

void vehicle_sim_maybe_log(uint32_t now_ms)
{
    (void)now_ms;
}
