/* Manager-side shim for the motor worker: bus in, bus out, nothing else. */
#include <string.h>

#include "can_iface.h"
#include "worker.h"

static uint32_t s_apply_seq = 0;

static node_err_t motor_init(void)
{
    return NODE_OK;
}

static node_err_t motor_poll(node_report_t *out)
{
    can_frame_t frame;
    node_err_t  err = can_recv(CAN_ID_REPORT(NODE_MOTOR), &frame);
    if (err != NODE_OK) {
        return err;
    }

    out->id  = NODE_MOTOR;
    out->seq = frame.seq;
    memcpy(&out->data.motor, frame.payload, sizeof(out->data.motor));
    return NODE_OK;
}

static node_err_t motor_apply(const node_cmd_t *cmd)
{
    if (cmd == NULL || cmd->id != NODE_MOTOR) {
        return NODE_ERR_INVALID;
    }

    can_frame_t frame = {0};
    frame.can_id       = CAN_ID_CMD(NODE_MOTOR);
    frame.seq          = ++s_apply_seq;
    frame.dlc          = (uint8_t)sizeof(cmd->data.motor);
    memcpy(frame.payload, &cmd->data.motor, sizeof(cmd->data.motor));
    return can_send(&frame);
}

static void motor_on_timeout(void)
{
    /* No-op: see bms_node.c for why. */
}

const worker_node_t motor_node = {
    .id          = NODE_MOTOR,
    .period_ms   = 20,
    .init        = motor_init,
    .poll        = motor_poll,
    .apply       = motor_apply,
    .on_timeout  = motor_on_timeout,
};
