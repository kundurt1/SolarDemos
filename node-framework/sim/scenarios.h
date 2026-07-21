/* Fault-injection scenarios for vehicle_sim: perturb the plausible-telemetry
 * generator to exercise DEAD detection, fault arbitration, and mailbox
 * overwrite semantics under a chatty producer. */
#ifndef SCENARIOS_H
#define SCENARIOS_H

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    SCENARIO_NONE = 0,
    SCENARIO_BMS_DROPOUT,   /* BMS stops publishing entirely for a window */
    SCENARIO_MPPT_BROWNOUT, /* MPPT reports fault + near-zero output for a window */
    SCENARIO_DRIVER_BABBLE, /* driver publishes far faster than its period */
    SCENARIO_COUNT
} scenario_id_t;

/* Parses a CLI --scenario value (e.g. "bms-dropout"). Returns false and
 * leaves *out untouched if the name isn't recognized. */
bool scenario_parse(const char *name, scenario_id_t *out);
const char *scenario_name(scenario_id_t id);

/* Activates a scenario starting at now_ms. SCENARIO_NONE disarms. */
void scenario_select(scenario_id_t id, uint32_t now_ms);
scenario_id_t scenario_active(void);

/* Hooks the telemetry generator calls each publish decision. All are safe
 * no-ops when no scenario (or a different one) is active. */
bool     scenario_should_skip_publish(node_id_t id, uint32_t now_ms);
void     scenario_mutate_mppt(uint32_t now_ms, mppt_report_t *report);
uint32_t scenario_publish_period_ms(node_id_t id, uint32_t normal_period_ms, uint32_t now_ms);

#ifdef __cplusplus
}
#endif

#endif /* SCENARIOS_H */
