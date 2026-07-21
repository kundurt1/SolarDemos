/* Shared types: node identity, error codes, reports, commands, vehicle state. */
#ifndef NODE_TYPES_H
#define NODE_TYPES_H

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ---- identity -------------------------------------------------------- */

typedef enum {
    NODE_BMS = 0,
    NODE_MPPT,
    NODE_MOTOR,
    NODE_DRIVER,
    NODE_COUNT /* keep last: number of worker slots */
} node_id_t;

/* ---- error codes ------------------------------------------------------ */

typedef enum {
    NODE_OK = 0,
    NODE_ERR_TIMEOUT,
    NODE_ERR_STALE,     /* report exists but is older than the poll period */
    NODE_ERR_NOT_READY, /* no report has arrived yet (e.g. still booting) */
    NODE_ERR_INVALID,   /* bad argument / malformed frame */
    NODE_ERR_QUEUE_FULL
} node_err_t;

/* ---- per-subsystem report payloads ------------------------------------ */

typedef struct {
    uint16_t pack_millivolts;     /* total pack voltage, mV/10 */
    int16_t  pack_temp_dC;        /* pack temp, deci-Celsius */
    uint16_t min_cell_millivolts; /* lowest cell in the pack, mV */
    bool     contactor_closed;
    bool     critical_fault; /* overtemp / undervoltage / overcurrent */
} bms_report_t;

typedef struct {
    uint8_t string_current_dA[2]; /* per-string current, deci-amps (0..25.5A) */
    uint8_t string_voltage_V[2];  /* per-string voltage, whole volts */
    bool    tracking;             /* MPPT actively tracking vs. clamped */
    bool    fault;                /* brownout / string open */
} mppt_report_t;

typedef struct {
    int16_t  rpm;
    uint16_t controller_temp_dC;
    bool     fault; /* overcurrent, overtemp, stall */
} motor_report_t;

typedef struct {
    int8_t  throttle_pct; /* -100..100, negative = regen request */
    bool    brake_pressed;
    uint8_t mode_switch; /* driver-selected drive mode */
    bool    fault;       /* input out of range / stuck pedal */
} driver_report_t;

typedef struct {
    node_id_t id;
    uint32_t  seq; /* increments each time the worker publishes a report */
    union {
        bms_report_t    bms;
        mppt_report_t   mppt;
        motor_report_t  motor;
        driver_report_t driver;
    } data;
} node_report_t;

/* ---- per-subsystem command payloads ------------------------------------ */

typedef struct {
    bool open_contactor; /* manager-forced contactor open (e.g. SAFE state) */
} bms_cmd_t;

typedef struct {
    bool disable_tracking; /* force MPPT into safe/clamped mode */
} mppt_cmd_t;

typedef struct {
    int16_t torque_setpoint_pct; /* -100..100, arbitrated */
} motor_cmd_t;

typedef struct {
    bool fault_indicator_on;
} driver_cmd_t;

typedef struct {
    node_id_t id;
    union {
        bms_cmd_t    bms;
        mppt_cmd_t   mppt;
        motor_cmd_t  motor;
        driver_cmd_t driver;
    } data;
} node_cmd_t;

/* ---- fault precedence (fixed, total order) ----------------------------- */

/* Numerically higher = wins arbitration. Never reorder without updating
 * CLAUDE.md's invariant #3 and the tests that pin this order. */
typedef enum {
    FAULT_NONE = 0,
    FAULT_DRIVER,
    FAULT_MPPT,
    FAULT_MOTOR,
    FAULT_BMS_CRITICAL
} fault_level_t;

/* ---- vehicle-wide state ------------------------------------------------- */

typedef enum {
    VEHICLE_RUN = 0,
    VEHICLE_SAFE
} vehicle_mode_t;

typedef struct {
    bms_report_t    bms;
    mppt_report_t   mppt;
    motor_report_t  motor;
    driver_report_t driver;

    bool worker_dead[NODE_COUNT];

    fault_level_t  active_fault;
    vehicle_mode_t mode;

    uint32_t cycle_count;
} vehicle_state_t;

#ifdef __cplusplus
}
#endif

#endif /* NODE_TYPES_H */
