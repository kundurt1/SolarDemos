/* Inter-task queue handles. No shared mutable globals — tasks that need to
 * coordinate do it through here, not through ad hoc static flags. */
#ifndef QUEUES_H
#define QUEUES_H

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Posted once, by the manager task, when the run duration elapses. The
 * telemetry-sim task watches for it (non-blocking peek) and winds down. */
node_err_t queues_init(void);
node_err_t shutdown_signal_post(void);
bool       shutdown_signal_is_set(void);

#ifdef __cplusplus
}
#endif

#endif /* QUEUES_H */
