/* Implements the single-writer vehicle snapshot behind a short-timeout mutex. */
#include "vehicle_state.h"

#include <string.h>

#include "FreeRTOS.h"
#include "semphr.h"

#define READ_LOCK_TIMEOUT_TICKS pdMS_TO_TICKS(5)

static vehicle_state_t   s_state;
static SemaphoreHandle_t s_lock;
static StaticSemaphore_t s_lock_ctrl;

node_err_t vehicle_state_init(void)
{
    memset(&s_state, 0, sizeof(s_state));
    s_lock = xSemaphoreCreateMutexStatic(&s_lock_ctrl);
    if (s_lock == NULL) {
        return NODE_ERR_INVALID;
    }
    return NODE_OK;
}

node_err_t vehicle_state_write(const vehicle_state_t *new_state)
{
    if (new_state == NULL || s_lock == NULL) {
        return NODE_ERR_INVALID;
    }
    /* The manager is the only writer, so a short wait here only ever
     * contends with readers copying out — never with itself. */
    if (xSemaphoreTake(s_lock, READ_LOCK_TIMEOUT_TICKS) != pdTRUE) {
        return NODE_ERR_TIMEOUT;
    }
    s_state = *new_state;
    xSemaphoreGive(s_lock);
    return NODE_OK;
}

node_err_t vehicle_state_read(vehicle_state_t *out)
{
    if (out == NULL || s_lock == NULL) {
        return NODE_ERR_INVALID;
    }
    if (xSemaphoreTake(s_lock, READ_LOCK_TIMEOUT_TICKS) != pdTRUE) {
        return NODE_ERR_TIMEOUT;
    }
    *out = s_state;
    xSemaphoreGive(s_lock);
    return NODE_OK;
}
