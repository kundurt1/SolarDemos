/* Fault-injection scenario state + hook implementations. */
#include "scenarios.h"

#include <string.h>

#define DROPOUT_WINDOW_MS   500  /* > 3 * bms_node period_ms (50ms) */
#define BROWNOUT_WINDOW_MS  800
#define BABBLE_WINDOW_MS    1000
#define BABBLE_PERIOD_DIVISOR 4  /* driver publishes 4x faster than normal */

static scenario_id_t s_active    = SCENARIO_NONE;
static uint32_t       s_start_ms = 0;

bool scenario_parse(const char *name, scenario_id_t *out)
{
    if (name == NULL || out == NULL) {
        return false;
    }
    static const struct {
        const char   *name;
        scenario_id_t id;
    } table[] = {
        {"none", SCENARIO_NONE},
        {"bms-dropout", SCENARIO_BMS_DROPOUT},
        {"mppt-brownout", SCENARIO_MPPT_BROWNOUT},
        {"driver-babble", SCENARIO_DRIVER_BABBLE},
    };
    for (size_t i = 0; i < sizeof(table) / sizeof(table[0]); i++) {
        if (strcmp(name, table[i].name) == 0) {
            *out = table[i].id;
            return true;
        }
    }
    return false;
}

const char *scenario_name(scenario_id_t id)
{
    switch (id) {
        case SCENARIO_NONE:
            return "none";
        case SCENARIO_BMS_DROPOUT:
            return "bms-dropout";
        case SCENARIO_MPPT_BROWNOUT:
            return "mppt-brownout";
        case SCENARIO_DRIVER_BABBLE:
            return "driver-babble";
        default:
            return "unknown";
    }
}

void scenario_select(scenario_id_t id, uint32_t now_ms)
{
    s_active   = id;
    s_start_ms = now_ms;
}

scenario_id_t scenario_active(void)
{
    return s_active;
}

bool scenario_should_skip_publish(node_id_t id, uint32_t now_ms)
{
    if (s_active != SCENARIO_BMS_DROPOUT || id != NODE_BMS) {
        return false;
    }
    return (now_ms - s_start_ms) < DROPOUT_WINDOW_MS;
}

void scenario_mutate_mppt(uint32_t now_ms, mppt_report_t *report)
{
    if (s_active != SCENARIO_MPPT_BROWNOUT || report == NULL) {
        return;
    }
    if ((now_ms - s_start_ms) >= BROWNOUT_WINDOW_MS) {
        return;
    }
    report->string_current_dA[0] = 0;
    report->string_current_dA[1] = 0;
    report->string_voltage_V[0]  = 0;
    report->string_voltage_V[1]  = 0;
    report->tracking             = false;
    report->fault                = true;
}

uint32_t scenario_publish_period_ms(node_id_t id, uint32_t normal_period_ms, uint32_t now_ms)
{
    if (s_active != SCENARIO_DRIVER_BABBLE || id != NODE_DRIVER) {
        return normal_period_ms;
    }
    if ((now_ms - s_start_ms) >= BABBLE_WINDOW_MS) {
        return normal_period_ms;
    }
    uint32_t fast = normal_period_ms / BABBLE_PERIOD_DIVISOR;
    return fast > 0 ? fast : 1;
}
