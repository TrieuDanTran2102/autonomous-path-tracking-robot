#ifndef UART_PROTOCOL_H
#define UART_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#define ROBOT_PROTOCOL_MAX_PAYLOAD 256U

typedef struct
{
    uint8_t message_type;
    uint16_t sequence;
    uint16_t payload_length;
    uint8_t payload[ROBOT_PROTOCOL_MAX_PAYLOAD];
} robot_frame_t;

void uart_protocol_init(void);
void uart_protocol_process(void);
int uart_protocol_receive(const robot_frame_t *frame);
int uart_protocol_send(const robot_frame_t *frame);

#endif
