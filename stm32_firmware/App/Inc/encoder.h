#ifndef ENCODER_H
#define ENCODER_H

#include "motor_control.h"

void encoder_init(void);
void encoder_update(float dt_s);
float encoder_get_speed_mps(motor_id_t motor);

#endif
