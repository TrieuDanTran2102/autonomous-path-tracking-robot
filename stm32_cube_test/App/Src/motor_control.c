#include "motor_control.h"
#include "system_error.h"
#include "main.h"
#include <math.h>

extern TIM_HandleTypeDef htim1;
extern TIM_HandleTypeDef htim3;

/* Each motor's IN1 is TIM1_CHx; IN2 is TIM3_CHx. */
static const uint32_t motor_channels[MOTOR_COUNT] = {
    [MOTOR_FRONT_LEFT]  = TIM_CHANNEL_1,
    [MOTOR_FRONT_RIGHT] = TIM_CHANNEL_3,
    [MOTOR_REAR_LEFT]   = TIM_CHANNEL_2,
    [MOTOR_REAR_RIGHT]  = TIM_CHANNEL_4
};

static uint8_t motor_inverted[MOTOR_COUNT];
static uint8_t initialized;
static uint8_t enabled;
static uint8_t command_active[MOTOR_COUNT];
static uint32_t last_command_ms[MOTOR_COUNT];

#define MOTOR_COMMAND_TIMEOUT_MS 250U

static void all_inputs_low(void)
{
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        __HAL_TIM_SET_COMPARE(&htim1, motor_channels[motor], 0U);
        __HAL_TIM_SET_COMPARE(&htim3, motor_channels[motor], 0U);
    }
}

int motor_control_init(void)
{
    initialized = 0U;
    enabled = 0U;
    /* PD5 is the common active-high nSLEEP connection for the two boards. */
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_5, GPIO_PIN_RESET);
    all_inputs_low();

    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        uint32_t channel = motor_channels[motor];
        if (HAL_TIM_PWM_Start(&htim1, channel) != HAL_OK ||
            HAL_TIM_PWM_Start(&htim3, channel) != HAL_OK)
        {
            all_inputs_low();
            return -1;
        }
    }

    initialized = 1U;
    return 0;
}

void motor_control_enable(void)
{
    if (initialized == 0U) return;
    all_inputs_low();
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        command_active[motor] = 0U;
        last_command_ms[motor] = HAL_GetTick();
    }
    enabled = 1U;
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_5, GPIO_PIN_SET);
}

void motor_control_set_inverted(motor_id_t motor, int inverted)
{
    if ((unsigned int)motor >= MOTOR_COUNT) return;
    motor_inverted[motor] = (inverted != 0) ? 1U : 0U;
}

void motor_control_set_normalized(motor_id_t motor, float command)
{
    if ((unsigned int)motor >= MOTOR_COUNT || initialized == 0U ||
        enabled == 0U || !isfinite(command)) return;

    if (command > 1.0F) command = 1.0F;
    if (command < -1.0F) command = -1.0F;
    if (motor_inverted[motor] != 0U) command = -command;

    uint32_t channel = motor_channels[motor];
    uint32_t arr1 = __HAL_TIM_GET_AUTORELOAD(&htim1);
    uint32_t arr3 = __HAL_TIM_GET_AUTORELOAD(&htim3);

    /* Clear both first so a direction change never drives both inputs high. */
    __HAL_TIM_SET_COMPARE(&htim1, channel, 0U);
    __HAL_TIM_SET_COMPARE(&htim3, channel, 0U);
    if (command > 0.0F)
    {
        __HAL_TIM_SET_COMPARE(&htim1, channel,
                              (uint32_t)(command * (float)(arr1 + 1U)));
    }
    else if (command < 0.0F)
    {
        __HAL_TIM_SET_COMPARE(&htim3, channel,
                              (uint32_t)(-command * (float)(arr3 + 1U)));
    }
    command_active[motor] = (command != 0.0F) ? 1U : 0U;
    last_command_ms[motor] = HAL_GetTick();
}

void motor_control_update(uint32_t now_ms)
{
    if (enabled == 0U) return;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        if (command_active[motor] != 0U &&
            (uint32_t)(now_ms - last_command_ms[motor]) > MOTOR_COMMAND_TIMEOUT_MS)
        {
            system_error_raise(SYSTEM_ERROR_MOTOR_COMMAND_TIMEOUT);
            motor_control_stop_all();
            return;
        }
    }
}

void motor_control_stop_all(void)
{
    all_inputs_low();
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_5, GPIO_PIN_RESET);
    enabled = 0U;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
        command_active[motor] = 0U;
}
