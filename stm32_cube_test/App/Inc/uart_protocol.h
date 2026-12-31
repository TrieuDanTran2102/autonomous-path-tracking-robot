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

#define UART_FRAME_SIZE 8U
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
    uint8_t crc;
    uint8_t footer;
} uart_packet_t; 
_Static_assert(sizeof(uart_packet_t) == UART_FRAME_SIZE, "UART frame must be 8 bytes");
// Verified packet: AA01022301019E55 (START, data=0x0123, seq=1)

typedef enum
{
    CMD_IDLE      = 0x00,
    CMD_START     = 0x01,   /* chỉ thoát FAILSAFE, không đụng motor */
    CMD_STOP      = 0x02,
    /* 0x03, 0x04: để trống (cũ: SET_SPEED, SET_DIRECTION) */
    CMD_HEARTBEAT = 0x05,
    CMD_SYNC      = 0x06,

    CMD_START_REAR_PAIR   = 0x40,
    CMD_START_REAR_LEFT   = 0x41,
    CMD_START_REAR_RIGHT  = 0x42,
    CMD_START_FRONT_LEFT  = 0x43,
    CMD_START_FRONT_RIGHT = 0x44,
    CMD_START_LEFT_GROUP  = 0x45,
    CMD_START_RIGHT_GROUP = 0x46,

    CMD_FORWARD      = 0x50,
    CMD_REVERSE      = 0x51,
    CMD_TURN_LEFT    = 0x52,
    CMD_TURN_RIGHT   = 0x53,
    CMD_ROTATE_LEFT  = 0x54,
    CMD_ROTATE_RIGHT = 0x55,

    CMD_RAMP_STOP    = 0x60,
    CMD_COAST        = 0x61,
    CMD_BRAKE        = 0x62,

    /* data: signed percent left (low byte), right (high byte), each -100..100. */
    CMD_SET_REAR_SPEED_PERCENT = 0x70,
    CMD_ENABLE_REAR_SPEED      = 0x71,
    CMD_DISABLE_REAR_SPEED     = 0x72,
    /* data: Kp x 10000 for both sides, 1..500 (0.0001..0.0500). Kept until reset. */
    CMD_SET_SPEED_KP           = 0x73,

    /* data: percent 0..100 (low byte), wheel (high byte): 1=FL 2=FR 3=RL 4=RR.
     * Wheel numbers start at 1 so data is never 0 and ACK echoes it as a tag. */
    CMD_SET_WHEEL_DUTY         = 0x74,

    CMD_MAX_COMMANDS
} uart_command_t;

typedef void (*uart_command_handler_t)(uint16_t data, uint8_t seq); // => Motor.c/Motor.h 

void uart_protocol_init(void);
typedef struct {
    uint32_t uart_errors;
    uint32_t last_hal_error;
    uint32_t restart_failures;
    uint32_t task_start_failures;
    uint32_t overrun_windows;
    uint32_t malformed;
    uint32_t status_drops;
    uint32_t heartbeat_received;
    uint32_t bytes_received;
} uart_rx_diagnostics_t;

uart_rx_diagnostics_t uart_protocol_rx_diagnostics(void);
void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data, uint8_t seq);
void uartTask_handle(void *argument);

#endif
