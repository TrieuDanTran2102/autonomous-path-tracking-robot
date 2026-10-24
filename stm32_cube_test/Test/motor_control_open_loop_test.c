/* Host-side checks for actual motor_control.c using a minimal HAL mock. */
#include "main.h"
#include "motor_control.h"
#include "system_error.h"

#include <assert.h>
#include <math.h>
#include <stdio.h>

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

static void advance(uint32_t milliseconds)
{
    tick_ms += milliseconds;
    motor_control_update(tick_ms);
}

static void near(uint32_t actual, uint32_t expected)
{
    assert(actual + 1U >= expected && actual <= expected + 1U);
}

int main(void)
{
    assert(motor_control_init() == 0);
    assert(sleep_pin == GPIO_PIN_RESET);
    assert(motor_control_get_test_pwm_limit() == 1.0F);
    motor_control_set_inverted(MOTOR_FRONT_LEFT, 1);
    motor_control_enable();
    assert(sleep_pin == GPIO_PIN_SET);

    motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F);
    advance(100U);
    near(htim3.compare[TIM_CHANNEL_1], 200U);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U);
    motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F);
    advance(100U);
    near(htim3.compare[TIM_CHANNEL_1], 400U);

    /* A new lower test cap clamps output in the same call. */
    assert(motor_control_set_test_pwm_limit(0.30F) == 0);
    near(htim3.compare[TIM_CHANNEL_1], 300U);
    assert(motor_control_set_test_pwm_limit(-0.1F) != 0);
    motor_control_set_normalized(MOTOR_FRONT_LEFT, 1.0F);
    advance(100U);
    near(htim3.compare[TIM_CHANNEL_1], 300U);

    /* Reversing ramps down to zero before driving the other input. */
    motor_control_set_normalized(MOTOR_FRONT_LEFT, -1.0F);
    advance(50U);
    near(htim3.compare[TIM_CHANNEL_1], 150U);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U);
    motor_control_set_normalized(MOTOR_FRONT_LEFT, -1.0F);
    advance(50U);
    assert(htim3.compare[TIM_CHANNEL_1] == 0U);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U);
    motor_control_set_normalized(MOTOR_FRONT_LEFT, -1.0F);
    advance(50U);
    near(htim1.compare[TIM_CHANNEL_1], 100U);
    assert(htim3.compare[TIM_CHANNEL_1] == 0U);

    motor_control_coast(MOTOR_FRONT_LEFT);
    assert(htim1.compare[TIM_CHANNEL_1] == 0U &&
           htim3.compare[TIM_CHANNEL_1] == 0U && sleep_pin == GPIO_PIN_SET);
    motor_control_brake(MOTOR_FRONT_LEFT);
    assert(htim1.compare[TIM_CHANNEL_1] == 1000U &&
           htim3.compare[TIM_CHANNEL_1] == 1000U && sleep_pin == GPIO_PIN_SET);
    motor_control_stop_all();
    assert(htim1.compare[TIM_CHANNEL_1] == 0U &&
           htim3.compare[TIM_CHANNEL_1] == 0U && sleep_pin == GPIO_PIN_RESET);

    /* A normal zero command ramps down while the emergency stop does not. */
    assert(motor_control_set_test_pwm_limit(1.0F) == 0);
    motor_control_enable();
    motor_control_set_normalized(MOTOR_REAR_RIGHT, 1.0F);
    advance(100U);
    near(htim1.compare[TIM_CHANNEL_4], 200U);
    motor_control_set_normalized(MOTOR_REAR_RIGHT, 0.0F);
    advance(50U);
    near(htim1.compare[TIM_CHANNEL_4], 50U);
    assert(!motor_control_is_idle());
    advance(50U);
    assert(htim1.compare[TIM_CHANNEL_4] == 0U && motor_control_is_idle());

    motor_control_set_normalized(MOTOR_REAR_RIGHT, 1.0F);
    advance(100U);
    advance(251U);
    assert(sleep_pin == GPIO_PIN_RESET);
    assert(last_error == SYSTEM_ERROR_MOTOR_COMMAND_TIMEOUT);
    puts("motor_control open-loop checks passed");
    return 0;
}
