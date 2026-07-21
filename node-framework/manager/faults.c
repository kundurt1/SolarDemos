/* Per-worker fault latch + debounced clear. */
#include "faults.h"

typedef struct {
    bool     latched;
    uint32_t clean_streak;
} fault_latch_t;

static fault_latch_t s_latch[NODE_COUNT];

void faults_init(void)
{
    for (int i = 0; i < NODE_COUNT; i++) {
        s_latch[i].latched      = false;
        s_latch[i].clean_streak = 0;
    }
}

bool faults_update(node_id_t id, bool raw_fault)
{
    if ((int)id < 0 || id >= NODE_COUNT) {
        return false;
    }
    fault_latch_t *l = &s_latch[id];

    if (raw_fault) {
        l->latched      = true;
        l->clean_streak = 0;
        return true;
    }

    if (l->latched) {
        l->clean_streak++;
        if (l->clean_streak >= FAULT_CLEAR_STREAK) {
            l->latched      = false;
            l->clean_streak = 0;
        }
    }
    return l->latched;
}

bool faults_is_latched(node_id_t id)
{
    if ((int)id < 0 || id >= NODE_COUNT) {
        return false;
    }
    return s_latch[id].latched;
}

fault_level_t faults_level_for_node(node_id_t id)
{
    switch (id) {
        case NODE_BMS:
            return FAULT_BMS_CRITICAL;
        case NODE_MOTOR:
            return FAULT_MOTOR;
        case NODE_MPPT:
            return FAULT_MPPT;
        case NODE_DRIVER:
            return FAULT_DRIVER;
        default:
            return FAULT_NONE;
    }
}
