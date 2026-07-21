/* One statically-allocated length-1 queue used as a shutdown latch. */
#include "queues.h"

#include "FreeRTOS.h"
#include "queue.h"

static QueueHandle_t s_shutdown_queue;
static StaticQueue_t s_shutdown_ctrl;
static uint8_t       s_shutdown_storage[sizeof(uint8_t)];

node_err_t queues_init(void)
{
    s_shutdown_queue = xQueueCreateStatic(1, sizeof(uint8_t), s_shutdown_storage,
                                           &s_shutdown_ctrl);
    if (s_shutdown_queue == NULL) {
        return NODE_ERR_INVALID;
    }
    return NODE_OK;
}

node_err_t shutdown_signal_post(void)
{
    uint8_t marker = 1;
    if (xQueueOverwrite(s_shutdown_queue, &marker) != pdTRUE) {
        return NODE_ERR_QUEUE_FULL;
    }
    return NODE_OK;
}

bool shutdown_signal_is_set(void)
{
    uint8_t marker;
    return xQueuePeek(s_shutdown_queue, &marker, 0) == pdTRUE;
}
