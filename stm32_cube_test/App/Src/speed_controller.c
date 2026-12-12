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
        .encoder_motor = MOTOR_REAR_LEFT,
        .kp = SPEED_CONTROLLER_DEFAULT_KP,
        .ki = SPEED_CONTROLLER_DEFAULT_KI
    };
    pair->right = (speed_controller_t){
        .front_motor = MOTOR_FRONT_RIGHT,
        .rear_motor = MOTOR_REAR_RIGHT,
        .encoder_motor = MOTOR_REAR_RIGHT,
        .kp = SPEED_CONTROLLER_DEFAULT_KP,
        .ki = SPEED_CONTROLLER_DEFAULT_KI
    };
    pair->period_ms = SPEED_CONTROLLER_DEFAULT_PERIOD_MS;
    pair->last_update_ms = 0U;
    pair->schedule_started = 0U;
    pair->enabled = 0U;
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
    if (state == 0 || !isfinite(target_rpm) ||
        fabsf(target_rpm) > SPEED_CONTROLLER_MAX_TARGET_RPM) return -1;
    if (target_rpm != state->target_rpm) state->integral = 0.0F;
    state->target_rpm = target_rpm;
    return 0;
}

int speed_controller_set_kp(speed_controller_pair_t *pair, speed_side_t side, float kp)
{
    speed_controller_t *state = side_state(pair, side);
    if (state == 0 || !isfinite(kp) || kp < 0.0F || kp > SPEED_CONTROLLER_MAX_KP)
        return -1;
    state->kp = kp;
    return 0;
}

int speed_controller_set_ki(speed_controller_pair_t *pair, speed_side_t side, float ki)
{
    speed_controller_t *state = side_state(pair, side);
    if (state == 0 || !isfinite(ki) || ki < 0.0F || ki > SPEED_CONTROLLER_MAX_KI)
        return -1;
    state->ki = ki;
    if (ki == 0.0F) state->integral = 0.0F;
    return 0;
}

void speed_controller_set_enabled(speed_controller_pair_t *pair, int enabled)
{
    if (pair == 0) return;
    pair->enabled = (enabled != 0) ? 1U : 0U;
    pair->left.pwm_output = 0.0F;
    pair->right.pwm_output = 0.0F;
    pair->left.integral = 0.0F;
    pair->right.integral = 0.0F;
}

int speed_controller_is_enabled(const speed_controller_pair_t *pair)
{
    return (pair != 0 && pair->enabled != 0U) ? 1 : 0;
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

static float update_side(speed_controller_t *state, float dt_s, float output_limit)
{
    float error;
    float feedforward;
    float proposed_integral;
    float proposed_output;

    if (state->target_rpm == 0.0F)
    {
        state->integral = 0.0F;
        return 0.0F;
    }
    error = state->target_rpm - state->measured_rpm;
    /* One measured four-wheel operating point: 84% produced about 83 RPM.
     * Interpolate toward zero; do not extrapolate beyond this point. */
    feedforward = copysignf(SPEED_CONTROLLER_FF_PWM *
                           fminf(fabsf(state->target_rpm) /
                                 SPEED_CONTROLLER_FF_RPM, 1.0F),
                           state->target_rpm);
    proposed_integral = state->integral + state->ki * error * dt_s;
    if (proposed_integral > SPEED_CONTROLLER_MAX_I_PWM)
        proposed_integral = SPEED_CONTROLLER_MAX_I_PWM;
    if (proposed_integral < -SPEED_CONTROLLER_MAX_I_PWM)
        proposed_integral = -SPEED_CONTROLLER_MAX_I_PWM;
    proposed_output = feedforward + state->kp * error + proposed_integral;
    /* Do not wind up while the requested PWM is beyond the actual cap. */
    if (!((proposed_output > output_limit && error > 0.0F) ||
          (proposed_output < -output_limit && error < 0.0F)))
        state->integral = proposed_integral;
    return fmaxf(-output_limit,
                 fminf(feedforward + state->kp * error + state->integral,
                       output_limit));
}

int speed_controller_update_pi(speed_controller_pair_t *pair, float dt_s,
                               float output_limit)
{
    speed_controller_t *left;
    speed_controller_t *right;
    if (pair == 0 || !isfinite(dt_s) || dt_s <= 0.0F || dt_s > 0.1F ||
        !isfinite(output_limit) || output_limit < 0.0F || output_limit > 1.0F)
        return -1;
    left = &pair->left;
    right = &pair->right;
    if (pair->enabled == 0U)
    {
        left->pwm_output = 0.0F;
        right->pwm_output = 0.0F;
        return 0;
    }
    if (!isfinite(left->target_rpm) || !isfinite(left->measured_rpm) ||
        !isfinite(left->kp) || !isfinite(left->ki) ||
        !isfinite(left->integral) || !isfinite(right->target_rpm) ||
        !isfinite(right->measured_rpm) || !isfinite(right->kp) ||
        !isfinite(right->ki) || !isfinite(right->integral))
    {
        speed_controller_set_enabled(pair, 0);
        return -1;
    }
    left->pwm_output = update_side(left, dt_s, output_limit);
    right->pwm_output = update_side(right, dt_s, output_limit);
    return 0;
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
