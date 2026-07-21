/* Manager cycle orchestration: poll due workers, track deadlines/DEAD
 * state, latch faults, resolve + arbitrate, apply, publish. No FreeRTOS
 * dependency here on purpose — this file is host-testable without an OS. */
#include "scheduler.h"

#include <string.h>

#include "arbitrator.h"
#include "faults.h"
#include "vehicle_state.h"

typedef struct {
    uint32_t next_due_ms;
    uint32_t last_seq_seen;
    bool     has_report;
    uint32_t miss_streak;
    bool     dead;
} worker_track_t;

static const worker_node_t *const *s_workers;
static size_t                       s_worker_count;
static worker_track_t               s_track[NODE_COUNT];
static vehicle_state_t              s_last_known; /* last-known-good per-worker fields */

static uint32_t s_worst_cycle_ms      = 0;
static uint32_t s_deadline_miss_count = 0;

node_err_t scheduler_init(const worker_node_t *const *workers, size_t count, uint32_t now_ms)
{
    if (workers == NULL || count != NODE_COUNT) {
        return NODE_ERR_INVALID;
    }
    s_workers      = workers;
    s_worker_count = count;

    memset(s_track, 0, sizeof(s_track));
    memset(&s_last_known, 0, sizeof(s_last_known));
    s_worst_cycle_ms      = 0;
    s_deadline_miss_count = 0;

    for (size_t i = 0; i < count; i++) {
        s_track[i].next_due_ms = now_ms + workers[i]->period_ms;
    }
    return NODE_OK;
}

/* Copies one worker's report payload into the aggregated snapshot's
 * matching field. The manager doesn't interpret payloads — it just routes
 * them; that routing is the one place that knows the union tag. */
static void apply_report_to_state(node_id_t id, const node_report_t *rpt, bool *raw_fault)
{
    switch (id) {
        case NODE_BMS:
            s_last_known.bms = rpt->data.bms;
            *raw_fault       = rpt->data.bms.critical_fault;
            break;
        case NODE_MPPT:
            s_last_known.mppt = rpt->data.mppt;
            *raw_fault        = rpt->data.mppt.fault;
            break;
        case NODE_MOTOR:
            s_last_known.motor = rpt->data.motor;
            *raw_fault         = rpt->data.motor.fault;
            break;
        case NODE_DRIVER:
            s_last_known.driver = rpt->data.driver;
            *raw_fault          = rpt->data.driver.fault;
            break;
        default:
            *raw_fault = false;
            break;
    }
}

node_err_t scheduler_run_cycle(uint32_t now_ms)
{
    if (s_workers == NULL) {
        return NODE_ERR_INVALID;
    }

    bool latched[NODE_COUNT];
    bool dead[NODE_COUNT];

    for (size_t i = 0; i < s_worker_count; i++) {
        node_id_t       id = s_workers[i]->id;
        worker_track_t *t  = &s_track[id];

        if (now_ms >= t->next_due_ms) {
            node_report_t rpt;
            node_err_t    err   = s_workers[i]->poll(&rpt);
            bool          fresh = (err == NODE_OK) &&
                          (!t->has_report || rpt.seq != t->last_seq_seen);

            if (fresh) {
                t->miss_streak   = 0;
                t->has_report    = true;
                t->last_seq_seen = rpt.seq;

                bool raw_fault = false;
                apply_report_to_state(id, &rpt, &raw_fault);
                faults_update(id, raw_fault);
            } else {
                t->miss_streak++;
                if (s_workers[i]->on_timeout != NULL) {
                    s_workers[i]->on_timeout();
                }
                if (t->miss_streak >= SCHEDULER_MISS_LIMIT) {
                    t->dead = true;
                }
            }

            /* Fixed-period schedule, not "now + period", so a late cycle
             * doesn't push every future deadline back by the same slip. */
            t->next_due_ms += s_workers[i]->period_ms;
        }

        latched[id] = faults_is_latched(id);
        dead[id]    = t->dead;
    }

    memcpy(s_last_known.worker_dead, dead, sizeof(dead));
    s_last_known.active_fault = arbitrator_resolve_fault(latched, dead);
    s_last_known.mode = arbitrator_requires_safe(s_last_known.active_fault, dead)
                             ? VEHICLE_SAFE
                             : VEHICLE_RUN;
    s_last_known.cycle_count++;

    node_err_t err = vehicle_state_write(&s_last_known);
    if (err != NODE_OK) {
        return err;
    }

    /* Arbitrate + apply commands to the workers that take them. */
    for (size_t i = 0; i < s_worker_count; i++) {
        node_cmd_t cmd;
        cmd.id = s_workers[i]->id;

        switch (s_workers[i]->id) {
            case NODE_MOTOR: {
                motor_cmd_t mc;
                if (arbitrator_compute_motor_cmd(&s_last_known, &mc) == NODE_OK) {
                    cmd.data.motor = mc;
                    s_workers[i]->apply(&cmd);
                }
                break;
            }
            case NODE_MPPT: {
                mppt_cmd_t mc;
                if (arbitrator_compute_mppt_cmd(&s_last_known, &mc) == NODE_OK) {
                    cmd.data.mppt = mc;
                    s_workers[i]->apply(&cmd);
                }
                break;
            }
            case NODE_BMS: {
                bms_cmd_t bc = {.open_contactor = (s_last_known.mode == VEHICLE_SAFE)};
                cmd.data.bms = bc;
                s_workers[i]->apply(&cmd);
                break;
            }
            case NODE_DRIVER: {
                driver_cmd_t dc = {.fault_indicator_on =
                                        (s_last_known.active_fault != FAULT_NONE)};
                cmd.data.driver = dc;
                s_workers[i]->apply(&cmd);
                break;
            }
            default:
                break;
        }
    }

    return NODE_OK;
}

void scheduler_record_cycle_duration(uint32_t duration_ms, uint32_t budget_ms)
{
    if (duration_ms > s_worst_cycle_ms) {
        s_worst_cycle_ms = duration_ms;
    }
    if (duration_ms > budget_ms) {
        s_deadline_miss_count++;
    }
}

uint32_t scheduler_worst_cycle_ms(void)
{
    return s_worst_cycle_ms;
}

uint32_t scheduler_deadline_miss_count(void)
{
    return s_deadline_miss_count;
}

bool scheduler_worker_is_dead(node_id_t id)
{
    if ((int)id < 0 || id >= NODE_COUNT) {
        return false;
    }
    return s_track[id].dead;
}
