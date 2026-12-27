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
typedef enum { OUTPUT_DRIVE, OUTPUT_COAST, OUTPUT_BRAKE } output_mode_t;
static output_mode_t output_mode[MOTOR_COUNT];
static float target_command[MOTOR_COUNT];
static float applied_command[MOTOR_COUNT];
static uint32_t last_command_ms[MOTOR_COUNT];
static uint32_t last_update_ms;
static float test_pwm_limit;

#define MOTOR_COMMAND_TIMEOUT_MS 250U
#define MOTOR_RAMP_UP_PER_SECOND   2.0F  /* 0 to 100% in 0.5 s */
#define MOTOR_RAMP_DOWN_PER_SECOND 3.0F  /* 100 to 0% in ~0.33 s */

static float clamp_command(float value, float limit)
{
    if (value > limit) return limit;
    if (value < -limit) return -limit;
    return value;
}

static void write_drive(motor_id_t motor, float logical_command)
{
    uint32_t channel = motor_channels[motor];
    uint32_t arr1 = __HAL_TIM_GET_AUTORELOAD(&htim1);
    uint32_t arr3 = __HAL_TIM_GET_AUTORELOAD(&htim3);
    float command = (motor_inverted[motor] != 0U) ? -logical_command : logical_command;

    /* Clear the old direction before writing the new one. */
    __HAL_TIM_SET_COMPARE(&htim1, channel, 0U);
    __HAL_TIM_SET_COMPARE(&htim3, channel, 0U);
    if (command > 0.0F)
        __HAL_TIM_SET_COMPARE(&htim1, channel,
                              (uint32_t)(command * (float)(arr1 + 1U)));
    else if (command < 0.0F)
        __HAL_TIM_SET_COMPARE(&htim3, channel,
                              (uint32_t)(-command * (float)(arr3 + 1U)));
}

static float ramp_step(float current, float target, float dt_s)
{
    float rate;
    float step;
    if (current == target) return current;
    /* A reversal must spend at least one update at zero. */
    if ((current > 0.0F && target < 0.0F) ||
        (current < 0.0F && target > 0.0F))
        target = 0.0F;
    rate = (fabsf(target) > fabsf(current)) ? MOTOR_RAMP_UP_PER_SECOND
                                             : MOTOR_RAMP_DOWN_PER_SECOND;
    step = rate * dt_s;
    if (target > current) return (target - current <= step) ? target : current + step;
    return (current - target <= step) ? target : current - step;
}

static void all_inputs_low(void)
{
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        __HAL_TIM_SET_COMPARE(&htim1, motor_channels[motor], 0U);
        __HAL_TIM_SET_COMPARE(&htim3, motor_channels[motor], 0U);
    }
}

const char *motor_control_result_name(motor_control_result_t result)
{
    switch (result)
    {
        case MOTOR_CONTROL_OK: return "ok";
        case MOTOR_CONTROL_ERROR_NOT_INITIALIZED: return "not initialized";
        case MOTOR_CONTROL_ERROR_INVALID_MOTOR: return "invalid motor";
        case MOTOR_CONTROL_ERROR_INVALID_ARGUMENT: return "invalid argument";
        case MOTOR_CONTROL_ERROR_NOT_ENABLED: return "driver not enabled";
        case MOTOR_CONTROL_ERROR_PWM_START: return "PWM start failed";
        case MOTOR_CONTROL_ERROR_COMMAND_TIMEOUT: return "command timeout";
        default: return "unknown motor-control error";
    }
}

