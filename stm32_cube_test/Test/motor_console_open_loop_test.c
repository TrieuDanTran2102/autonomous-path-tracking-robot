/* Exercises the real UART command parser and motor-control transitions. */
#include "main.h"
#include "stm32f4xx_hal.h"
#include "motor_console.h"
#include "motor_control.h"
#include "debug_log.h"
#include "system_error.h"

#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

TIM_HandleTypeDef htim1 = {999U, {0}};
TIM_HandleTypeDef htim3 = {999U, {0}};
GPIO_TypeDef mock_gpio;
static uint32_t tick_ms;
static uint32_t sleep_pin;
static const char *rx_text;
static char last_log[256];
static int ramp_completed;
static UART_HandleTypeDef uart;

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
int HAL_UART_Receive(UART_HandleTypeDef *handle, uint8_t *data,
                     uint16_t length, uint32_t timeout)
{
    (void)handle; (void)timeout;
    if (length != 1U || rx_text == NULL || *rx_text == '\0') return HAL_ERROR;
    *data = (uint8_t)*rx_text++;
    return HAL_OK;
}
int64_t encoder_get_total_counts(motor_id_t motor)
{
    (void)motor;
    return 0;
}
int32_t encoder_get_delta_counts(motor_id_t motor)
{
    (void)motor;
    return 0;
}
void system_error_raise(system_error_code_t code) { (void)code; }
int debug_log_printf(debug_log_level_t level, const char *format, ...)
{
    va_list args;
    (void)level;
    va_start(args, format);
    vsnprintf(last_log, sizeof(last_log), format, args);
    va_end(args);
    if (strstr(last_log, "ramp stop complete") != NULL) ramp_completed = 1;
    return 0;
}

static void step(uint32_t milliseconds)
{
    tick_ms += milliseconds;
    motor_control_update(tick_ms);
    motor_console_process(tick_ms);
}

static void send(const char *command)
{
    char line[64];
    snprintf(line, sizeof(line), "%s\r\n", command);
    rx_text = line;
    while (*rx_text != '\0') step(1U);
    rx_text = NULL;
}

int main(void)
{
    assert(motor_control_init() == 0);
    motor_console_init(&uart);
    send("limit 30");
    assert(motor_control_get_test_pwm_limit() > 0.299F &&
           motor_control_get_test_pwm_limit() < 0.301F);
    send("limit 101");
    assert(motor_control_get_test_pwm_limit() > 0.299F &&
           motor_control_get_test_pwm_limit() < 0.301F);
    send("forward");
    assert(sleep_pin == GPIO_PIN_SET);
    for (int i = 0; i < 8; ++i) step(50U);
    assert(htim1.compare[TIM_CHANNEL_3] <= 300U);
    assert(htim1.compare[TIM_CHANNEL_4] <= 300U);
    send("reverse");
    /* Switching mode does not clear PWM instantly; the ramp goes through zero. */
    assert(htim1.compare[TIM_CHANNEL_3] > 0U);
    step(50U);
    assert(htim1.compare[TIM_CHANNEL_3] < 300U);
    send("ramp stop");
    for (int i = 0; i < 15 && !ramp_completed; ++i) step(50U);
    assert(ramp_completed && motor_control_is_idle());
    assert(sleep_pin == GPIO_PIN_SET);
    send("brake");
    assert(htim1.compare[TIM_CHANNEL_3] == 1000U);
    assert(htim3.compare[TIM_CHANNEL_3] == 1000U);
    step(150U);
    assert(strstr(last_log, "command accepted: brake") != NULL);
    send("coast");
    assert(htim1.compare[TIM_CHANNEL_3] == 0U);
    assert(htim3.compare[TIM_CHANNEL_3] == 0U);
    step(150U);
    assert(strstr(last_log, "command accepted: coast") != NULL);
    send("stop");
    assert(sleep_pin == GPIO_PIN_RESET);
    send("limit 100");
    assert(motor_control_get_test_pwm_limit() == 1.0F);
    puts("motor_console open-loop checks passed");
    return 0;
}
