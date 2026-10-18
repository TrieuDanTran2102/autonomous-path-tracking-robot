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
void motor_control_set_normalized(motor_id_t motor, float command);
/* Call from the main loop. A stale command disables both drivers. */
void motor_control_update(uint32_t now_ms);
void motor_control_stop_all(void);

#endif
