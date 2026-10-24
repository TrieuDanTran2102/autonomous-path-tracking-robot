#include "speed_controller.h"

#include <math.h>

static speed_controller_t *side_state(speed_controller_pair_t *pair, speed_side_t side)
{
    if (pair == 0) return 0;
    if (side == SPEED_SIDE_LEFT) return &pair->left;
    if (side == SPEED_SIDE_RIGHT) return &pair->right;
    return 0;
}

void speed_controller_pair_init(speed_controller_pair_t *pair)
{
    if (pair == 0) return;
    pair->left = (speed_controller_t){
        .front_motor = MOTOR_FRONT_LEFT,
        .rear_motor = MOTOR_REAR_LEFT,
        .encoder_motor = MOTOR_REAR_LEFT
    };
    pair->right = (speed_controller_t){
        .front_motor = MOTOR_FRONT_RIGHT,
        .rear_motor = MOTOR_REAR_RIGHT,
        .encoder_motor = MOTOR_REAR_RIGHT
    };
    pair->period_ms = SPEED_CONTROLLER_DEFAULT_PERIOD_MS;
    pair->last_update_ms = 0U;
    pair->schedule_started = 0U;
}

const speed_controller_t *speed_controller_get(const speed_controller_pair_t *pair,
                                               speed_side_t side)
{
    if (pair == 0) return 0;
    if (side == SPEED_SIDE_LEFT) return &pair->left;
    if (side == SPEED_SIDE_RIGHT) return &pair->right;
    return 0;
}

int speed_controller_set_target(speed_controller_pair_t *pair, speed_side_t side,
                                float target_rpm)
{
    speed_controller_t *state = side_state(pair, side);
    if (state == 0 || !isfinite(target_rpm)) return -1;
    state->target_rpm = target_rpm;
    return 0;
}

int speed_controller_set_feedback(speed_controller_pair_t *pair, speed_side_t side,
                                  float measured_rpm)
{
    speed_controller_t *state = side_state(pair, side);
    if (state == 0 || !isfinite(measured_rpm)) return -1;
    state->measured_rpm = measured_rpm;
    return 0;
}

int speed_controller_set_period_ms(speed_controller_pair_t *pair, uint32_t period_ms)
{
    if ((pair == 0) || (period_ms < SPEED_CONTROLLER_MIN_PERIOD_MS) ||
        (period_ms > SPEED_CONTROLLER_MAX_PERIOD_MS))
        return -1;
    pair->period_ms = period_ms;
    /* Start a full new period after the setting changes. */
    pair->last_update_ms = 0U;
    pair->schedule_started = 0U;
    return 0;
}

uint32_t speed_controller_get_period_ms(const speed_controller_pair_t *pair)
{
    return pair != 0 ? pair->period_ms : 0U;
}

void speed_controller_start(speed_controller_pair_t *pair, uint32_t now_ms)
{
    if (pair != 0)
    {
        pair->last_update_ms = now_ms;
        pair->schedule_started = 1U;
    }
}

int speed_controller_update_due(speed_controller_pair_t *pair, uint32_t now_ms)
{
    uint32_t elapsed_ms;
    uint32_t elapsed_periods;
    if ((pair == 0) || (pair->period_ms == 0U)) return 0;
    if (pair->schedule_started == 0U)
    {
        pair->last_update_ms = now_ms;
        pair->schedule_started = 1U;
        return 0;
    }
    elapsed_ms = (uint32_t)(now_ms - pair->last_update_ms);
    if (elapsed_ms < pair->period_ms) return 0;
    elapsed_periods = elapsed_ms / pair->period_ms;
    pair->last_update_ms += elapsed_periods * pair->period_ms;
    return 1;
}

int speed_controller_reset(speed_controller_pair_t *pair, speed_side_t side)
{
    speed_controller_t *state = side_state(pair, side);
    if (state == 0) return -1;
    state->target_rpm = 0.0F;
    state->measured_rpm = 0.0F;
    state->integral = 0.0F;
    state->pwm_output = 0.0F;
    return 0;
}
