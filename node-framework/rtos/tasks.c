/* The one file that owns task creation, priorities, and stack sizes
 * (CLAUDE.md invariant #5). Also hosts the FreeRTOS static-allocation and
 * assertion hooks required by config/FreeRTOSConfig.h. */
#include "tasks.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#include "FreeRTOS.h"
#include "task.h"

#include "queues.h"
#include "scheduler.h"
#include "vehicle_sim.h"

/* --- the only place stack sizes and priorities are defined ------------- */
#define MANAGER_TASK_STACK_WORDS    (configMINIMAL_STACK_SIZE * 4)
#define TELEMETRY_TASK_STACK_WORDS  (configMINIMAL_STACK_SIZE * 4)
#define IDLE_TASK_STACK_WORDS       (configMINIMAL_STACK_SIZE)

#define MANAGER_TASK_PRIORITY   (tskIDLE_PRIORITY + 2)
#define TELEMETRY_TASK_PRIORITY (tskIDLE_PRIORITY + 1)

/* The manager polls on this fixed period. It must be short enough to poll
 * every worker at least once per that worker's own period_ms (fastest is
 * 20ms for motor/driver), so 10ms gives 2x margin. A cycle that overruns
 * this budget counts as a deadline miss. */
#define MANAGER_CYCLE_PERIOD_MS 10

/* Telemetry publish cadence — fast enough that no worker's period_ms is
 * missed by more than this granularity. */
#define TELEMETRY_TICK_MS 5

static StaticTask_t s_manager_tcb;
static StackType_t  s_manager_stack[MANAGER_TASK_STACK_WORDS];

static StaticTask_t s_telemetry_tcb;
static StackType_t  s_telemetry_stack[TELEMETRY_TASK_STACK_WORDS];

static StaticTask_t s_idle_tcb;
static StackType_t  s_idle_stack[IDLE_TASK_STACK_WORDS];

static void manager_task(void *pv)
{
    uint32_t   duration_ms = (uint32_t)(uintptr_t)pv;
    TickType_t last_wake   = xTaskGetTickCount();
    uint32_t   now_ms      = 0;

    for (;;) {
        TickType_t t0 = xTaskGetTickCount();
        scheduler_run_cycle(now_ms);
        TickType_t t1 = xTaskGetTickCount();

        /* configTICK_RATE_HZ is 1000, so one tick is one millisecond and
         * this subtraction is already a duration in ms. */
        scheduler_record_cycle_duration((uint32_t)(t1 - t0), MANAGER_CYCLE_PERIOD_MS);

        now_ms += MANAGER_CYCLE_PERIOD_MS;
        if (now_ms >= duration_ms) {
            /* Best-effort notice — see rtos/queues.c. The scheduler tick
             * stops shortly after vTaskEndScheduler(), so nothing downstream
             * is relying on this being observed. */
            shutdown_signal_post();
            vTaskEndScheduler();
        }

        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(MANAGER_CYCLE_PERIOD_MS));
    }
}

static void telemetry_task(void *pv)
{
    (void)pv;
    TickType_t last_wake = xTaskGetTickCount();
    uint32_t   now_ms     = 0;

    for (;;) {
        vehicle_sim_publish_tick(now_ms);
        vehicle_sim_maybe_log(now_ms);
        now_ms += TELEMETRY_TICK_MS;
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(TELEMETRY_TICK_MS));
    }
}

void rtos_tasks_create(uint32_t duration_ms)
{
    vehicle_sim_task_init(0);

    (void)xTaskCreateStatic(manager_task, "manager", MANAGER_TASK_STACK_WORDS,
                             (void *)(uintptr_t)duration_ms, MANAGER_TASK_PRIORITY,
                             s_manager_stack, &s_manager_tcb);

    (void)xTaskCreateStatic(telemetry_task, "telemetry", TELEMETRY_TASK_STACK_WORDS, NULL,
                             TELEMETRY_TASK_PRIORITY, s_telemetry_stack, &s_telemetry_tcb);

    vTaskStartScheduler();
    /* Returns here once manager_task calls vTaskEndScheduler(). */
}

/* --- FreeRTOS static-allocation + assertion hooks ----------------------- */

void vApplicationGetIdleTaskMemory(StaticTask_t **ppxIdleTaskTCBBuffer,
                                    StackType_t  **ppxIdleTaskStackBuffer,
                                    configSTACK_DEPTH_TYPE *puxIdleTaskStackSize)
{
    *ppxIdleTaskTCBBuffer   = &s_idle_tcb;
    *ppxIdleTaskStackBuffer = s_idle_stack;
    *puxIdleTaskStackSize   = IDLE_TASK_STACK_WORDS;
}

void vApplicationStackOverflowHook(TaskHandle_t xTask, char *pcTaskName)
{
    (void)xTask;
    fprintf(stderr, "STACK OVERFLOW in task \"%s\"\n", pcTaskName);
    abort();
}

void app_assert_failed(const char *file, int line)
{
    fprintf(stderr, "assertion failed at %s:%d\n", file, line);
    abort();
}
