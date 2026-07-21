/* In-process CAN bus for host builds: static latest-value mailboxes. */
#include "can_iface.h"

#include <string.h>

#include "FreeRTOS.h"
#include "queue.h"

/* Each mailbox holds exactly one frame — the most recent one sent for that
 * arbitration id — mirroring how periodic CAN telemetry is normally
 * consumed (you want the latest sample, not a backlog). xQueueOverwrite
 * gives us that without ever blocking a sender. */
#define MAILBOX_COUNT (2 * NODE_COUNT) /* NODE_COUNT reports + NODE_COUNT cmds */

static QueueHandle_t   s_mailbox[MAILBOX_COUNT];
static StaticQueue_t   s_mailbox_ctrl[MAILBOX_COUNT];
static uint8_t         s_mailbox_storage[MAILBOX_COUNT][sizeof(can_frame_t)];
static bool            s_bus_ready = false;

/* Maps an arbitration id to a mailbox slot, or -1 if unrecognized. */
static int mailbox_index_for(uint32_t can_id)
{
    if (can_id >= CAN_ID_REPORT(0) && can_id < CAN_ID_REPORT(0) + NODE_COUNT) {
        return (int)(can_id - CAN_ID_REPORT(0));
    }
    if (can_id >= CAN_ID_CMD(0) && can_id < CAN_ID_CMD(0) + NODE_COUNT) {
        return (int)(NODE_COUNT + (can_id - CAN_ID_CMD(0)));
    }
    return -1;
}

node_err_t can_bus_init(void)
{
    for (int i = 0; i < MAILBOX_COUNT; i++) {
        s_mailbox[i] = xQueueCreateStatic(1, sizeof(can_frame_t),
                                           s_mailbox_storage[i], &s_mailbox_ctrl[i]);
        if (s_mailbox[i] == NULL) {
            return NODE_ERR_INVALID;
        }
    }
    s_bus_ready = true;
    return NODE_OK;
}

node_err_t can_send(const can_frame_t *frame)
{
    if (!s_bus_ready || frame == NULL) {
        return NODE_ERR_INVALID;
    }
    int idx = mailbox_index_for(frame->can_id);
    if (idx < 0) {
        return NODE_ERR_INVALID;
    }
    /* xQueueOverwrite never blocks and never fails for a length-1 queue. */
    (void)xQueueOverwrite(s_mailbox[idx], frame);
    return NODE_OK;
}

node_err_t can_recv(uint32_t can_id, can_frame_t *out)
{
    if (!s_bus_ready || out == NULL) {
        return NODE_ERR_INVALID;
    }
    int idx = mailbox_index_for(can_id);
    if (idx < 0) {
        return NODE_ERR_INVALID;
    }
    /* Peek, don't consume: latest-value semantics mean the next poll should
     * still see the same frame until a fresher one overwrites it. */
    if (xQueuePeek(s_mailbox[idx], out, 0) != pdTRUE) {
        return NODE_ERR_TIMEOUT;
    }
    return NODE_OK;
}
