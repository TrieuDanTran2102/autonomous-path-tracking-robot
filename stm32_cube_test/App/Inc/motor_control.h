#ifndef MOTOR_CONTROL_H
#define MOTOR_CONTROL_H

#include <stdint.h>

typedef enum
{
    MOTOR_FRONT_LEFT = 0,
    MOTOR_FRONT_RIGHT,
    MOTOR_REAR_LEFT,
    MOTOR_REAR_RIGHT,
    MOTOR_COUNT
} motor_id_t;

typedef enum
{
    MOTOR_CONTROL_OK = 0,
    MOTOR_CONTROL_ERROR_NOT_INITIALIZED = -1,
    MOTOR_CONTROL_ERROR_INVALID_MOTOR = -2,
    MOTOR_CONTROL_ERROR_INVALID_ARGUMENT = -3,
    MOTOR_CONTROL_ERROR_NOT_ENABLED = -4,
    MOTOR_CONTROL_ERROR_PWM_START = -5,
    MOTOR_CONTROL_ERROR_COMMAND_TIMEOUT = -6
} motor_control_result_t;

const char *motor_control_result_name(motor_control_result_t result);

/* PWM starts at 0 and both drivers remain asleep. */
motor_control_result_t motor_control_init(void);
/* Wire PD5 to nSLEEP on BOTH DRV8833 boards (with a hardware pull-down). */
motor_control_result_t motor_control_enable(void);
motor_control_result_t motor_control_set_inverted(motor_id_t motor, int inverted);
/* Commands are ramped in motor_control_update(); zero ramps to coast. */
motor_control_result_t motor_control_set_normalized(motor_id_t motor, float command);
/* Signed logical commands: positive = forward, negative = reverse.
 * Separate front/rear values preserve each wheel's calibrated duty.
 */
motor_control_result_t motor_control_set_left_group(float front_command, float rear_command);
motor_control_result_t motor_control_set_right_group(float front_command, float rear_command);
/* Runtime test cap in [0, 1]. Default 1 preserves calibrated normal duty.
 * Lowering the cap clamps already-applied PWM immediately. Returns 0 on success.
 */
motor_control_result_t motor_control_set_test_pwm_limit(float limit);
float motor_control_get_test_pwm_limit(void);
/* DRV8833: coast = IN1/IN2 0/0; brake = 1/1; driver stays awake. */
motor_control_result_t motor_control_coast(motor_id_t motor);
motor_control_result_t motor_control_brake(motor_id_t motor);
motor_control_result_t motor_control_coast_all(void);
motor_control_result_t motor_control_brake_all(void);
int motor_control_is_idle(void);
/* Signed logical PWM now on the driver, after ramp and cap; 0 if not driving. */
float motor_control_get_applied(motor_id_t motor);
int motor_control_is_enabled(void);
/* Call from the main loop. A stale command disables both drivers. */
motor_control_result_t motor_control_update(uint32_t now_ms);
/* Immediate emergency stop: inputs low and nSLEEP low; bypasses the ramp. */
motor_control_result_t motor_control_stop_all(void);

#endif
