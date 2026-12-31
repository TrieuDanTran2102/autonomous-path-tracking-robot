#ifndef ROBOT_MOTION_H
#define ROBOT_MOTION_H

#include <stdint.h>

/*
 * Public high-level motion API.
 *
 * Open-loop motion uses the calibrated per-wheel duty values owned by the
 * motor console. The rear-speed API below uses rear encoders and P control.
 * The application must keep calling motor_console_process() so the selected
 * motion is refreshed and the normal PWM ramp remains active.
 */

typedef enum
{
    ROBOT_OK = 0,
    ROBOT_ERROR_NOT_INITIALIZED = -1,
    ROBOT_ERROR_DRIVER_NOT_ENABLED = -2,
    ROBOT_ERROR_MOTOR_COMMAND = -3,
    ROBOT_ERROR_INVALID_STATE = -4,
    ROBOT_ERROR_INVALID_ARGUMENT = -5
} robot_result_t;

const char *robot_result_name(robot_result_t result);

/* Individual wheels and useful wheel groups. */
robot_result_t robot_start_rear_pair(void);
robot_result_t robot_start_rear_left(void);
robot_result_t robot_start_rear_right(void);
robot_result_t robot_start_front_left(void);
robot_result_t robot_start_front_right(void);
robot_result_t robot_start_left_group(void);
robot_result_t robot_start_right_group(void);

/* Complete robot maneuvers. */
robot_result_t robot_forward(void);
robot_result_t robot_reverse(void);
robot_result_t robot_turn_left(void);
robot_result_t robot_turn_right(void);
robot_result_t robot_rotate_left(void);
robot_result_t robot_rotate_right(void);

/* Temporary duty for one wheel (motor_id_t order, 0..100 %), set by the Pi.
 * It replaces the console duty until STOP, a console motion/duty command or an
 * onboard route, so a Pi run never changes the duties saved for the console. */
robot_result_t robot_set_wheel_duty_percent(uint8_t wheel, uint8_t percent);

/* Stop modes. */
robot_result_t robot_stop(void);
robot_result_t robot_ramp_stop(void);
robot_result_t robot_coast(void);
robot_result_t robot_brake(void);

/* Rear-encoder P speed control. Each rear encoder supplies feedback for its
 * entire side: the left output drives FL/RL and the right output drives FR/RR.
 * These are in-firmware C functions. The planned USART3 handlers for the
 * Raspberry Pi will call the target, enable/disable, and status functions.
 */
typedef struct
{
    float left_target_rpm;
    float right_target_rpm;
    float left_rpm;           /* latest raw RL encoder RPM */
    float right_rpm;          /* latest raw RR encoder RPM */
    float left_filtered_rpm;  /* filtered RPM used by the P controller */
    float right_filtered_rpm;
    float left_kp;
    float right_kp;
    float left_pwm;
    float right_pwm;
    uint8_t enabled;
    uint8_t pwm_limit_percent;
} robot_rear_speed_status_t;

/* Setting targets does not start the motors. Both values must be within
 * -500..500 RPM and are validated before either side is changed. */
robot_result_t robot_set_rear_speed_targets(float left_rpm, float right_rpm);
robot_result_t robot_enable_rear_speed_control(void);
/* Same Kp on both sides, 0 < kp <= SPEED_CONTROLLER_MAX_KP; works while running. */
robot_result_t robot_set_rear_speed_kp(float kp);
robot_result_t robot_disable_rear_speed_control(void);
robot_result_t robot_get_rear_speed_status(robot_rear_speed_status_t *status);

#endif
