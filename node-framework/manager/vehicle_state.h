/* Single aggregated vehicle snapshot: one writer (the manager), many readers. */
#ifndef VEHICLE_STATE_H
#define VEHICLE_STATE_H

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

node_err_t vehicle_state_init(void);

/* Manager-only: replaces the entire snapshot. Never call from a worker or
 * a reader task — see CLAUDE.md invariant #2. */
node_err_t vehicle_state_write(const vehicle_state_t *new_state);

/* Any task may call this. Returns a copy under a short-timeout lock so a
 * reader can never see a torn snapshot, and never blocks the manager for
 * long even if a reader is slow. */
node_err_t vehicle_state_read(vehicle_state_t *out);

#ifdef __cplusplus
}
#endif

#endif /* VEHICLE_STATE_H */
