/* Manager-side shim for the driver-controls worker: bus in, bus out, nothing else. */
#include <string.h>

#include "can_iface.h"
#include "worker.h"

static uint32_t s_apply_seq = 0;

static node_err_t driver_init(void)
{
    return NODE_OK;
}

static node_err_t driver_poll(node_report_t *out)
{
    can_frame_t frame;
    node_err_t  err = can_recv(CAN_ID_REPORT(NODE_DRIVER), &frame);
    if (err != NODE_OK) {
        return err;
    }

    out->id  = NODE_DRIVER;
    out->seq = frame.seq;
    memcpy(&out->data.driver, frame.payload, sizeof(out->data.driver));
    return NODE_OK;
}

static node_err_t driver_apply(const node_cmd_t *cmd)
{
    if (cmd == NULL || cmd->id != NODE_DRIVER) {
        return NODE_ERR_INVALID;
    }

    can_frame_t frame = {0};
    frame.can_id       = CAN_ID_CMD(NODE_DRIVER);
    frame.seq          = ++s_apply_seq;
    frame.dlc          = (uint8_t)sizeof(cmd->data.driver);
    memcpy(frame.payload, &cmd->data.driver, sizeof(cmd->data.driver));
    return can_send(&frame);
}

static void driver_on_timeout(void)
{
    /* No-op: see bms_node.c for why. */
}

const worker_node_t driver_node = {
    .id          = NODE_DRIVER,
    .period_ms   = 20,
    .init        = driver_init,
    .poll        = driver_poll,
    .apply       = driver_apply,
    .on_timeout  = driver_on_timeout,
};
