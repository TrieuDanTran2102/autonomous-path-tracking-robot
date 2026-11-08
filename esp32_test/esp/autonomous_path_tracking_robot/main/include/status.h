#pragma once

#include <stdint.h>
#include <stddef.h>
#include <esp_err.h>

#define STATUS_QUEUE_LEN 16
#define STATUS_TASK_STACK 3072
#define STATUS_TASK_CORE 1
#define STATUS_TASK_PRIO 10

typedef struct 
{
    uint8_t id;
    uint16_t data;
} status_msg_t;

typedef enum {
    // UART group (0x1_)
    ACK_UART                    = 0x10,
    ERR_UART_BAD_HEADER         = 0x11,
    ERR_UART_BAD_FOOTER         = 0x12,
    ERR_UART_BAD_LENGTH         = 0x13,
    ERR_UART_BAD_CHECKSUM       = 0x14,

    // Motor group (0x2_)
    ACK_MOTOR                   = 0x20,
    ERR_MOTOR_OVERCURRENT       = 0x21,
    ERR_MOTOR_STALL             = 0x22,
    ERR_MOTOR_INVALID_CMD       = 0x23,
    ERR_MOTOR_CMD_QUEUE_FULL    = 0x24,
    ERR_MOTOR_SPEED_RANGE       = 0x25,
} status_id_t;

esp_err_t status_init(void);
int status_post(uint8_t command, uint16_t data);
typedef void (*status_handle_t)(status_msg_t *msg);