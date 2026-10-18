#ifndef ENCODER_H
#define ENCODER_H

#include "motor_control.h"
#include <stdint.h>

/* Only MOTOR_REAR_LEFT (TIM2) and MOTOR_REAR_RIGHT (TIM4) have encoders. */
int encoder_init(void);
void encoder_update(float dt_s);
/* Configure measured TIM counts per OUTPUT shaft revolution in TI12 mode. */
int encoder_set_counts_per_wheel_rev(motor_id_t motor, float counts);
int encoder_set_wheel_diameter_m(float diameter_m);
void encoder_set_inverted(motor_id_t motor, int inverted);
int32_t encoder_get_delta_counts(motor_id_t motor);
int64_t encoder_get_total_counts(motor_id_t motor);
float encoder_get_rpm(motor_id_t motor);
float encoder_get_speed_mps(motor_id_t motor);

#endif
