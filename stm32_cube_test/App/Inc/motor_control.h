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

void motor_control_init(void);
void motor_control_set_normalized(motor_id_t motor, float command);
void motor_control_stop_all(void);

#endif
