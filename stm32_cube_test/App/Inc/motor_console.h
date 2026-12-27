#ifndef MOTOR_CONSOLE_H
#define MOTOR_CONSOLE_H

#include "stm32f4xx_hal.h"
#include "speed_controller.h"

/*
 * Simple human-operated console on the debug UART.
 * Commands include individual wheels, left/right groups, all-wheel movement,
 * turn/rotate maneuvers, runtime duty adjustment, stop, and help.
 */
void motor_console_init(UART_HandleTypeDef *uart);
void motor_console_set_speed_controllers(speed_controller_pair_t *controllers);
void motor_console_process(uint32_t now_ms);
/* Read under the same task lock used to dispatch motor commands. */
int motor_console_square_active(void);

#endif
