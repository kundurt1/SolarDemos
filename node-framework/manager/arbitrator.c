/* Fault precedence total order + command arbitration. */
#include "arbitrator.h"

#include <stddef.h>

#include "faults.h"

fault_level_t arbitrator_resolve_fault(const bool latched[NODE_COUNT],
                                        const bool worker_dead[NODE_COUNT])
{
    fault_level_t highest = FAULT_NONE;

    for (int i = 0; i < NODE_COUNT; i++) {
        node_id_t     id    = (node_id_t)i;
        fault_level_t level = faults_level_for_node(id);

        /* A dead worker is at least as severe as its own fault level —
         * CLAUDE.md invariant #4 (dead BMS/motor forces SAFE) is a special
         * case of "BMS_CRITICAL/MOTOR_FAULT wins", handled uniformly here. */
        bool contributes = (latched != NULL && latched[i]) ||
                            (worker_dead != NULL && worker_dead[i]);

        if (contributes && level > highest) {
            highest = level;
        }
    }
    return highest;
}

bool arbitrator_requires_safe(fault_level_t active_fault, const bool worker_dead[NODE_COUNT])
{
    if (active_fault == FAULT_BMS_CRITICAL || active_fault == FAULT_MOTOR) {
        return true;
    }
    if (worker_dead != NULL && (worker_dead[NODE_BMS] || worker_dead[NODE_MOTOR])) {
        return true;
    }
    return false;
}

node_err_t arbitrator_compute_motor_cmd(const vehicle_state_t *state, motor_cmd_t *out)
{
    if (state == NULL || out == NULL) {
        return NODE_ERR_INVALID;
    }

    if (state->mode == VEHICLE_SAFE || state->active_fault >= FAULT_MOTOR) {
        out->torque_setpoint_pct = 0;
        return NODE_OK;
    }

    if (state->driver.fault || state->driver.brake_pressed) {
        out->torque_setpoint_pct = 0;
        return NODE_OK;
    }

    out->torque_setpoint_pct = state->driver.throttle_pct;
    return NODE_OK;
}

node_err_t arbitrator_compute_mppt_cmd(const vehicle_state_t *state, mppt_cmd_t *out)
{
    if (state == NULL || out == NULL) {
        return NODE_ERR_INVALID;
    }

    out->disable_tracking = (state->mode == VEHICLE_SAFE) ||
                             (state->active_fault >= FAULT_MPPT);
    return NODE_OK;
}
