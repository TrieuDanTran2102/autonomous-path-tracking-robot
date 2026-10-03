#include "encoder.h"

void encoder_init(void)
{
    /* TODO: bind quadrature timers and reset counters. */
}

void encoder_update(float dt_s)
{
    (void)dt_s;
    /* TODO: convert counter delta to wheel speed using calibrated PPR. */
}

float encoder_get_speed_mps(motor_id_t motor)
{
    (void)motor;
    return 0.0F;
}
