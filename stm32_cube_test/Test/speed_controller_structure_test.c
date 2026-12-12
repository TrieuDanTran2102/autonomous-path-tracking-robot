#include "speed_controller.h"

#include <assert.h>
#include <math.h>
#include <stdio.h>

int main(void)
{
    speed_controller_pair_t pair;
    const speed_controller_t *left;
    const speed_controller_t *right;

    speed_controller_pair_init(&pair);
    left = speed_controller_get(&pair, SPEED_SIDE_LEFT);
    right = speed_controller_get(&pair, SPEED_SIDE_RIGHT);
    assert(left != 0 && right != 0 && left != right);
    assert(left->front_motor == MOTOR_FRONT_LEFT);
    assert(left->rear_motor == MOTOR_REAR_LEFT);
    assert(left->encoder_motor == MOTOR_REAR_LEFT);
    assert(right->front_motor == MOTOR_FRONT_RIGHT);
    assert(right->rear_motor == MOTOR_REAR_RIGHT);
    assert(right->encoder_motor == MOTOR_REAR_RIGHT);
    assert(left->target_rpm == 0.0F && right->target_rpm == 0.0F);
    assert(speed_controller_get_period_ms(&pair) == SPEED_CONTROLLER_DEFAULT_PERIOD_MS);
    speed_controller_start(&pair, 0U);
    assert(speed_controller_update_due(&pair, 9U) == 0);
    assert(speed_controller_update_due(&pair, 10U) == 1);

    assert(speed_controller_set_period_ms(&pair, 20U) == 0);
    assert(speed_controller_get_period_ms(&pair) == 20U);
    speed_controller_start(&pair, 100U);
    assert(speed_controller_update_due(&pair, 119U) == 0);
    assert(speed_controller_update_due(&pair, 120U) == 1);
    assert(speed_controller_update_due(&pair, 160U) == 1);
    assert(speed_controller_set_period_ms(&pair, 9U) == -1);
    assert(speed_controller_set_period_ms(&pair, 101U) == -1);

    assert(speed_controller_set_target(&pair, SPEED_SIDE_LEFT, 100.0F) == 0);
    assert(speed_controller_set_feedback(&pair, SPEED_SIDE_LEFT, 80.0F) == 0);
    assert(speed_controller_set_target(&pair, SPEED_SIDE_RIGHT, -50.0F) == 0);
    assert(left->target_rpm == 100.0F && left->measured_rpm == 80.0F);
    assert(right->target_rpm == -50.0F && right->measured_rpm == 0.0F);
    assert(speed_controller_set_feedback(&pair, SPEED_SIDE_RIGHT, -40.0F) == 0);
    assert(speed_controller_set_kp(&pair, SPEED_SIDE_LEFT, 0.010F) == 0);
    assert(speed_controller_set_kp(&pair, SPEED_SIDE_RIGHT, 0.020F) == 0);
    speed_controller_set_enabled(&pair, 1);
    assert(speed_controller_is_enabled(&pair) == 1);
    assert(speed_controller_update_pi(&pair, 0.02F, 1.0F) == 0);
    assert(left->pwm_output == 1.0F);
    assert(fabsf(right->pwm_output - (-0.7060F)) < 0.001F);
    assert(speed_controller_set_feedback(&pair, SPEED_SIDE_LEFT, -100.0F) == 0);
    assert(speed_controller_update_pi(&pair, 0.02F, 0.8F) == 0);
    assert(left->pwm_output == 0.8F);  /* Respects the physical PWM cap. */
    assert(left->integral == 0.0F);

    assert(speed_controller_set_target(&pair, SPEED_SIDE_LEFT, 20.0F) == 0);
    assert(speed_controller_set_feedback(&pair, SPEED_SIDE_LEFT, 0.0F) == 0);
    assert(speed_controller_set_kp(&pair, SPEED_SIDE_LEFT, 0.0F) == 0);
    assert(speed_controller_set_ki(&pair, SPEED_SIDE_LEFT, 0.010F) == 0);
    for (int i = 0; i < 20; ++i)
        assert(speed_controller_update_pi(&pair, 0.1F, 1.0F) == 0);
    assert(fabsf(left->integral - SPEED_CONTROLLER_MAX_I_PWM) < 0.0001F);
    speed_controller_set_enabled(&pair, 0);
    assert(left->integral == 0.0F);
    speed_controller_set_enabled(&pair, 1);
    for (int i = 0; i < 20; ++i)
        assert(speed_controller_update_pi(&pair, 0.1F, 0.25F) == 0);
    assert(left->integral < 0.05F);  /* Anti-windup at the output cap. */
    assert(left->pwm_output <= 0.25F);
    assert(speed_controller_set_target(&pair, SPEED_SIDE_LEFT, 0.0F) == 0);
    assert(speed_controller_update_pi(&pair, 0.1F, 1.0F) == 0);
    assert(left->integral == 0.0F && left->pwm_output == 0.0F);
    speed_controller_set_enabled(&pair, 0);
    assert(speed_controller_is_enabled(&pair) == 0 && left->pwm_output == 0.0F);
    assert(speed_controller_set_kp(&pair, SPEED_SIDE_LEFT, -0.001F) == -1);
    assert(speed_controller_set_kp(&pair, SPEED_SIDE_LEFT, 0.051F) == -1);
    assert(speed_controller_set_ki(&pair, SPEED_SIDE_LEFT, -0.001F) == -1);
    assert(speed_controller_set_ki(&pair, SPEED_SIDE_LEFT, 0.011F) == -1);
    assert(speed_controller_reset(&pair, SPEED_SIDE_LEFT) == 0);
    assert(left->target_rpm == 0.0F && left->measured_rpm == 0.0F);
    assert(right->target_rpm == -50.0F && right->measured_rpm == -40.0F);
    assert(left->encoder_motor == MOTOR_REAR_LEFT);

    assert(speed_controller_set_target(&pair, SPEED_SIDE_COUNT, 20.0F) == -1);
    assert(speed_controller_set_feedback(&pair, SPEED_SIDE_LEFT, NAN) == -1);
    assert(speed_controller_get(&pair, SPEED_SIDE_COUNT) == 0);
    assert(speed_controller_reset(0, SPEED_SIDE_LEFT) == -1);
    puts("independent speed-controller structure checks passed");
    return 0;
}
