/* The one file that names every worker. A fifth subsystem is added here
 * and nowhere else in manager/ or rtos/. */
#include "worker.h"

static const worker_node_t *const s_registry[] = {
    &bms_node,
    &mppt_node,
    &motor_node,
    &driver_node,
};

const worker_node_t *const *worker_registry_all(size_t *out_count)
{
    if (out_count != NULL) {
        *out_count = sizeof(s_registry) / sizeof(s_registry[0]);
    }
    return s_registry;
}
