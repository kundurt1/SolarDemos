/* Abstract CAN send/recv contract — a real driver or the sim sits behind it. */
#ifndef CAN_IFACE_H
#define CAN_IFACE_H

#include <assert.h>
#include <stdint.h>

#include "node_types.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Classic CAN payload size. Every report/cmd payload struct must fit this,
 * enforced below at compile time rather than discovered at runtime. */
#define CAN_MAX_PAYLOAD 8

typedef struct {
    uint32_t can_id; /* arbitration id, see CAN_ID_REPORT()/CAN_ID_CMD() below */
    uint32_t seq;     /* worker-assigned freshness counter, starts at 1 */
    uint8_t  dlc;
    uint8_t  payload[CAN_MAX_PAYLOAD];
} can_frame_t;

static_assert(sizeof(bms_report_t) <= CAN_MAX_PAYLOAD, "bms_report_t exceeds a CAN frame");
static_assert(sizeof(mppt_report_t) <= CAN_MAX_PAYLOAD, "mppt_report_t exceeds a CAN frame");
static_assert(sizeof(motor_report_t) <= CAN_MAX_PAYLOAD, "motor_report_t exceeds a CAN frame");
static_assert(sizeof(driver_report_t) <= CAN_MAX_PAYLOAD, "driver_report_t exceeds a CAN frame");
static_assert(sizeof(bms_cmd_t) <= CAN_MAX_PAYLOAD, "bms_cmd_t exceeds a CAN frame");
static_assert(sizeof(mppt_cmd_t) <= CAN_MAX_PAYLOAD, "mppt_cmd_t exceeds a CAN frame");
static_assert(sizeof(motor_cmd_t) <= CAN_MAX_PAYLOAD, "motor_cmd_t exceeds a CAN frame");
static_assert(sizeof(driver_cmd_t) <= CAN_MAX_PAYLOAD, "driver_cmd_t exceeds a CAN frame");

/* Two disjoint id ranges, one per direction, so a single arbitration id
 * fully determines both the worker and the direction of a frame — no
 * separate "which mailbox" argument needed anywhere in this interface. */
#define CAN_ID_REPORT(node_id) (0x100u + (uint32_t)(node_id)) /* worker -> manager */
#define CAN_ID_CMD(node_id)    (0x200u + (uint32_t)(node_id)) /* manager -> worker */

/* Non-blocking send: overwrites the latest-value mailbox for frame->can_id.
 * Never blocks; returns NODE_ERR_INVALID for an unrecognized id. */
node_err_t can_send(const can_frame_t *frame);

/* Non-blocking receive: filters by arbitration id (like a CAN acceptance
 * filter). Returns NODE_ERR_TIMEOUT if no frame is pending for that id. */
node_err_t can_recv(uint32_t can_id, can_frame_t *out);

/* Bus lifecycle — created once at startup, before any task runs. */
node_err_t can_bus_init(void);

#ifdef __cplusplus
}
#endif

#endif /* CAN_IFACE_H */
