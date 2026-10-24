#ifndef MOTOR_CONSOLE_H
#define MOTOR_CONSOLE_H

#include "stm32f4xx_hal.h"

/*
 * Simple human-operated console on the debug UART.
 * Commands include individual wheels, left/right groups, all-wheel movement,
 * turn/rotate maneuvers, runtime duty adjustment, stop, and help.
 */
void motor_console_init(UART_HandleTypeDef *uart);
void motor_console_process(uint32_t now_ms);

#endif
