/* Scheduler: poll cadence, 3-miss DEAD detection, dead-worker -> SAFE. */
#include <string.h>

#include "unity.h"

#include "scheduler.h"
#include "vehicle_state.h"
#include "worker.h"

#define MOCK_PERIOD_MS 10

typedef struct {
    bool     should_report;
    uint32_t seq;
    bool     raw_fault;
} mock_ctrl_t;

static mock_ctrl_t s_mock[NODE_COUNT];

static node_err_t mock_init(void)
{
    return NODE_OK;
}

static node_err_t mock_poll_generic(node_id_t id, node_report_t *out)
{
    if (!s_mock[id].should_report) {
        return NODE_ERR_NOT_READY;
    }
    out->id  = id;
    out->seq = s_mock[id].seq;
    switch (id) {
        case NODE_BMS:
            out->data.bms.critical_fault = s_mock[id].raw_fault;
            break;
        case NODE_MPPT:
            out->data.mppt.fault = s_mock[id].raw_fault;
            break;
        case NODE_MOTOR:
            out->data.motor.fault = s_mock[id].raw_fault;
            break;
        case NODE_DRIVER:
            out->data.driver.fault = s_mock[id].raw_fault;
            break;
        default:
            break;
    }
    return NODE_OK;
}

static node_err_t mock_bms_poll(node_report_t *out)
{
    return mock_poll_generic(NODE_BMS, out);
}
static node_err_t mock_mppt_poll(node_report_t *out)
{
    return mock_poll_generic(NODE_MPPT, out);
}
static node_err_t mock_motor_poll(node_report_t *out)
{
    return mock_poll_generic(NODE_MOTOR, out);
}
static node_err_t mock_driver_poll(node_report_t *out)
{
    return mock_poll_generic(NODE_DRIVER, out);
}

static node_err_t mock_apply(const node_cmd_t *cmd)
{
    (void)cmd;
    return NODE_OK;
}
static void mock_on_timeout(void)
{
}

static const worker_node_t mock_bms = {
    .id = NODE_BMS, .period_ms = MOCK_PERIOD_MS, .init = mock_init,
    .poll = mock_bms_poll, .apply = mock_apply, .on_timeout = mock_on_timeout,
};
static const worker_node_t mock_mppt = {
    .id = NODE_MPPT, .period_ms = MOCK_PERIOD_MS, .init = mock_init,
    .poll = mock_mppt_poll, .apply = mock_apply, .on_timeout = mock_on_timeout,
};
static const worker_node_t mock_motor = {
    .id = NODE_MOTOR, .period_ms = MOCK_PERIOD_MS, .init = mock_init,
    .poll = mock_motor_poll, .apply = mock_apply, .on_timeout = mock_on_timeout,
};
static const worker_node_t mock_driver = {
    .id = NODE_DRIVER, .period_ms = MOCK_PERIOD_MS, .init = mock_init,
    .poll = mock_driver_poll, .apply = mock_apply, .on_timeout = mock_on_timeout,
};

static const worker_node_t *const s_mock_workers[] = {
    &mock_bms, &mock_mppt, &mock_motor, &mock_driver,
};

static void reset_mocks_all_reporting(void)
{
    for (int i = 0; i < NODE_COUNT; i++) {
        s_mock[i].should_report = true;
        s_mock[i].seq           = 1;
        s_mock[i].raw_fault     = false;
    }
}

/* Bumps every still-reporting mock's seq (so they read as fresh) except
 * `skip`, then runs one cycle — isolates the miss streak under test to a
 * single worker. */
static void run_cycle_isolating(node_id_t skip, uint32_t now_ms)
{
    for (int i = 0; i < NODE_COUNT; i++) {
        if ((node_id_t)i != skip && s_mock[i].should_report) {
            s_mock[i].seq++;
        }
    }
    scheduler_run_cycle(now_ms);
}

void test_worker_is_not_dead_before_three_misses(void)
{
    reset_mocks_all_reporting();
    scheduler_init(s_mock_workers, NODE_COUNT, 0);
    s_mock[NODE_BMS].should_report = false;

    run_cycle_isolating(NODE_BMS, MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_BMS, 2 * MOCK_PERIOD_MS);
    TEST_ASSERT_FALSE(scheduler_worker_is_dead(NODE_BMS));
}

