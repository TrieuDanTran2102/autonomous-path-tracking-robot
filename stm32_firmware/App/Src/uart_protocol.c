#include "uart_protocol.h"

void uart_protocol_init(void) { /* TODO: start DMA RX ring buffer. */ }
void uart_protocol_process(void) { /* TODO: parse framed UART data and validate CRC. */ }
int uart_protocol_send(const robot_frame_t *frame) { (void)frame; return -1; }
