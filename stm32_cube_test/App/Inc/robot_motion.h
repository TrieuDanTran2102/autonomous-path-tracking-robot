#ifndef ROBOT_MOTION_H
#define ROBOT_MOTION_H

/*
 * Public high-level motion API.
 *
 * These functions use the calibrated per-wheel duty values owned by the motor
 * console. The application must keep calling motor_console_process() so the
 * selected motion is refreshed and the normal PWM ramp remains active.
 */

typedef enum
{
    ROBOT_OK = 0,
    ROBOT_ERROR_NOT_INITIALIZED = -1,
    ROBOT_ERROR_DRIVER_NOT_ENABLED = -2,
    ROBOT_ERROR_MOTOR_COMMAND = -3,
    ROBOT_ERROR_INVALID_STATE = -4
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

/* Stop modes. */
robot_result_t robot_stop(void);
robot_result_t robot_ramp_stop(void);
robot_result_t robot_coast(void);
robot_result_t robot_brake(void);

#endif
