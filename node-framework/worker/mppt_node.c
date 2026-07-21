/* Manager-side shim for the MPPT worker: bus in, bus out, nothing else. */
#include <string.h>

#include "can_iface.h"
#include "worker.h"

static uint32_t s_apply_seq = 0;

static node_err_t mppt_init(void)
{
    return NODE_OK;
}

static node_err_t mppt_poll(node_report_t *out)
{
    can_frame_t frame;
    node_err_t  err = can_recv(CAN_ID_REPORT(NODE_MPPT), &frame);
    if (err != NODE_OK) {
        return err;
    }

    out->id  = NODE_MPPT;
    out->seq = frame.seq;
    memcpy(&out->data.mppt, frame.payload, sizeof(out->data.mppt));
    return NODE_OK;
}

static node_err_t mppt_apply(const node_cmd_t *cmd)
{
    if (cmd == NULL || cmd->id != NODE_MPPT) {
        return NODE_ERR_INVALID;
    }

    can_frame_t frame = {0};
    frame.can_id       = CAN_ID_CMD(NODE_MPPT);
    frame.seq          = ++s_apply_seq;
    frame.dlc          = (uint8_t)sizeof(cmd->data.mppt);
    memcpy(frame.payload, &cmd->data.mppt, sizeof(cmd->data.mppt));
    return can_send(&frame);
}

static void mppt_on_timeout(void)
{
    /* No-op: see bms_node.c for why. */
}

const worker_node_t mppt_node = {
    .id          = NODE_MPPT,
    .period_ms   = 100,
    .init        = mppt_init,
    .poll        = mppt_poll,
    .apply       = mppt_apply,
    .on_timeout  = mppt_on_timeout,
};
