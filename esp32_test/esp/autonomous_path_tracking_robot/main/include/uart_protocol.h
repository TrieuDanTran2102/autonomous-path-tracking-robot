#pragma once

#include <stdio.h>
#include <stdint.h>
#include <stddef.h>
#include <esp_err.h>
#include <driver/uart.h>
#include "status.h"

#define UART_PORT          UART_NUM_1
#define BAUD               115200

// SELF_CHECK
// #define pinTX              17
// #define pinRX              16

// CONNECT TO STM32
#define pinTX              43
#define pinRX              44

#define PACKET_HEADER      0xAAU
#define PACKET_FOOTER      0x55U
#define PACKET_DATA_LEN    0x02U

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
    // COMMAND group (0x0_)
    CMD_IDLE          = 0x00,
    CMD_START         = 0x01,
    CMD_STOP          = 0x02,
    CMD_SET_SPEED     = 0x03,
    CMD_SET_DIRECTION = 0x04,
    //...

    CMD_MAX_COMMANDS
} uart_command_t;

esp_err_t uart_protocol_init(void);
esp_err_t uart_protocol_send(uart_command_t command, uint16_t data);



