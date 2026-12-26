#include "system_error.h"

#include "status.h"
#include "stm32f4xx_hal.h"

static volatile system_error_state_t error_state;

void system_error_init(void)
{
    system_error_clear();
}

void system_error_raise(system_error_code_t code)
{
    uint32_t now_ms;

    if (code == SYSTEM_ERROR_NONE) return;

    now_ms = HAL_GetTick();
    if (error_state.total_count == 0U)
    {
        error_state.first_code = code;
        error_state.first_timestamp_ms = now_ms;
    }

    error_state.last_code = code;
    error_state.last_timestamp_ms = now_ms;
    error_state.total_count++;

    (void)STATUS_ERROR("system error: %s (%u), count=%lu",
                          system_error_name(code), (unsigned int)code,
                          (unsigned long)error_state.total_count);
}

void system_error_clear(void)
{
    error_state.first_code = SYSTEM_ERROR_NONE;
    error_state.last_code = SYSTEM_ERROR_NONE;
    error_state.first_timestamp_ms = 0U;
    error_state.last_timestamp_ms = 0U;
    error_state.total_count = 0U;
}

system_error_state_t system_error_get_state(void)
{
    system_error_state_t snapshot;

    snapshot.first_code = error_state.first_code;
    snapshot.last_code = error_state.last_code;
    snapshot.first_timestamp_ms = error_state.first_timestamp_ms;
    snapshot.last_timestamp_ms = error_state.last_timestamp_ms;
    snapshot.total_count = error_state.total_count;
    return snapshot;
}

const char *system_error_name(system_error_code_t code)
{
    switch (code)
    {
    case SYSTEM_ERROR_NONE:                  return "NONE";
    case SYSTEM_ERROR_FATAL:                 return "FATAL";
    case SYSTEM_ERROR_MOTOR_INIT:            return "MOTOR_INIT";
    case SYSTEM_ERROR_ENCODER_INIT:          return "ENCODER_INIT";
    case SYSTEM_ERROR_MOTOR_COMMAND_TIMEOUT: return "MOTOR_COMMAND_TIMEOUT";
    case SYSTEM_ERROR_IMU_INIT:              return "IMU_INIT";
    default:                                 return "UNKNOWN";
    }
}
