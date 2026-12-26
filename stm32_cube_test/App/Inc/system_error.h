#ifndef SYSTEM_ERROR_H
#define SYSTEM_ERROR_H

#include <stdint.h>

typedef enum
{
    SYSTEM_ERROR_NONE = 0,
    SYSTEM_ERROR_FATAL,
    SYSTEM_ERROR_MOTOR_INIT,
    SYSTEM_ERROR_ENCODER_INIT,
    SYSTEM_ERROR_MOTOR_COMMAND_TIMEOUT,
    SYSTEM_ERROR_IMU_INIT /* non-fatal: MPU6050 not found at boot */
} system_error_code_t;

typedef struct
{
    system_error_code_t first_code;
    system_error_code_t last_code;
    uint32_t first_timestamp_ms;
    uint32_t last_timestamp_ms;
    uint32_t total_count;
} system_error_state_t;

void system_error_init(void);
void system_error_raise(system_error_code_t code);
void system_error_clear(void);
system_error_state_t system_error_get_state(void);
const char *system_error_name(system_error_code_t code);

#endif
