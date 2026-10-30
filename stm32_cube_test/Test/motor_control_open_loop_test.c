/* Host-side checks for actual motor_control.c using a minimal HAL mock. */
#include "main.h"
#include "motor_control.h"
#include "system_error.h"

#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

TIM_HandleTypeDef htim1 = {999U, {0}};
TIM_HandleTypeDef htim3 = {999U, {0}};
GPIO_TypeDef mock_gpio;
static uint32_t tick_ms;
static uint32_t sleep_pin;
static system_error_code_t last_error;

uint32_t HAL_GetTick(void) { return tick_ms; }
int HAL_TIM_PWM_Start(TIM_HandleTypeDef *timer, uint32_t channel)
{
    (void)timer; (void)channel;
    return HAL_OK;
}
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint32_t pin, uint32_t state)
{
    assert(port == GPIOD && pin == GPIO_PIN_5);
    sleep_pin = state;
}
void system_error_raise(system_error_code_t code) { last_error = code; }

static motor_control_result_t advance(uint32_t milliseconds)
{
    tick_ms += milliseconds;
    return motor_control_update(tick_ms);
}

static void near(uint32_t actual, uint32_t expected)
{
    assert(actual + 1U >= expected && actual <= expected + 1U);
}

int main(void)
{
    assert(motor_control_enable() == MOTOR_CONTROL_ERROR_NOT_INITIALIZED);
    assert(strcmp(motor_control_result_name(MOTOR_CONTROL_ERROR_NOT_INITIALIZED),
                  "not initialized") == 0);
    assert(motor_control_init() == MOTOR_CONTROL_OK);
    assert(sleep_pin == GPIO_PIN_RESET);
    assert(motor_control_get_test_pwm_limit() == 1.0F);
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F) ==
           MOTOR_CONTROL_ERROR_NOT_ENABLED);
    assert(motor_control_set_normalized(MOTOR_COUNT, 1.0F) ==
           MOTOR_CONTROL_ERROR_INVALID_MOTOR);
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, NAN) ==
           MOTOR_CONTROL_ERROR_INVALID_ARGUMENT);
    assert(motor_control_set_inverted(MOTOR_FRONT_LEFT, 1) == MOTOR_CONTROL_OK);
    assert(motor_control_enable() == MOTOR_CONTROL_OK);
    assert(sleep_pin == GPIO_PIN_SET);

    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F) == MOTOR_CONTROL_OK);
    assert(advance(100U) == MOTOR_CONTROL_OK);
    near(htim3.compare[TIM_CHANNEL_1], 200U);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U);
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F) == MOTOR_CONTROL_OK);
    assert(advance(100U) == MOTOR_CONTROL_OK);
    near(htim3.compare[TIM_CHANNEL_1], 400U);

    /* A new lower test cap clamps output in the same call. */
    assert(motor_control_set_test_pwm_limit(0.30F) == 0);
    near(htim3.compare[TIM_CHANNEL_1], 300U);
    assert(motor_control_set_test_pwm_limit(-0.1F) != 0);
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F) == MOTOR_CONTROL_OK);
    assert(advance(100U) == MOTOR_CONTROL_OK);
    near(htim3.compare[TIM_CHANNEL_1], 300U);

    /* Reversing ramps down to zero before driving the other input. */
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, -1.0F) == MOTOR_CONTROL_OK);
    assert(advance(50U) == MOTOR_CONTROL_OK);
    near(htim3.compare[TIM_CHANNEL_1], 150U);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U);
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, -1.0F) == MOTOR_CONTROL_OK);
    assert(advance(50U) == MOTOR_CONTROL_OK);
    assert(htim3.compare[TIM_CHANNEL_1] == 0U);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U);
    assert(motor_control_set_normalized(MOTOR_FRONT_LEFT, -1.0F) == MOTOR_CONTROL_OK);
    assert(advance(50U) == MOTOR_CONTROL_OK);
    near(htim1.compare[TIM_CHANNEL_1], 100U);
    assert(htim3.compare[TIM_CHANNEL_1] == 0U);

    assert(motor_control_coast(MOTOR_FRONT_LEFT) == MOTOR_CONTROL_OK);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U &&
           htim3.compare[TIM_CHANNEL_1] == 0U && sleep_pin == GPIO_PIN_SET);
    assert(motor_control_brake(MOTOR_FRONT_LEFT) == MOTOR_CONTROL_OK);
    assert(htim1.compare[TIM_CHANNEL_1] == 1000U &&
           htim3.compare[TIM_CHANNEL_1] == 1000U && sleep_pin == GPIO_PIN_SET);
    assert(motor_control_stop_all() == MOTOR_CONTROL_OK);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U &&
           htim3.compare[TIM_CHANNEL_1] == 0U && sleep_pin == GPIO_PIN_RESET);

    /* A normal zero command ramps down while the emergency stop does not. */
    assert(motor_control_set_test_pwm_limit(1.0F) == 0);
    assert(motor_control_enable() == MOTOR_CONTROL_OK);
    assert(motor_control_set_normalized(MOTOR_REAR_RIGHT, 1.0F) == MOTOR_CONTROL_OK);
    assert(advance(100U) == MOTOR_CONTROL_OK);
    near(htim1.compare[TIM_CHANNEL_4], 200U);
    assert(motor_control_set_normalized(MOTOR_REAR_RIGHT, 0.0F) == MOTOR_CONTROL_OK);
    assert(advance(50U) == MOTOR_CONTROL_OK);
    near(htim1.compare[TIM_CHANNEL_4], 50U);
    assert(!motor_control_is_idle());
    assert(advance(50U) == MOTOR_CONTROL_OK);
    assert(htim1.compare[TIM_CHANNEL_4] == 0U && motor_control_is_idle());

    assert(motor_control_set_normalized(MOTOR_REAR_RIGHT, 1.0F) == MOTOR_CONTROL_OK);
    assert(advance(100U) == MOTOR_CONTROL_OK);
    assert(advance(251U) == MOTOR_CONTROL_ERROR_COMMAND_TIMEOUT);
    assert(sleep_pin == GPIO_PIN_RESET);
    assert(last_error == SYSTEM_ERROR_MOTOR_COMMAND_TIMEOUT);
    puts("motor_control open-loop checks passed");
    return 0;
}
