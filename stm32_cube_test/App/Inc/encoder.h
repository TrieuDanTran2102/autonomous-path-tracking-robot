#ifndef ENCODER_H
#define ENCODER_H

#include "motor_control.h"
#include <stdint.h>

#define ENCODER_SPEED_EMA_ALPHA 0.20F

/* Only MOTOR_REAR_LEFT (TIM4) and MOTOR_REAR_RIGHT (TIM2) have encoders; the cables are crossed, see encoder.c. */
int encoder_init(void);
void encoder_update(float dt_s);
/* Configure measured TIM counts per OUTPUT shaft revolution in TI12 mode. */
int encoder_set_counts_per_wheel_rev(motor_id_t motor, float counts);
int encoder_set_wheel_diameter_m(float diameter_m);
void encoder_set_inverted(motor_id_t motor, int inverted);
int32_t encoder_get_delta_counts(motor_id_t motor);
int64_t encoder_get_total_counts(motor_id_t motor);
float encoder_get_rpm(motor_id_t motor);
/* EMA feedback updated every encoder sampling period; used by the P loop. */
float encoder_get_filtered_rpm(motor_id_t motor);
float encoder_get_speed_mps(motor_id_t motor);
/* Convert a count delta measured over dt_s using the configured CPR/diameter. */
float encoder_counts_to_rpm(motor_id_t motor, int32_t counts, float dt_s);
float encoder_counts_to_speed_mps(motor_id_t motor, int32_t counts, float dt_s);
/* Apply the firmware speed EMA to one raw report-window RPM sample. */
float encoder_filter_rpm(motor_id_t motor, float raw_rpm);
float encoder_rpm_to_rad_s(float rpm);
float encoder_rpm_to_speed_mps(float rpm);

#endif
