#ifndef STATUS_H
#define STATUS_H

#include <stdint.h>
#include <cmsis_os2.h>

#include "debug_log.h"

typedef enum {
    SRC_UART = 0,
    SRC_MOTOR,
    SRC_SYSTEM,
    SRC_COUNT
} status_src_t;

typedef enum {
    // UART group (0x0_)
    ACK_UART                    = 0x00,
    ERR_UART_BAD_HEADER_FOOTER  = 0x01,
    ERR_UART_BAD_LENGTH         = 0x02,
    ERR_UART_BAD_CHECKSUM       = 0x03,

    // Motor group (0x2_)
    ACK_MOTOR                   = 0x20,
    ERR_MOTOR_OVERCURRENT       = 0x21,
    ERR_MOTOR_STALL             = 0x22,
    ERR_MOTOR_INVALID_CMD       = 0x23,
    ERR_MOTOR_CMD_QUEUE_FULL    = 0x24,
    ERR_MOTOR_SPEED_RANGE       = 0x25,
} status_id_t;

typedef struct {
    uint8_t  src;     // status_src_t
    uint8_t  code;    // status_id_t
    uint16_t arg0;
    uint16_t arg1;
    uint32_t tick;
} status_event_t;

void status_init(void);
void status_post_error(status_src_t src, status_id_t code, uint16_t arg0, uint16_t arg1);
void status_post_ack(status_src_t src, status_id_t code, uint32_t timestamp);

void taskStatus_handle(void *argument);
typedef void (*status_handle_t)(const status_event_t *ev);  

#endif