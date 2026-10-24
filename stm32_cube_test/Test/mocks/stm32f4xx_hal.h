#ifndef MOTOR_TEST_STM32_HAL_H
#define MOTOR_TEST_STM32_HAL_H
#include "main.h"

typedef struct { int unused; } UART_HandleTypeDef;
#define HAL_ERROR 1
int HAL_UART_Receive(UART_HandleTypeDef *uart, uint8_t *data,
                     uint16_t length, uint32_t timeout);

#endif
