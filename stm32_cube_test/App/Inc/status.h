#ifndef STATUS_H
#define STATUS_H

#include <stdint.h>

#include "debug_log.h"

typedef enum {
    SRC_UART = 0,
    SRC_MOTOR,
    SRC_SYSTEM,
    SRC_COUNT
} status_src_t;

typedef enum {
    // UART group (0x1_)
    ACK_UART                    = 0x10,
    ERR_UART_BAD_HEADER         = 0x11,
    ERR_UART_BAD_FOOTER         = 0x12,
    ERR_UART_BAD_LENGTH         = 0x13,
    ERR_UART_BAD_CRC            = 0x14,
    ERR_UART_SEQ_GAP            = 0x15,
    ERR_UART_SEQ_DUP            = 0x16,
    ERR_UART_SEQ_BACK           = 0x17,
    ACK_SYNC                    = 0x18,
    ERR_UART_SYNC_REQUIRED      = 0x19,
    ACK_LINK_RECOVERED          = 0x1A,

    // Motor group (0x2_)
    ACK_MOTOR                   = 0x20,
    ERR_MOTOR_OVERCURRENT       = 0x21,
    ERR_MOTOR_STALL             = 0x22,
    ERR_MOTOR_INVALID_CMD       = 0x23,
    ERR_MOTOR_CMD_QUEUE_FULL    = 0x24,
    ERR_MOTOR_SPEED_RANGE       = 0x25,
    ERR_MOTOR_STOP_FAILED       = 0x26,
    ERR_MOTOR_SPEED_NOT_READY   = 0x27,

    // System group (0x3_)
    ACK_HEARTBEAT               = 0x30,
    EVT_LINK_ACTIVE             = 0x31,
    EVT_LINK_FAILSAFE           = 0x32,
    EVT_LINK_CMD_BLOCKED        = 0x33,

    /* Payload: int16 wheel tangential speed, mm/s (signed). Same seq = one sample. */
    TELEMETRY_REAR_LEFT_SPEED_MMPS  = 0x40,
    TELEMETRY_REAR_RIGHT_SPEED_MMPS = 0x41,
    /* Payload: int16 yaw rate gz, mrad/s (+ = turning left). Own seq 1..255, 0 is
     * reserved. Sent only while the IMU is ready. */
    TELEMETRY_IMU_GZ_MRAD_S         = 0x42,
    /* Payload: 0 absent, 1 calibrating, 2 ready. Sent on change and every 1 s. */
    TELEMETRY_IMU_STATE             = 0x43,

    /* Signed PWM percent now written to the driver: front low byte, rear high. */
    TELEMETRY_LEFT_PWM              = 0x44,
    TELEMETRY_RIGHT_PWM             = 0x45,
} status_id_t;

typedef struct {
    uint8_t  src;     // status_src_t
    uint8_t  code;    // status_id_t
    uint8_t  seq;     // seq cua lenh dang tra loi (PACKET_SEQ_NONE neu khong co)
    uint16_t arg0;
    uint16_t arg1;
    uint32_t tick;
} status_event_t;

void status_init(void);
int status_post_debug(debug_log_level_t level, const char *format, ...)
    __attribute__((format(printf, 2, 3)));
#ifndef STATUS_APP_LOGS
#define STATUS_APP_LOGS 1
#endif
#if STATUS_APP_LOGS
#define STATUS_INFO(...) status_post_debug(DEBUG_LOG_LEVEL_INFO, __VA_ARGS__)
#define STATUS_WARN(...) status_post_debug(DEBUG_LOG_LEVEL_WARNING, __VA_ARGS__)
#define STATUS_ERROR(...) status_post_debug(DEBUG_LOG_LEVEL_ERROR, __VA_ARGS__)
#else
#define STATUS_INFO(...) (0 ? status_post_debug(DEBUG_LOG_LEVEL_INFO, __VA_ARGS__) : 0)
#define STATUS_WARN(...) (0 ? status_post_debug(DEBUG_LOG_LEVEL_WARNING, __VA_ARGS__) : 0)
#define STATUS_ERROR(...) (0 ? status_post_debug(DEBUG_LOG_LEVEL_ERROR, __VA_ARGS__) : 0)
#endif
int status_post_error(status_src_t src, status_id_t code, uint16_t arg0, uint16_t arg1, uint8_t seq);
int status_post_ack(status_src_t src, status_id_t code, uint32_t timestamp, uint8_t seq);
void status_post_motor_sample(int16_t left_mm_s, int16_t right_mm_s,
                              uint16_t left_pwm, uint16_t right_pwm, uint8_t sample_seq);
/* Latest value wins: a newer gz sample or state replaces one not yet sent. */
void status_post_imu_gz(int16_t gz_mrad_s, uint8_t sample_seq);
void status_post_imu_state(uint8_t state);

void taskStatus_handle(void *argument);

#endif
