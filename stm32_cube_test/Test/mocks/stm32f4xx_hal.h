#ifndef MOTOR_TEST_STM32_HAL_H
#define MOTOR_TEST_STM32_HAL_H
#include "main.h"

typedef struct { uint16_t counter; } DMA_HandleTypeDef;
typedef struct { DMA_HandleTypeDef *hdmarx; } UART_HandleTypeDef;
#define HAL_ERROR 1
#define DMA_IT_HT 1U
#define __HAL_DMA_GET_COUNTER(dma) ((dma)->counter)
#define __HAL_DMA_DISABLE_IT(dma, interrupt) ((void)(dma), (void)(interrupt))
int HAL_UART_Receive_DMA(UART_HandleTypeDef *uart, uint8_t *data,
                         uint16_t length);
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *uart);

#endif
