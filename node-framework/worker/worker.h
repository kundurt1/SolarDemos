/* The contract every worker node implements, plus the static registry. */
#ifndef WORKER_H
#define WORKER_H

#include <stddef.h>

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    node_id_t id;
    uint32_t  period_ms; /* how often the manager expects a report */

    node_err_t (*init)(void);
    node_err_t (*poll)(node_report_t *out);      /* MUST NOT block */
    node_err_t (*apply)(const node_cmd_t *cmd);   /* MUST NOT block */
    void (*on_timeout)(void);                     /* manager missed N reports */
} worker_node_t;

/* The four workers this framework ships. A fifth subsystem is added by
 * writing one of these structs and adding it to worker_registry_all(). */
extern const worker_node_t bms_node;
extern const worker_node_t mppt_node;
extern const worker_node_t motor_node;
extern const worker_node_t driver_node;

/* Returns the fixed-order array of all registered workers and its length.
 * The manager iterates this; it never references bms/mppt/motor/driver by
 * name outside of this file. */
const worker_node_t *const *worker_registry_all(size_t *out_count);

#ifdef __cplusplus
}
#endif

#endif /* WORKER_H */
