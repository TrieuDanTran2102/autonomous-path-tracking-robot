#include "motor_control.h"

void motor_control_init(void)
{
    /* TODO: bind timer PWM channels and direction GPIO pins. */
}

void motor_control_set_normalized(motor_id_t motor, float command)
{
    (void)motor;
    (void)command;
    /* TODO: clamp to [-1, 1], apply direction normalization and set PWM. */
}

void motor_control_stop_all(void)
{
    /* TODO: force every PWM output to zero and disable the driver if available. */
}
