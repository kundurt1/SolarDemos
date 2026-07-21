/* Manager-side shim for the BMS worker: bus in, bus out, nothing else. */
#include <string.h>

#include "can_iface.h"
#include "worker.h"

static uint32_t s_apply_seq = 0;

static node_err_t bms_init(void)
{
    return NODE_OK;
}

static node_err_t bms_poll(node_report_t *out)
{
    can_frame_t frame;
    node_err_t  err = can_recv(CAN_ID_REPORT(NODE_BMS), &frame);
    if (err != NODE_OK) {
        return err;
    }

    out->id  = NODE_BMS;
    out->seq = frame.seq;
    memcpy(&out->data.bms, frame.payload, sizeof(out->data.bms));
    return NODE_OK;
}

static node_err_t bms_apply(const node_cmd_t *cmd)
{
    if (cmd == NULL || cmd->id != NODE_BMS) {
        return NODE_ERR_INVALID;
    }

    can_frame_t frame = {0};
    frame.can_id       = CAN_ID_CMD(NODE_BMS);
    frame.seq          = ++s_apply_seq;
    frame.dlc          = (uint8_t)sizeof(cmd->data.bms);
    memcpy(frame.payload, &cmd->data.bms, sizeof(cmd->data.bms));
    return can_send(&frame);
}

static void bms_on_timeout(void)
{
    /* No-op: the scheduler already tracks the miss streak and DEAD state.
     * A real worker-side handler would live in the (private) firmware. */
}

const worker_node_t bms_node = {
    .id          = NODE_BMS,
    .period_ms   = 50,
    .init        = bms_init,
    .poll        = bms_poll,
    .apply       = bms_apply,
    .on_timeout  = bms_on_timeout,
};
