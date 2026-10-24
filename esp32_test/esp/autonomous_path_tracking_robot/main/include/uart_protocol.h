#pragma once

#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
#include <esp_err.h>
#include <driver/uart.h>

#define UART_PORT          UART_NUM_1
#define pinTX              43
#define pinRX              44
#define BAUD               115200

#define HEADER             0xAA
#define FOOTER             0x55

#define RX_BUF_SIZE        256
#define TX_QUEUE_LEN       16
#define RX_QUEUE_LEN       16
#define UART_TASK_STACK    3072
#define UART_TASK_CORE     1
#define UART_TX_TASK_PRIO  11     /* TX above RX so commands leave immediately */
#define UART_RX_TASK_PRIO  9

typedef struct __attribute__((packed)) {
    uint8_t header;
    uint8_t command;
    uint8_t data_length;
    uint16_t data;
    uint16_t checksum;
    uint8_t footer;
} uart_packet_t;

typedef enum  {
    CMD_IDLE = 0x00,
    CMD_START = 0x01,
    CMD_STOP = 0x02,
    CMD_SET_SPEED = 0x03,
    CMD_SET_DIRECTION = 0x04,
    //...

    CMD_MAX_COMMANDS

} uart_command_t;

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

    // Timestamp group (0x4_) later
} uart_status_t;

esp_err_t uart_protocol_init(void);
esp_err_t uart_protocol_send(uart_command_t command, uint16_t data);
esp_err_t uart_protocol_receive();



