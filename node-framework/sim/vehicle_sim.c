/* Plausible-telemetry generator + host entry point: main() parses args,
 * bootstraps the framework, and starts the FreeRTOS scheduler. The
 * per-worker publish_*() functions model "what the real hardware would be
 * sending" — this is the only file allowed to know what realistic BMS/MPPT/
 * motor/driver values look like. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "FreeRTOS.h"
#include "task.h"

#include "arbitrator.h"
#include "can_iface.h"
#include "faults.h"
#include "queues.h"
#include "scenarios.h"
#include "scheduler.h"
#include "tasks.h"
#include "vehicle_sim.h"
#include "vehicle_state.h"
#include "worker.h"

static uint32_t s_seq[NODE_COUNT];

/* Small deterministic pseudo-noise so a run is reproducible without
 * pulling in libm or seeding concerns across platforms. */
static int noise(uint32_t now_ms, int amplitude)
{
    if (amplitude <= 0) {
        return 0;
    }
    return (int)((now_ms / 37) % (uint32_t)(2 * amplitude + 1)) - amplitude;
}

static void send_report(node_id_t id, const void *payload, size_t len)
{
    can_frame_t frame = {0};
    frame.can_id       = CAN_ID_REPORT(id);
    frame.seq          = ++s_seq[id];
    frame.dlc          = (uint8_t)len;
    memcpy(frame.payload, payload, len);
    can_send(&frame);
}

static uint32_t s_next_due_ms[NODE_COUNT];

static void publish_bms(uint32_t now_ms)
{
    if (scenario_should_skip_publish(NODE_BMS, now_ms)) {
        return;
    }
    bms_report_t r = {
        .pack_millivolts     = (uint16_t)(12000 + noise(now_ms, 20)), /* ~120.0V, in 10mV units */
        .pack_temp_dC        = (int16_t)(250 + noise(now_ms, 15)),    /* ~25.0C */
        .min_cell_millivolts = (uint16_t)(3700 + noise(now_ms, 10)),
        .contactor_closed    = true,
        .critical_fault      = false,
    };
    send_report(NODE_BMS, &r, sizeof(r));
}

static void publish_mppt(uint32_t now_ms)
{
    mppt_report_t r = {
        .string_current_dA = {(uint8_t)(50 + noise(now_ms, 8)), (uint8_t)(48 + noise(now_ms, 8))},
        .string_voltage_V  = {(uint8_t)(80 + noise(now_ms, 5)), (uint8_t)(79 + noise(now_ms, 5))},
        .tracking          = true,
        .fault             = false,
    };
    scenario_mutate_mppt(now_ms, &r);
    send_report(NODE_MPPT, &r, sizeof(r));
}

static void publish_motor(uint32_t now_ms)
{
    /* Follows the last-known driver throttle for a plausible correlation
     * between pedal input and motor RPM — a nicety, not a contract. */
    vehicle_state_t vs;
    int16_t          throttle = 0;
    if (vehicle_state_read(&vs) == NODE_OK) {
        throttle = vs.driver.throttle_pct;
    }
    motor_report_t r = {
        .rpm               = (int16_t)(throttle * 30 + noise(now_ms, 25)),
        .controller_temp_dC = (uint16_t)(400 + noise(now_ms, 20)),
        .fault             = false,
    };
    send_report(NODE_MOTOR, &r, sizeof(r));
}

static void publish_driver(uint32_t now_ms)
{
    /* Triangular throttle wave 0..60%, ~4s period, integer-only. */
    uint32_t phase  = now_ms % 4000;
    int16_t  ramp   = (int16_t)((phase < 2000) ? (phase / 33) : ((4000 - phase) / 33));
    driver_report_t r = {
        .throttle_pct  = (int8_t)ramp,
        .brake_pressed = false,
        .mode_switch   = 0,
        .fault         = false,
    };
    send_report(NODE_DRIVER, &r, sizeof(r));
}

void vehicle_sim_task_init(uint32_t now_ms)
{
    size_t                       count = 0;
    const worker_node_t *const *workers = worker_registry_all(&count);
    for (size_t i = 0; i < count; i++) {
        s_next_due_ms[workers[i]->id] = now_ms;
    }
}

/* Called every SIM_TICK_MS by the telemetry task (rtos/tasks.c). Publishes
 * each worker's report once its own period has elapsed, honoring any
 * active fault-injection scenario's period override. */
