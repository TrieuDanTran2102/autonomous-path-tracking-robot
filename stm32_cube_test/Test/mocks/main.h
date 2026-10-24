#ifndef MOTOR_TEST_MAIN_H
#define MOTOR_TEST_MAIN_H

#include <stdint.h>

typedef struct {
    uint32_t arr;
    uint32_t compare[5];
} TIM_HandleTypeDef;

typedef struct { int unused; } GPIO_TypeDef;
extern GPIO_TypeDef mock_gpio;
#define GPIOD (&mock_gpio)
#define GPIO_PIN_5 5U
#define GPIO_PIN_RESET 0U
#define GPIO_PIN_SET 1U
#define HAL_OK 0
#define TIM_CHANNEL_1 1U
#define TIM_CHANNEL_2 2U
#define TIM_CHANNEL_3 3U
#define TIM_CHANNEL_4 4U

uint32_t HAL_GetTick(void);
int HAL_TIM_PWM_Start(TIM_HandleTypeDef *timer, uint32_t channel);
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint32_t pin, uint32_t state);

#define __HAL_TIM_GET_AUTORELOAD(timer) ((timer)->arr)
#define __HAL_TIM_SET_COMPARE(timer, channel, value) \
    ((timer)->compare[(channel)] = (value))

#endif
