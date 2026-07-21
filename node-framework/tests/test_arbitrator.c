/* Fault precedence total order + command arbitration. */
#include <string.h>

#include "unity.h"

#include "arbitrator.h"

void test_precedence_is_fixed_total_order(void)
{
    bool latched[NODE_COUNT] = {0};
    bool dead[NODE_COUNT]    = {0};

    latched[NODE_DRIVER] = true;
    latched[NODE_MPPT]   = true;
    latched[NODE_MOTOR]  = true;
    latched[NODE_BMS]    = true;
    TEST_ASSERT_EQUAL(FAULT_BMS_CRITICAL, arbitrator_resolve_fault(latched, dead));

    latched[NODE_BMS] = false;
    TEST_ASSERT_EQUAL(FAULT_MOTOR, arbitrator_resolve_fault(latched, dead));

    latched[NODE_MOTOR] = false;
    TEST_ASSERT_EQUAL(FAULT_MPPT, arbitrator_resolve_fault(latched, dead));

    latched[NODE_MPPT] = false;
    TEST_ASSERT_EQUAL(FAULT_DRIVER, arbitrator_resolve_fault(latched, dead));

    latched[NODE_DRIVER] = false;
    TEST_ASSERT_EQUAL(FAULT_NONE, arbitrator_resolve_fault(latched, dead));
}

void test_dead_worker_contributes_its_fault_level_even_without_a_latch(void)
{
    bool latched[NODE_COUNT] = {0};
    bool dead[NODE_COUNT]    = {0};
    dead[NODE_MOTOR]         = true;

    TEST_ASSERT_EQUAL(FAULT_MOTOR, arbitrator_resolve_fault(latched, dead));
}

void test_requires_safe_only_for_bms_critical_or_motor(void)
{
    bool dead[NODE_COUNT] = {0};
    TEST_ASSERT_FALSE(arbitrator_requires_safe(FAULT_NONE, dead));
    TEST_ASSERT_FALSE(arbitrator_requires_safe(FAULT_DRIVER, dead));
    TEST_ASSERT_FALSE(arbitrator_requires_safe(FAULT_MPPT, dead));
    TEST_ASSERT_TRUE(arbitrator_requires_safe(FAULT_MOTOR, dead));
    TEST_ASSERT_TRUE(arbitrator_requires_safe(FAULT_BMS_CRITICAL, dead));
}

void test_requires_safe_when_bms_or_motor_worker_is_dead(void)
{
    bool dead[NODE_COUNT] = {0};
    dead[NODE_BMS]        = true;
    TEST_ASSERT_TRUE(arbitrator_requires_safe(FAULT_NONE, dead));

    memset(dead, 0, sizeof(dead));
    dead[NODE_MOTOR] = true;
    TEST_ASSERT_TRUE(arbitrator_requires_safe(FAULT_NONE, dead));

    memset(dead, 0, sizeof(dead));
    dead[NODE_MPPT] = true;
    TEST_ASSERT_FALSE(arbitrator_requires_safe(FAULT_NONE, dead));
}

void test_motor_command_cuts_torque_in_safe_mode(void)
{
    vehicle_state_t state = {0};
    state.mode             = VEHICLE_SAFE;
    state.driver.throttle_pct = 80;

    motor_cmd_t cmd;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_motor_cmd(&state, &cmd));
    TEST_ASSERT_EQUAL(0, cmd.torque_setpoint_pct);
}

void test_motor_command_cuts_torque_on_motor_fault(void)
{
    vehicle_state_t state = {0};
    state.mode              = VEHICLE_RUN;
    state.active_fault      = FAULT_MOTOR;
    state.driver.throttle_pct = 50;

    motor_cmd_t cmd;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_motor_cmd(&state, &cmd));
    TEST_ASSERT_EQUAL(0, cmd.torque_setpoint_pct);
}

void test_motor_command_passes_through_driver_throttle_when_healthy(void)
{
    vehicle_state_t state = {0};
    state.mode              = VEHICLE_RUN;
    state.active_fault      = FAULT_NONE;
    state.driver.throttle_pct = 42;

    motor_cmd_t cmd;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_motor_cmd(&state, &cmd));
    TEST_ASSERT_EQUAL(42, cmd.torque_setpoint_pct);
}

void test_motor_command_zero_on_brake_or_driver_fault(void)
{
    vehicle_state_t state = {0};
    state.mode              = VEHICLE_RUN;
    state.driver.throttle_pct = 42;
    state.driver.brake_pressed = true;

    motor_cmd_t cmd;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_motor_cmd(&state, &cmd));
    TEST_ASSERT_EQUAL(0, cmd.torque_setpoint_pct);
}

void test_mppt_command_disables_tracking_in_safe_or_at_mppt_fault(void)
{
    vehicle_state_t state = {0};
    mppt_cmd_t       cmd;

    state.mode = VEHICLE_SAFE;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_mppt_cmd(&state, &cmd));
    TEST_ASSERT_TRUE(cmd.disable_tracking);

    state.mode         = VEHICLE_RUN;
    state.active_fault = FAULT_MPPT;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_mppt_cmd(&state, &cmd));
    TEST_ASSERT_TRUE(cmd.disable_tracking);

    state.active_fault = FAULT_DRIVER;
    TEST_ASSERT_EQUAL(NODE_OK, arbitrator_compute_mppt_cmd(&state, &cmd));
    TEST_ASSERT_FALSE(cmd.disable_tracking);
}