void vehicle_sim_publish_tick(uint32_t now_ms)
{
    if (now_ms >= s_next_due_ms[NODE_BMS]) {
        publish_bms(now_ms);
        s_next_due_ms[NODE_BMS] += bms_node.period_ms;
    }
    if (now_ms >= s_next_due_ms[NODE_MPPT]) {
        publish_mppt(now_ms);
        s_next_due_ms[NODE_MPPT] += mppt_node.period_ms;
    }
    if (now_ms >= s_next_due_ms[NODE_MOTOR]) {
        publish_motor(now_ms);
        s_next_due_ms[NODE_MOTOR] += motor_node.period_ms;
    }
    if (now_ms >= s_next_due_ms[NODE_DRIVER]) {
        publish_driver(now_ms);
        uint32_t period = scenario_publish_period_ms(NODE_DRIVER, driver_node.period_ms, now_ms);
        s_next_due_ms[NODE_DRIVER] += period;
    }
}

#define STATUS_LOG_PERIOD_MS 2000

void vehicle_sim_maybe_log(uint32_t now_ms)
{
    static uint32_t next_log_ms = 0;
    if (now_ms < next_log_ms) {
        return;
    }
    next_log_ms = now_ms + STATUS_LOG_PERIOD_MS;

    vehicle_state_t vs;
    if (vehicle_state_read(&vs) != NODE_OK) {
        return;
    }
    printf("[t=%6ums] cycle=%-6u mode=%-4s fault=%d worst=%3ums misses=%u "
           "dead(bms,mppt,motor,driver)=%d,%d,%d,%d\n",
           (unsigned)now_ms, (unsigned)vs.cycle_count,
           vs.mode == VEHICLE_SAFE ? "SAFE" : "RUN", (int)vs.active_fault,
           (unsigned)scheduler_worst_cycle_ms(), (unsigned)scheduler_deadline_miss_count(),
           vs.worker_dead[NODE_BMS], vs.worker_dead[NODE_MPPT], vs.worker_dead[NODE_MOTOR],
           vs.worker_dead[NODE_DRIVER]);
}

static void print_usage(const char *argv0)
{
    fprintf(stderr,
            "usage: %s [--duration SECONDS] [--scenario NAME]\n"
            "  scenarios: none, bms-dropout, mppt-brownout, driver-babble\n",
            argv0);
}

int main(int argc, char **argv)
{
    uint32_t      duration_s = 60;
    scenario_id_t scenario   = SCENARIO_NONE;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--duration") == 0 && i + 1 < argc) {
            duration_s = (uint32_t)strtoul(argv[++i], NULL, 10);
        } else if (strcmp(argv[i], "--scenario") == 0 && i + 1 < argc) {
            if (!scenario_parse(argv[++i], &scenario)) {
                fprintf(stderr, "unknown scenario: %s\n", argv[i]);
                print_usage(argv[0]);
                return 2;
            }
        } else {
            print_usage(argv[0]);
            return 2;
        }
    }

    if (can_bus_init() != NODE_OK || vehicle_state_init() != NODE_OK ||
        queues_init() != NODE_OK) {
        fprintf(stderr, "framework init failed\n");
        return 1;
    }
    faults_init();

    size_t                       count   = 0;
    const worker_node_t *const *workers = worker_registry_all(&count);
    for (size_t i = 0; i < count; i++) {
        workers[i]->init();
    }

    if (scheduler_init(workers, count, 0) != NODE_OK) {
        fprintf(stderr, "scheduler init failed\n");
        return 1;
    }

    vehicle_sim_task_init(0);
    if (scenario != SCENARIO_NONE) {
        scenario_select(scenario, 0);
        printf("scenario armed: %s\n", scenario_name(scenario));
    }

    printf("starting %us run (scheduler period tracked in rtos/tasks.c)...\n",
           (unsigned)duration_s);
    rtos_tasks_create(duration_s * 1000u);

    /* Control returns here once the manager task calls vTaskEndScheduler()
     * after `duration_s` seconds of simulated time. */
    vehicle_state_t final_state;
    if (vehicle_state_read(&final_state) == NODE_OK) {
        printf("\n--- run summary ---\n");
        printf("cycles run:          %u\n", (unsigned)final_state.cycle_count);
        printf("worst cycle time:    %u ms\n", (unsigned)scheduler_worst_cycle_ms());
        printf("deadline misses:     %u\n", (unsigned)scheduler_deadline_miss_count());
        printf("final vehicle mode:  %s\n",
               final_state.mode == VEHICLE_SAFE ? "SAFE" : "RUN");
        printf("final active fault:  %d\n", (int)final_state.active_fault);
        for (int i = 0; i < NODE_COUNT; i++) {
            printf("  worker %d dead: %s\n", i, final_state.worker_dead[i] ? "yes" : "no");
        }
    }

    return 0;
}
