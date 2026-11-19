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
// #include "link_watchdog.h"

#define UART_RXHBUFFER_SIZE 8U // sizeof(uart_packet_t)
#define PACKET_HEADER 0xAAU
#define PACKET_FOOTER 0x55U
#define PACKET_DATA_LEN 0x02U
#define PACKET_SEQ_NONE 0U // không thuộc chuỗi seq: status không trả lời lệnh nào, hoặc HEARTBEAT

typedef struct __attribute__((packed)) // Ensure no padding is added by the compiler
{
    uint8_t header;
    uint8_t command;
    uint8_t data_length;
    uint16_t data;
    uint8_t seq;
    // uint16_t checksum;
    uint8_t crc;
    uint8_t footer;
} uart_packet_t; 
_Static_assert(sizeof(uart_packet_t) == UART_RXHBUFFER_SIZE, "uart_packet_t phai dung 8 byte (khop DMA va uart_msg_t)");
// Verified packet: AA01022301019E55 (START, data=0x0123, seq=1)

typedef enum
{
    // COMMAND group (0x0_)
    CMD_IDLE          = 0x00,
    CMD_START         = 0x01,
    CMD_STOP          = 0x02,
    CMD_SET_SPEED     = 0x03,
    CMD_SET_DIRECTION = 0x04,
    //...

    CMD_HEARTBEAT     = 0x05,
    CMD_MAX_COMMANDS
} uart_command_t;

typedef enum {SEQ_OK = 0, SEQ_GAP, SEQ_DUP, SEQ_BACK } seq_result_t;

typedef struct {
    uint8_t raw[UART_RXHBUFFER_SIZE];
    uint32_t timestamp;
} uart_msg_t;


typedef void (*uart_command_handler_t)(uint16_t data, uint8_t seq); // => Motor.c/Motor.h 

void uart_protocol_init(void);
void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data, uint8_t seq);
void uartTask_handle(void *argument);
// => Motor.c/Motor.h
void uart_protocol_register_command_handler(uart_command_t command, uart_command_handler_t handler);

#endif