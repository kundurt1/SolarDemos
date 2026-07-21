/* In-process CAN bus: loopback integrity, latest-value overwrite, unknown ids. */
#include "unity.h"

#include "can_iface.h"

void test_recv_before_any_send_times_out(void)
{
    can_frame_t out;
    TEST_ASSERT_EQUAL(NODE_ERR_TIMEOUT, can_recv(CAN_ID_REPORT(NODE_BMS), &out));
}

void test_send_then_recv_round_trips_the_frame(void)
{
    can_frame_t in = {0};
    in.can_id       = CAN_ID_REPORT(NODE_MOTOR);
    in.seq          = 7;
    in.dlc          = 3;
    in.payload[0]   = 0xAA;
    in.payload[1]   = 0xBB;
    in.payload[2]   = 0xCC;

    TEST_ASSERT_EQUAL(NODE_OK, can_send(&in));

    can_frame_t out;
    TEST_ASSERT_EQUAL(NODE_OK, can_recv(CAN_ID_REPORT(NODE_MOTOR), &out));
    TEST_ASSERT_EQUAL_UINT32(in.seq, out.seq);
    TEST_ASSERT_EQUAL_UINT8(in.dlc, out.dlc);
    TEST_ASSERT_EQUAL_UINT8_ARRAY(in.payload, out.payload, in.dlc);
}

void test_report_and_cmd_ids_for_the_same_node_are_independent_mailboxes(void)
{
    can_frame_t report = {0};
    report.can_id       = CAN_ID_REPORT(NODE_DRIVER);
    report.seq          = 1;

    can_frame_t cmd = {0};
    cmd.can_id       = CAN_ID_CMD(NODE_DRIVER);
    cmd.seq          = 2;

    TEST_ASSERT_EQUAL(NODE_OK, can_send(&report));
    TEST_ASSERT_EQUAL(NODE_OK, can_send(&cmd));

    can_frame_t out;
    TEST_ASSERT_EQUAL(NODE_OK, can_recv(CAN_ID_REPORT(NODE_DRIVER), &out));
    TEST_ASSERT_EQUAL_UINT32(1, out.seq);
    TEST_ASSERT_EQUAL(NODE_OK, can_recv(CAN_ID_CMD(NODE_DRIVER), &out));
    TEST_ASSERT_EQUAL_UINT32(2, out.seq);
}

void test_send_overwrites_the_previous_frame_for_that_id(void)
{
    can_frame_t first = {0};
    first.can_id        = CAN_ID_REPORT(NODE_BMS);
    first.seq           = 1;

    can_frame_t second = {0};
    second.can_id        = CAN_ID_REPORT(NODE_BMS);
    second.seq           = 2;

    can_send(&first);
    can_send(&second);

    can_frame_t out;
    TEST_ASSERT_EQUAL(NODE_OK, can_recv(CAN_ID_REPORT(NODE_BMS), &out));
    TEST_ASSERT_EQUAL_UINT32(2, out.seq);
}

void test_unknown_arbitration_id_is_rejected(void)
{
    can_frame_t frame = {0};
    frame.can_id        = 0xDEADBEEF;
    TEST_ASSERT_EQUAL(NODE_ERR_INVALID, can_send(&frame));

    can_frame_t out;
    TEST_ASSERT_EQUAL(NODE_ERR_INVALID, can_recv(0xDEADBEEF, &out));
}
