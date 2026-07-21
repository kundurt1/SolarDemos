/* Fixed-period tick: worker poll order, deadline tracking, DEAD detection,
 * and manager-cycle orchestration (poll -> latch faults -> resolve ->
 * arbitrate -> apply -> publish snapshot). */
#ifndef SCHEDULER_H
#define SCHEDULER_H

#include "node_types.h"
#include "worker.h"

#ifdef __cplusplus
extern "C" {
#endif

/* CLAUDE.md invariant #4: three consecutive missed reports = DEAD. */
#define SCHEDULER_MISS_LIMIT 3

/* Registers the fixed worker set (in poll order) and resets all tracking
 * state. `workers`/`count` must outlive the scheduler — pass
 * worker_registry_all()'s result. */
node_err_t scheduler_init(const worker_node_t *const *workers, size_t count, uint32_t now_ms);

/* Polls every worker whose fixed-period deadline is due as of now_ms (in
 * registry/poll order), updates miss streaks and DEAD state, latches raw
 * faults, resolves the vehicle-wide fault + mode, arbitrates commands,
 * applies them, and publishes the new snapshot via vehicle_state_write(). */
node_err_t scheduler_run_cycle(uint32_t now_ms);

/* Deadline-miss instrumentation. The caller (rtos/tasks.c) measures actual
 * wall/tick duration around scheduler_run_cycle() and reports it here;
 * scheduler.c stays free of any OS-tick dependency so it's host-testable. */
void     scheduler_record_cycle_duration(uint32_t duration_ms, uint32_t budget_ms);
uint32_t scheduler_worst_cycle_ms(void);
uint32_t scheduler_deadline_miss_count(void);

bool scheduler_worker_is_dead(node_id_t id);

#ifdef __cplusplus
}
#endif

#endif /* SCHEDULER_H */
