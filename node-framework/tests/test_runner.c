/* Unity runner: resets every module's static state before each test so
 * test order never matters, then runs every suite. */
#include "unity.h"

#include "can_iface.h"
#include "faults.h"
#include "vehicle_state.h"

void setUp(void)
{
    can_bus_init();
    vehicle_state_init();
    faults_init();
}

void tearDown(void)
{
}

/* test_faults.c */
void test_fault_latches_immediately_on_raw_fault(void);
void test_fault_stays_latched_through_single_clean_reading(void);
void test_fault_clears_after_debounce_streak(void);
void test_fault_reoccurring_mid_streak_resets_the_clear_countdown(void);
void test_fault_level_mapping_matches_claude_md_precedence(void);

/* test_arbitrator.c */
void test_precedence_is_fixed_total_order(void);
void test_dead_worker_contributes_its_fault_level_even_without_a_latch(void);
void test_requires_safe_only_for_bms_critical_or_motor(void);
void test_requires_safe_when_bms_or_motor_worker_is_dead(void);
void test_motor_command_cuts_torque_in_safe_mode(void);
void test_motor_command_cuts_torque_on_motor_fault(void);
void test_motor_command_passes_through_driver_throttle_when_healthy(void);
void test_motor_command_zero_on_brake_or_driver_fault(void);
void test_mppt_command_disables_tracking_in_safe_or_at_mppt_fault(void);

/* test_can_sim.c */
void test_recv_before_any_send_times_out(void);
void test_send_then_recv_round_trips_the_frame(void);
void test_report_and_cmd_ids_for_the_same_node_are_independent_mailboxes(void);
void test_send_overwrites_the_previous_frame_for_that_id(void);
void test_unknown_arbitration_id_is_rejected(void);

/* test_scheduler.c */
void test_worker_is_not_dead_before_three_misses(void);
void test_three_consecutive_misses_marks_worker_dead(void);
void test_a_report_between_misses_resets_the_streak(void);
void test_dead_bms_forces_vehicle_into_safe(void);
void test_dead_mppt_does_not_force_safe(void);
void test_healthy_run_keeps_vehicle_in_run_mode_with_no_fault(void);

int main(void)
{
    UNITY_BEGIN();

    RUN_TEST(test_fault_latches_immediately_on_raw_fault);
    RUN_TEST(test_fault_stays_latched_through_single_clean_reading);
    RUN_TEST(test_fault_clears_after_debounce_streak);
    RUN_TEST(test_fault_reoccurring_mid_streak_resets_the_clear_countdown);
    RUN_TEST(test_fault_level_mapping_matches_claude_md_precedence);

    RUN_TEST(test_precedence_is_fixed_total_order);
    RUN_TEST(test_dead_worker_contributes_its_fault_level_even_without_a_latch);
    RUN_TEST(test_requires_safe_only_for_bms_critical_or_motor);
    RUN_TEST(test_requires_safe_when_bms_or_motor_worker_is_dead);
    RUN_TEST(test_motor_command_cuts_torque_in_safe_mode);
    RUN_TEST(test_motor_command_cuts_torque_on_motor_fault);
    RUN_TEST(test_motor_command_passes_through_driver_throttle_when_healthy);
    RUN_TEST(test_motor_command_zero_on_brake_or_driver_fault);
    RUN_TEST(test_mppt_command_disables_tracking_in_safe_or_at_mppt_fault);

    RUN_TEST(test_recv_before_any_send_times_out);
    RUN_TEST(test_send_then_recv_round_trips_the_frame);
    RUN_TEST(test_report_and_cmd_ids_for_the_same_node_are_independent_mailboxes);
    RUN_TEST(test_send_overwrites_the_previous_frame_for_that_id);
    RUN_TEST(test_unknown_arbitration_id_is_rejected);

    RUN_TEST(test_worker_is_not_dead_before_three_misses);
    RUN_TEST(test_three_consecutive_misses_marks_worker_dead);
    RUN_TEST(test_a_report_between_misses_resets_the_streak);
    RUN_TEST(test_dead_bms_forces_vehicle_into_safe);
    RUN_TEST(test_dead_mppt_does_not_force_safe);
    RUN_TEST(test_healthy_run_keeps_vehicle_in_run_mode_with_no_fault);

    return UNITY_END();
}