void test_three_consecutive_misses_marks_worker_dead(void)
{
    reset_mocks_all_reporting();
    scheduler_init(s_mock_workers, NODE_COUNT, 0);
    s_mock[NODE_BMS].should_report = false;

    run_cycle_isolating(NODE_BMS, MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_BMS, 2 * MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_BMS, 3 * MOCK_PERIOD_MS);
    TEST_ASSERT_TRUE(scheduler_worker_is_dead(NODE_BMS));
}

void test_a_report_between_misses_resets_the_streak(void)
{
    reset_mocks_all_reporting();
    scheduler_init(s_mock_workers, NODE_COUNT, 0);

    s_mock[NODE_MOTOR].should_report = false;
    scheduler_run_cycle(MOCK_PERIOD_MS);
    scheduler_run_cycle(2 * MOCK_PERIOD_MS); /* 2 misses, not yet dead */

    s_mock[NODE_MOTOR].should_report = true;
    s_mock[NODE_MOTOR].seq           = 99;
    scheduler_run_cycle(3 * MOCK_PERIOD_MS); /* fresh report: streak resets */

    s_mock[NODE_MOTOR].should_report = false;
    scheduler_run_cycle(4 * MOCK_PERIOD_MS);
    scheduler_run_cycle(5 * MOCK_PERIOD_MS);
    TEST_ASSERT_FALSE_MESSAGE(scheduler_worker_is_dead(NODE_MOTOR),
                               "only 2 consecutive misses since the recovery");

    scheduler_run_cycle(6 * MOCK_PERIOD_MS);
    TEST_ASSERT_TRUE(scheduler_worker_is_dead(NODE_MOTOR));
}

void test_dead_bms_forces_vehicle_into_safe(void)
{
    reset_mocks_all_reporting();
    scheduler_init(s_mock_workers, NODE_COUNT, 0);
    s_mock[NODE_BMS].should_report = false;

    run_cycle_isolating(NODE_BMS, MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_BMS, 2 * MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_BMS, 3 * MOCK_PERIOD_MS);

    vehicle_state_t vs;
    TEST_ASSERT_EQUAL(NODE_OK, vehicle_state_read(&vs));
    TEST_ASSERT_EQUAL(VEHICLE_SAFE, vs.mode);
    TEST_ASSERT_TRUE(vs.worker_dead[NODE_BMS]);
}

void test_dead_mppt_does_not_force_safe(void)
{
    reset_mocks_all_reporting();
    scheduler_init(s_mock_workers, NODE_COUNT, 0);
    s_mock[NODE_MPPT].should_report = false;

    run_cycle_isolating(NODE_MPPT, MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_MPPT, 2 * MOCK_PERIOD_MS);
    run_cycle_isolating(NODE_MPPT, 3 * MOCK_PERIOD_MS);

    vehicle_state_t vs;
    TEST_ASSERT_EQUAL(NODE_OK, vehicle_state_read(&vs));
    TEST_ASSERT_EQUAL(VEHICLE_RUN, vs.mode);
    TEST_ASSERT_TRUE(vs.worker_dead[NODE_MPPT]);
}

void test_healthy_run_keeps_vehicle_in_run_mode_with_no_fault(void)
{
    reset_mocks_all_reporting();
    scheduler_init(s_mock_workers, NODE_COUNT, 0);

    for (uint32_t t = MOCK_PERIOD_MS; t <= 5 * MOCK_PERIOD_MS; t += MOCK_PERIOD_MS) {
        s_mock[NODE_BMS].seq++;
        s_mock[NODE_MPPT].seq++;
        s_mock[NODE_MOTOR].seq++;
        s_mock[NODE_DRIVER].seq++;
        scheduler_run_cycle(t);
    }

    vehicle_state_t vs;
    TEST_ASSERT_EQUAL(NODE_OK, vehicle_state_read(&vs));
    TEST_ASSERT_EQUAL(VEHICLE_RUN, vs.mode);
    TEST_ASSERT_EQUAL(FAULT_NONE, vs.active_fault);
    for (int i = 0; i < NODE_COUNT; i++) {
        TEST_ASSERT_FALSE(vs.worker_dead[i]);
    }
}
