#ifndef UART_PROTOCOL_H
#define UART_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <cmsis_os.h>


#include "debug_log.h"
#include "string.h"
#include "dwt.h"
#include "status.h"


#define UART_RXHBUFFER_SIZE 8U // sizeof(uart_packet_t)
#define PACKET_HEADER 0xAAU
#define PACKET_FOOTER 0x55U
#define PACKET_DATA_LEN 0x02U

typedef struct __attribute__((packed)) // Ensure no padding is added by the compiler
{
    uint8_t header;
    uint8_t command;
    uint8_t data_length;
    uint16_t data;
    // uint16_t checksum;
    uint16_t crc;
    uint8_t footer;
} uart_packet_t; 
// Verified packet: AA0102230178E855 (Little-endian)

typedef enum
{
    // COMMAND group (0x0_)
    CMD_IDLE          = 0x00,
    CMD_START         = 0x01,
    CMD_STOP          = 0x02,
    CMD_SET_SPEED     = 0x03,
    CMD_SET_DIRECTION = 0x04,
    //...

    CMD_MAX_COMMANDS
} uart_command_t;

typedef struct {
    uint8_t raw[UART_RXHBUFFER_SIZE];
    uint32_t timestamp;
} uart_msg_t;


typedef void (*uart_command_handler_t)(uint16_t data); // => Motor.c/Motor.h 

void uart_protocol_init(void);
void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data);
void uartTask_handle(void *argument);
// => Motor.c/Motor.h
void uart_protocol_register_command_handler(uart_command_t command, uart_command_handler_t handler);

#endif

// ==========================================
// TODO LIST:
// STT | Nội dung công việc                  | Status
// ----|-------------------------------------|----------
// 01  | Xu ly packet.data                   | Not started
// 02  | Co che feedback                     | Untested
// 03  | Co che log loi                      | Untested
// 04  | Co che log thoi gian                | Completed
// 05  | Queue luu lenh                      | Not started
// 06  | Queue luu packet                    | Completed
// ==========================================

/*
NOTE:
1. Co che dang ky ham xu ly yeu cau cac ham xu ly ben thu vien motor phai theo 1 template
2. Co che push command nam trong uartTask 
*/
