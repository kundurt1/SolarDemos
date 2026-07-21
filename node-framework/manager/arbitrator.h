/* Fault precedence + torque/charge command arbitration. */
#ifndef ARBITRATOR_H
#define ARBITRATOR_H

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Resolves the single active fault for this cycle from each worker's
 * latched state. Fixed total order (highest wins):
 *   BMS_CRITICAL > MOTOR_FAULT > MPPT_FAULT > DRIVER_FAULT
 * A dead BMS or motor worker (see scheduler.h) is treated as at least as
 * severe as that worker's own fault level, per CLAUDE.md invariant #4. */
fault_level_t arbitrator_resolve_fault(const bool latched[NODE_COUNT],
                                        const bool worker_dead[NODE_COUNT]);

/* True if this fault level (or the dead-worker rule) requires SAFE mode. */
bool arbitrator_requires_safe(fault_level_t active_fault,
                               const bool worker_dead[NODE_COUNT]);

/* Arbitrates the driver's throttle request into a motor torque command,
 * applying fault precedence: SAFE mode or a MOTOR/BMS_CRITICAL fault cuts
 * torque to zero outright; otherwise the driver's request passes through. */
node_err_t arbitrator_compute_motor_cmd(const vehicle_state_t *state, motor_cmd_t *out);

/* Arbitrates whether MPPT charging should be disabled this cycle
 * (SAFE mode or an MPPT/BMS_CRITICAL fault disables tracking). */
node_err_t arbitrator_compute_mppt_cmd(const vehicle_state_t *state, mppt_cmd_t *out);

#ifdef __cplusplus
}
#endif

#endif /* ARBITRATOR_H */
