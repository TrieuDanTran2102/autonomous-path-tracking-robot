#include "encoder.h"
#include "main.h"
#include <math.h>

extern TIM_HandleTypeDef htim2;
extern TIM_HandleTypeDef htim4;

typedef struct
{
    TIM_HandleTypeDef *timer;
    uint32_t previous;
    int32_t delta;
    int64_t total;
    float counts_per_rev;
    float rpm;
    float control_filtered_rpm;
    float filtered_rpm;
    uint8_t inverted;
    uint8_t filter_initialized;
    uint8_t control_filter_initialized;
} encoder_state_t;

static encoder_state_t rear_left;
static encoder_state_t rear_right;

/* Bench 2026-12-28: the encoder cables are crossed. The left wheel's encoder is on PD12/PD13
 * (TIM4, 16-bit) and the right wheel's is on PA0/PA1 (TIM2, 32-bit); the PWM and the motors are
 * on the correct sides. Without this swap the left/right speed loops read each other's wheel,
 * which is positive feedback and runs one side to 100%. Remove the swap (and flip the
 * encoder_set_inverted flags in app_main.c back) if the cables are ever moved to match the
 * table in App/README.md. */
#define REAR_LEFT_TIMER   (&htim4)
#define REAR_LEFT_IS_16_BIT   1U
#define REAR_RIGHT_TIMER  (&htim2)
#define REAR_RIGHT_IS_16_BIT  0U
static float wheel_diameter_m;
static uint8_t initialized;

static encoder_state_t *state_for(motor_id_t motor)
{
    if (motor == MOTOR_REAR_LEFT) return &rear_left;
    if (motor == MOTOR_REAR_RIGHT) return &rear_right;
    return 0;
}

int encoder_init(void)
{
    initialized = 0U;
    rear_left.timer = REAR_LEFT_TIMER;
    rear_right.timer = REAR_RIGHT_TIMER;
    __HAL_TIM_SET_COUNTER(&htim2, 0U);
    __HAL_TIM_SET_COUNTER(&htim4, 0U);
    rear_left.previous = 0U;
    rear_right.previous = 0U;
    rear_left.delta = rear_right.delta = 0;
    rear_left.total = rear_right.total = 0;
    rear_left.rpm = rear_right.rpm = 0.0F;
    rear_left.control_filtered_rpm = rear_right.control_filtered_rpm = 0.0F;
    rear_left.filtered_rpm = rear_right.filtered_rpm = 0.0F;
    rear_left.filter_initialized = rear_right.filter_initialized = 0U;
    rear_left.control_filter_initialized = rear_right.control_filter_initialized = 0U;

    if (HAL_TIM_Encoder_Start(&htim2, TIM_CHANNEL_ALL) != HAL_OK ||
        HAL_TIM_Encoder_Start(&htim4, TIM_CHANNEL_ALL) != HAL_OK) return -1;

    initialized = 1U;
    return 0;
}

static void update_one(encoder_state_t *state, float dt_s, uint8_t is_16_bit)
{
    uint32_t current = __HAL_TIM_GET_COUNTER(state->timer);
    int32_t delta;
    if (is_16_bit != 0U)
        delta = (int16_t)(uint16_t)(current - state->previous);
    else
        delta = (int32_t)(uint32_t)(current - state->previous);

    state->previous = current;
    if (state->inverted != 0U) delta = -delta;
    state->delta = delta;
    state->total += delta;
    state->rpm = (state->counts_per_rev > 0.0F)
        ? ((float)delta * 60.0F) / (state->counts_per_rev * dt_s)
        : 0.0F;
    if (state->control_filter_initialized == 0U)
    {
        state->control_filtered_rpm = state->rpm;
        state->control_filter_initialized = 1U;
    }
    else
    {
        state->control_filtered_rpm += ENCODER_SPEED_EMA_ALPHA *
                                       (state->rpm - state->control_filtered_rpm);
    }
}

void encoder_update(float dt_s)
{
    if (initialized == 0U || !isfinite(dt_s) || dt_s <= 0.0F) return;
    update_one(&rear_left, dt_s, REAR_LEFT_IS_16_BIT);
    update_one(&rear_right, dt_s, REAR_RIGHT_IS_16_BIT);
}

int encoder_set_counts_per_wheel_rev(motor_id_t motor, float counts)
{
    encoder_state_t *state = state_for(motor);
    if (state == 0 || !isfinite(counts) || counts <= 0.0F) return -1;
    state->counts_per_rev = counts;
    return 0;
}

int encoder_set_wheel_diameter_m(float diameter_m)
{
    if (!isfinite(diameter_m) || diameter_m <= 0.0F) return -1;
    wheel_diameter_m = diameter_m;
    return 0;
}

void encoder_set_inverted(motor_id_t motor, int inverted)
{
    encoder_state_t *state = state_for(motor);
    if (state != 0) state->inverted = (inverted != 0) ? 1U : 0U;
}

int32_t encoder_get_delta_counts(motor_id_t motor)
{
    encoder_state_t *state = state_for(motor);
    return state != 0 ? state->delta : 0;
}

int64_t encoder_get_total_counts(motor_id_t motor)
{
    encoder_state_t *state = state_for(motor);
    return state != 0 ? state->total : 0;
}

float encoder_get_rpm(motor_id_t motor)
{
    encoder_state_t *state = state_for(motor);
    return state != 0 ? state->rpm : 0.0F;
}

float encoder_get_filtered_rpm(motor_id_t motor)
{
    encoder_state_t *state = state_for(motor);
    return state != 0 ? state->control_filtered_rpm : 0.0F;
}

float encoder_get_speed_mps(motor_id_t motor)
{
    /* wheel_diameter_m and CPR must be set before this is meaningful. */
    return encoder_rpm_to_speed_mps(encoder_get_rpm(motor));
}

float encoder_counts_to_rpm(motor_id_t motor, int32_t counts, float dt_s)
{
    encoder_state_t *state = state_for(motor);
    if ((state == 0) || !isfinite(dt_s) || (dt_s <= 0.0F) ||
        !isfinite(state->counts_per_rev) || (state->counts_per_rev <= 0.0F))
        return 0.0F;
    return ((float)counts * 60.0F) / (state->counts_per_rev * dt_s);
}

float encoder_counts_to_speed_mps(motor_id_t motor, int32_t counts, float dt_s)
{
    return encoder_rpm_to_speed_mps(encoder_counts_to_rpm(motor, counts, dt_s));
}

float encoder_filter_rpm(motor_id_t motor, float raw_rpm)
{
    encoder_state_t *state = state_for(motor);
    if ((state == 0) || !isfinite(raw_rpm)) return 0.0F;
    if (state->filter_initialized == 0U)
    {
        state->filtered_rpm = raw_rpm;
        state->filter_initialized = 1U;
    }
    else
    {
        state->filtered_rpm += ENCODER_SPEED_EMA_ALPHA *
                               (raw_rpm - state->filtered_rpm);
    }
    return state->filtered_rpm;
}

float encoder_rpm_to_rad_s(float rpm)
{
    if (!isfinite(rpm)) return 0.0F;
    return rpm * (2.0F * 3.14159265F / 60.0F);
}

float encoder_rpm_to_speed_mps(float rpm)
{
    if (!isfinite(rpm) || !isfinite(wheel_diameter_m) ||
        (wheel_diameter_m <= 0.0F)) return 0.0F;
    return rpm * (3.14159265F * wheel_diameter_m / 60.0F);
}
