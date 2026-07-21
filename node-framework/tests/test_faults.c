/* Fault latch + debounced clear behavior. */
#include "unity.h"

#include "faults.h"

void test_fault_latches_immediately_on_raw_fault(void)
{
    TEST_ASSERT_FALSE(faults_is_latched(NODE_BMS));
    TEST_ASSERT_TRUE(faults_update(NODE_BMS, true));
    TEST_ASSERT_TRUE(faults_is_latched(NODE_BMS));
}

void test_fault_stays_latched_through_single_clean_reading(void)
{
    faults_update(NODE_MOTOR, true);
    TEST_ASSERT_TRUE(faults_update(NODE_MOTOR, false));
    TEST_ASSERT_TRUE(faults_is_latched(NODE_MOTOR));
}

void test_fault_clears_after_debounce_streak(void)
{
    faults_update(NODE_MPPT, true);
    TEST_ASSERT_TRUE(faults_is_latched(NODE_MPPT));

    for (int i = 0; i < FAULT_CLEAR_STREAK - 1; i++) {
        faults_update(NODE_MPPT, false);
        TEST_ASSERT_TRUE_MESSAGE(faults_is_latched(NODE_MPPT),
                                  "should still be latched before the streak completes");
    }
    faults_update(NODE_MPPT, false);
    TEST_ASSERT_FALSE(faults_is_latched(NODE_MPPT));
}

void test_fault_reoccurring_mid_streak_resets_the_clear_countdown(void)
{
    faults_update(NODE_DRIVER, true);
    faults_update(NODE_DRIVER, false);
    faults_update(NODE_DRIVER, false);
    /* Fault fires again before the streak completed. */
    faults_update(NODE_DRIVER, true);
    TEST_ASSERT_TRUE(faults_is_latched(NODE_DRIVER));

    for (int i = 0; i < FAULT_CLEAR_STREAK - 1; i++) {
        faults_update(NODE_DRIVER, false);
    }
    TEST_ASSERT_TRUE_MESSAGE(faults_is_latched(NODE_DRIVER),
                              "the reset countdown should not have completed yet");
}

void test_fault_level_mapping_matches_claude_md_precedence(void)
{
    TEST_ASSERT_TRUE(faults_level_for_node(NODE_BMS) > faults_level_for_node(NODE_MOTOR));
    TEST_ASSERT_TRUE(faults_level_for_node(NODE_MOTOR) > faults_level_for_node(NODE_MPPT));
    TEST_ASSERT_TRUE(faults_level_for_node(NODE_MPPT) > faults_level_for_node(NODE_DRIVER));
    TEST_ASSERT_TRUE(faults_level_for_node(NODE_DRIVER) > FAULT_NONE);
}
