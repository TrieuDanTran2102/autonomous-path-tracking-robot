#ifndef MOTOR_TEST_STM32_HAL_H
#define MOTOR_TEST_STM32_HAL_H
#include "main.h"

typedef struct { uint16_t remaining; } DMA_HandleTypeDef;
typedef struct { DMA_HandleTypeDef *hdmarx; } UART_HandleTypeDef;
#define HAL_ERROR 1
#define __HAL_DMA_GET_COUNTER(dma) ((dma)->remaining)
int HAL_UART_Receive_DMA(UART_HandleTypeDef *uart, uint8_t *data,
                         uint16_t length);

#endif