motor_control_result_t motor_control_init(void)
{
    initialized = 0U;
    enabled = 0U;
    test_pwm_limit = 1.0F;
    last_update_ms = HAL_GetTick();
    /* PD5 is the common active-high nSLEEP connection for the two boards. */
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_5, GPIO_PIN_RESET);
    all_inputs_low();
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        output_mode[motor] = OUTPUT_COAST;
        target_command[motor] = 0.0F;
        applied_command[motor] = 0.0F;
        last_command_ms[motor] = last_update_ms;
    }

    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        uint32_t channel = motor_channels[motor];
        if (HAL_TIM_PWM_Start(&htim1, channel) != HAL_OK ||
            HAL_TIM_PWM_Start(&htim3, channel) != HAL_OK)
        {
            all_inputs_low();
            return MOTOR_CONTROL_ERROR_PWM_START;
        }
    }

    initialized = 1U;
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_enable(void)
{
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if (enabled != 0U) return MOTOR_CONTROL_OK;
    all_inputs_low();
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        output_mode[motor] = OUTPUT_COAST;
        target_command[motor] = 0.0F;
        applied_command[motor] = 0.0F;
        last_command_ms[motor] = HAL_GetTick();
    }
    last_update_ms = HAL_GetTick();
    enabled = 1U;
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_5, GPIO_PIN_SET);
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_set_inverted(motor_id_t motor, int inverted)
{
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if ((unsigned int)motor >= MOTOR_COUNT) return MOTOR_CONTROL_ERROR_INVALID_MOTOR;
    motor_inverted[motor] = (inverted != 0) ? 1U : 0U;
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_set_normalized(motor_id_t motor, float command)
{
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if ((unsigned int)motor >= MOTOR_COUNT) return MOTOR_CONTROL_ERROR_INVALID_MOTOR;
    if (!isfinite(command)) return MOTOR_CONTROL_ERROR_INVALID_ARGUMENT;
    if (enabled == 0U) return MOTOR_CONTROL_ERROR_NOT_ENABLED;

    if (command > 1.0F) command = 1.0F;
    if (command < -1.0F) command = -1.0F;
    output_mode[motor] = OUTPUT_DRIVE;
    target_command[motor] = command;
    last_command_ms[motor] = HAL_GetTick();
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_set_left_group(float front_command, float rear_command)
{
    motor_control_result_t result;
    if (!isfinite(front_command) || !isfinite(rear_command))
        return MOTOR_CONTROL_ERROR_INVALID_ARGUMENT;
    result = motor_control_set_normalized(MOTOR_FRONT_LEFT, front_command);
    if (result != MOTOR_CONTROL_OK) return result;
    return motor_control_set_normalized(MOTOR_REAR_LEFT, rear_command);
}

motor_control_result_t motor_control_set_right_group(float front_command, float rear_command)
{
    motor_control_result_t result;
    if (!isfinite(front_command) || !isfinite(rear_command))
        return MOTOR_CONTROL_ERROR_INVALID_ARGUMENT;
    result = motor_control_set_normalized(MOTOR_FRONT_RIGHT, front_command);
    if (result != MOTOR_CONTROL_OK) return result;
    return motor_control_set_normalized(MOTOR_REAR_RIGHT, rear_command);
}

motor_control_result_t motor_control_set_test_pwm_limit(float limit)
{
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if (!isfinite(limit) || limit < 0.0F || limit > 1.0F)
        return MOTOR_CONTROL_ERROR_INVALID_ARGUMENT;
    test_pwm_limit = limit;
    if (enabled != 0U)
    {
        for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
        {
            if (output_mode[motor] != OUTPUT_DRIVE) continue;
            applied_command[motor] = clamp_command(applied_command[motor], limit);
            write_drive((motor_id_t)motor, applied_command[motor]);
        }
    }
    return MOTOR_CONTROL_OK;
}

float motor_control_get_test_pwm_limit(void)
{
    return test_pwm_limit;
}

motor_control_result_t motor_control_coast(motor_id_t motor)
{
    motor_control_result_t result;
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if ((unsigned int)motor >= MOTOR_COUNT) return MOTOR_CONTROL_ERROR_INVALID_MOTOR;
    result = motor_control_enable();
    if (result != MOTOR_CONTROL_OK) return result;
    target_command[motor] = 0.0F;
    applied_command[motor] = 0.0F;
    output_mode[motor] = OUTPUT_COAST;
    write_drive(motor, 0.0F);
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_brake(motor_id_t motor)
{
    motor_control_result_t result;
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if ((unsigned int)motor >= MOTOR_COUNT) return MOTOR_CONTROL_ERROR_INVALID_MOTOR;
    result = motor_control_enable();
    if (result != MOTOR_CONTROL_OK) return result;
    target_command[motor] = 0.0F;
    applied_command[motor] = 0.0F;
    output_mode[motor] = OUTPUT_BRAKE;
    /* DRV8833 brake: IN1=IN2=high. Keep nSLEEP high. */
    __HAL_TIM_SET_COMPARE(&htim1, motor_channels[motor],
                          __HAL_TIM_GET_AUTORELOAD(&htim1) + 1U);
    __HAL_TIM_SET_COMPARE(&htim3, motor_channels[motor],
                          __HAL_TIM_GET_AUTORELOAD(&htim3) + 1U);
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_coast_all(void)
{
    motor_control_result_t result;
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        result = motor_control_coast((motor_id_t)motor);
        if (result != MOTOR_CONTROL_OK) return result;
    }
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_brake_all(void)
{
    motor_control_result_t result;
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        result = motor_control_brake((motor_id_t)motor);
        if (result != MOTOR_CONTROL_OK) return result;
    }
    return MOTOR_CONTROL_OK;
}

int motor_control_is_idle(void)
{
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
        if (target_command[motor] != 0.0F || applied_command[motor] != 0.0F)
            return 0;
    return 1;
}

float motor_control_get_applied(motor_id_t motor)
{
    if ((unsigned int)motor >= MOTOR_COUNT || enabled == 0U ||
        output_mode[motor] != OUTPUT_DRIVE) return 0.0F;
    return applied_command[motor];
}

int motor_control_is_enabled(void)
{
    return enabled != 0U;
}

motor_control_result_t motor_control_update(uint32_t now_ms)
{
    if (initialized == 0U) return MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
    if (enabled == 0U) return MOTOR_CONTROL_OK;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        if (output_mode[motor] == OUTPUT_DRIVE && target_command[motor] != 0.0F &&
            (uint32_t)(now_ms - last_command_ms[motor]) > MOTOR_COMMAND_TIMEOUT_MS)
        {
            (void)motor_control_stop_all();
            system_error_raise(SYSTEM_ERROR_MOTOR_COMMAND_TIMEOUT);
            return MOTOR_CONTROL_ERROR_COMMAND_TIMEOUT;
        }
    }
    uint32_t elapsed_ms = (uint32_t)(now_ms - last_update_ms);
    last_update_ms = now_ms;
    if (elapsed_ms == 0U) return MOTOR_CONTROL_OK;
    float dt_s = (float)elapsed_ms * 0.001F;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        if (output_mode[motor] != OUTPUT_DRIVE) continue;
        float target = clamp_command(target_command[motor], test_pwm_limit);
        applied_command[motor] = ramp_step(applied_command[motor], target, dt_s);
        write_drive((motor_id_t)motor, applied_command[motor]);
    }
    return MOTOR_CONTROL_OK;
}

motor_control_result_t motor_control_stop_all(void)
{
    uint8_t was_initialized = initialized;
    /* Emergency/safety stop never waits for a ramp. */
    HAL_GPIO_WritePin(GPIOD, GPIO_PIN_5, GPIO_PIN_RESET);
    all_inputs_low();
    enabled = 0U;
    for (uint32_t motor = 0; motor < MOTOR_COUNT; ++motor)
    {
        target_command[motor] = 0.0F;
        applied_command[motor] = 0.0F;
        output_mode[motor] = OUTPUT_COAST;
    }
    return (was_initialized != 0U) ? MOTOR_CONTROL_OK
                                   : MOTOR_CONTROL_ERROR_NOT_INITIALIZED;
}
