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

typedef struct { int unused; } I2C_HandleTypeDef;
#define I2C_MEMADD_SIZE_8BIT 1U
uint32_t HAL_I2C_GetError(I2C_HandleTypeDef *i2c);
int HAL_I2C_Mem_Read(I2C_HandleTypeDef *i2c, uint16_t address, uint16_t reg,
                     uint16_t reg_size, uint8_t *data, uint16_t size,
                     uint32_t timeout);
int HAL_I2C_Mem_Write(I2C_HandleTypeDef *i2c, uint16_t address, uint16_t reg,
                      uint16_t reg_size, uint8_t *data, uint16_t size,
                      uint32_t timeout);

#endif
