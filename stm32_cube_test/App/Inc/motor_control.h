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

/* 0 on success; PWM starts at 0 and both drivers remain asleep. */
int motor_control_init(void);
/* Wire PD5 to nSLEEP on BOTH DRV8833 boards (with a hardware pull-down). */
void motor_control_enable(void);
void motor_control_set_inverted(motor_id_t motor, int inverted);
/* Commands are ramped in motor_control_update(); zero ramps to coast. */
void motor_control_set_normalized(motor_id_t motor, float command);
/* Signed logical commands: positive = forward, negative = reverse.
 * Separate front/rear values preserve each wheel's calibrated duty.
 */
void motor_control_set_left_group(float front_command, float rear_command);
void motor_control_set_right_group(float front_command, float rear_command);
/* Runtime test cap in [0, 1]. Default 1 preserves calibrated normal duty.
 * Lowering the cap clamps already-applied PWM immediately. Returns 0 on success.
 */
int motor_control_set_test_pwm_limit(float limit);
float motor_control_get_test_pwm_limit(void);
/* DRV8833: coast = IN1/IN2 0/0; brake = 1/1; driver stays awake. */
void motor_control_coast(motor_id_t motor);
void motor_control_brake(motor_id_t motor);
void motor_control_coast_all(void);
void motor_control_brake_all(void);
int motor_control_is_idle(void);
int motor_control_is_enabled(void);
/* Call from the main loop. A stale command disables both drivers. */
void motor_control_update(uint32_t now_ms);
/* Immediate emergency stop: inputs low and nSLEEP low; bypasses the ramp. */
void motor_control_stop_all(void);

#endif
