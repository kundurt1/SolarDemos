/* Fault latching: a raw fault flag latches immediately and only clears
 * after a debounce streak of clean reports, so a single flaky reading
 * can't chatter the vehicle in and out of SAFE. */
#ifndef FAULTS_H
#define FAULTS_H

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Consecutive fault-free reports required before a latch clears. */
#define FAULT_CLEAR_STREAK 5

void faults_init(void);

/* Feed one worker's raw fault reading for this cycle. Returns the node's
 * latched state after applying this reading (true = latched fault). */
bool faults_update(node_id_t id, bool raw_fault);

/* Latched state without mutating anything (for readers/tests). */
bool faults_is_latched(node_id_t id);

/* Maps a node id to the fault level it contributes when latched. Fixed,
 * total order — see CLAUDE.md invariant #3. */
fault_level_t faults_level_for_node(node_id_t id);

#ifdef __cplusplus
}
#endif

#endif /* FAULTS_H */
