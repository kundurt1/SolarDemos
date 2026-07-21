/* Host (POSIX) FreeRTOS config: static allocation only, no software timers. */
#ifndef FREERTOS_CONFIG_H
#define FREERTOS_CONFIG_H

#include <pthread.h>

#define configUSE_PREEMPTION                    1
#define configUSE_PORT_OPTIMISED_TASK_SELECTION 0
#define configUSE_TICKLESS_IDLE                 0
#define configCPU_CLOCK_HZ                      (1000000UL)
#define configTICK_RATE_HZ                      (1000)
#define configMAX_PRIORITIES                    (5)
#define configMINIMAL_STACK_SIZE                ((unsigned short)PTHREAD_STACK_MIN)
#define configMAX_TASK_NAME_LEN                 (16)
#define configUSE_16_BIT_TICKS                  0
#define configIDLE_SHOULD_YIELD                 1
#define configUSE_MUTEXES                       1
#define configUSE_RECURSIVE_MUTEXES             0
#define configUSE_COUNTING_SEMAPHORES           0
#define configQUEUE_REGISTRY_SIZE               0
#define configUSE_QUEUE_SETS                    0
#define configUSE_TIME_SLICING                  1
#define configUSE_NEWLIB_REENTRANT              0
#define configENABLE_BACKWARD_COMPATIBILITY     0
#define configNUM_THREAD_LOCAL_STORAGE_POINTERS 0
#define configSTACK_DEPTH_TYPE                  uint32_t
#define configMESSAGE_BUFFER_LENGTH_TYPE        size_t

/* This framework enforces CLAUDE.md invariant #1 ("no dynamic allocation
 * after init") at build time: dynamic allocation is off outright, so every
 * task/queue/mutex the framework creates must use the *Static() APIs. Their
 * backing memory is defined once, in rtos/tasks.c — invariant #5. */
#define configSUPPORT_STATIC_ALLOCATION     1
#define configSUPPORT_DYNAMIC_ALLOCATION    0
#define configKERNEL_PROVIDED_STATIC_MEMORY 0

#define configUSE_IDLE_HOOK                0
#define configUSE_TICK_HOOK                0
#define configUSE_DAEMON_TASK_STARTUP_HOOK 0
#define configUSE_APPLICATION_TASK_TAG     0
#define configCHECK_FOR_STACK_OVERFLOW     2
#define configUSE_MALLOC_FAILED_HOOK       0
#define configUSE_TRACE_FACILITY           0
#define configGENERATE_RUN_TIME_STATS      0

#define configUSE_TIMERS      0
#define configUSE_CO_ROUTINES 0

#define INCLUDE_vTaskPrioritySet           0
#define INCLUDE_uxTaskPriorityGet          0
#define INCLUDE_vTaskDelete                1
#define INCLUDE_vTaskSuspend               0
#define INCLUDE_vTaskDelayUntil            1
#define INCLUDE_vTaskDelay                 1
#define INCLUDE_xTaskGetSchedulerState     1
#define INCLUDE_uxTaskGetStackHighWaterMark 1
#define INCLUDE_eTaskGetState              0
#define INCLUDE_xTaskGetCurrentTaskHandle  1
#define INCLUDE_xTaskGetIdleTaskHandle     0
#define INCLUDE_xTimerPendFunctionCall     0
#define INCLUDE_xTaskAbortDelay            0
#define INCLUDE_xSemaphoreGetMutexHolder   1
#define INCLUDE_xQueueGetMutexHolder       1

/* Assertion hook — implemented in rtos/tasks.c, prints and aborts so a
 * violated invariant fails loudly on a host build instead of limping on. */
extern void app_assert_failed(const char *file, int line);
#define configASSERT(x) \
    if ((x) == 0)        \
    app_assert_failed(__FILE__, __LINE__)

#endif /* FREERTOS_CONFIG_H */
