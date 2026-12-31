/* Dispatch of CMD_SET_WHEEL_DUTY through the real motor_cmd.c and motor stack. */
#include <assert.h>
#include <math.h>
#include <stdarg.h>
#include <string.h>
#include "../App/Src/motor_cmd.c"
#include "motor_console.h"
#include "encoder.h"
#include "mpu6050.h"
#include "system_error.h"
#include "stm32f4xx_hal.h"

TIM_HandleTypeDef htim1 = { .arr = 999U }, htim3 = { .arr = 999U };
GPIO_TypeDef mock_gpio;
static uint32_t now;
static UART_HandleTypeDef uart;
static DMA_HandleTypeDef dma;
static link_state_t link = LINK_ACTIVE;
static uint32_t ack_code, ack_value;

uint32_t HAL_GetTick(void) { return now; }
int HAL_TIM_PWM_Start(TIM_HandleTypeDef *t, uint32_t c) { (void)t; (void)c; return HAL_OK; }
void HAL_GPIO_WritePin(GPIO_TypeDef *p, uint32_t n, uint32_t s) { (void)p; (void)n; (void)s; }
int HAL_UART_Receive_DMA(UART_HandleTypeDef *u, uint8_t *d, uint16_t n)
{ (void)d; dma.counter = n; u->hdmarx = &dma; return HAL_OK; }
int64_t encoder_get_total_counts(motor_id_t m) { (void)m; return 0; }
float encoder_get_rpm(motor_id_t m) { (void)m; return 0.0F; }
float encoder_get_filtered_rpm(motor_id_t m) { (void)m; return 0.0F; }
float encoder_counts_to_rpm(motor_id_t m, int32_t c, float d) { (void)m; (void)c; (void)d; return 0.0F; }
float encoder_counts_to_speed_mps(motor_id_t m, int32_t c, float d) { (void)m; (void)c; (void)d; return 0.0F; }
float encoder_filter_rpm(motor_id_t m, float r) { (void)m; return r; }
float encoder_rpm_to_rad_s(float r) { return r; }
float encoder_rpm_to_speed_mps(float r) { return r; }
void system_error_raise(system_error_code_t c) { (void)c; }
int status_post_debug(debug_log_level_t l, const char *f, ...) { (void)l; (void)f; return 0; }
int status_post_ack(status_src_t s, status_id_t c, uint32_t v, uint8_t q)
{ (void)s; (void)q; ack_code = c; ack_value = v; return 1; }
link_state_t link_get_state(void) { return link; }
uint32_t DWT_GetCycles(void) { return 0U; }
uint32_t DWT_CyclesToUs(uint32_t c) { return c; }
void app_step(void) {}
void mpu6050_print_status(void) {}
void mpu6050_set_stream(int enabled) { (void)enabled; }
int32_t osKernelLock(void) { return 0; }
int32_t osKernelRestoreLock(int32_t l) { return l; }
uint32_t osKernelGetTickFreq(void) { return 1000U; }
uint32_t osKernelGetTickCount(void) { return now; }
osThreadId_t osThreadNew(void (*f)(void *), void *a, const osThreadAttr_t *t)
{ (void)f; (void)a; (void)t; return 0; }
osMessageQueueId_t osMessageQueueNew(uint32_t c, uint32_t s, const void *a)
{ (void)c; (void)s; (void)a; return &now; }
osStatus_t osMessageQueuePut(osMessageQueueId_t q, const void *m, uint8_t p, uint32_t t)
{ (void)q; (void)p; (void)t; execute(m); return osOK; }
osStatus_t osMessageQueueGet(osMessageQueueId_t q, void *m, uint8_t *p, uint32_t t)
{ (void)q; (void)m; (void)p; (void)t; return -1; }

static uint32_t post(uint8_t cmd, uint16_t data)
{
    ack_code = 0U;
    (void)motor_cmd_post(cmd, data, 1U, 0U);
    return ack_code;
}

static void run(uint32_t ms)
{
    for (; ms > 0U; ms -= 10U) {
        now += 10U;
        assert(motor_control_update(now) == MOTOR_CONTROL_OK);
        motor_console_process(now);
    }
}

int main(void)
{
    speed_controller_pair_t speed;
    assert(motor_control_init() == MOTOR_CONTROL_OK);
    speed_controller_pair_init(&speed);
    motor_console_init(&uart);
    motor_console_set_speed_controllers(&speed);
    motor_cmd_init();

    /* Rejected until STOP and SYNC have re-armed motion. */
    assert(post(CMD_SET_WHEEL_DUTY, 0x015AU) == ERR_UART_SYNC_REQUIRED);
    motion_allowed = 1U;
    link = LINK_FAILSAFE;
    assert(post(CMD_SET_WHEEL_DUTY, 0x015AU) == EVT_LINK_CMD_BLOCKED);
    link = LINK_ACTIVE;
    assert(post(CMD_SET_WHEEL_DUTY, 0x005AU) == ERR_MOTOR_SPEED_RANGE);
    assert(post(CMD_SET_WHEEL_DUTY, 0x055AU) == ERR_MOTOR_SPEED_RANGE);
    assert(post(CMD_SET_WHEEL_DUTY, 0x0165U) == ERR_MOTOR_SPEED_RANGE);

    /* Wheel numbers 1..4 are FL, FR, RL, RR and ACK echoes the data. */
    assert(post(CMD_SET_WHEEL_DUTY, 0x0100U | 60U) == ACK_MOTOR && ack_value == (0x0100U | 60U));
    assert(post(CMD_SET_WHEEL_DUTY, 0x0200U | 70U) == ACK_MOTOR);
    assert(post(CMD_SET_WHEEL_DUTY, 0x0300U | 80U) == ACK_MOTOR);
    assert(post(CMD_SET_WHEEL_DUTY, 0x0400U | 90U) == ACK_MOTOR);
    assert(motor_control_is_enabled() == 0);
    assert(post(CMD_ROTATE_RIGHT, 7U) == ACK_MOTOR);
    run(1000U);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_LEFT) - 0.60F) < 0.001F);
    assert(fabsf(motor_control_get_applied(MOTOR_FRONT_RIGHT) + 0.70F) < 0.001F);
    assert(fabsf(motor_control_get_applied(MOTOR_REAR_LEFT) - 0.80F) < 0.001F);
    assert(fabsf(motor_control_get_applied(MOTOR_REAR_RIGHT) + 0.90F) < 0.001F);

    motor_cmd_request_stop();   /* the watchdog path cuts outputs at once */
    assert(motor_control_is_enabled() == 0);
    assert(motor_control_get_applied(MOTOR_REAR_RIGHT) == 0.0F);
    puts("motor_cmd wheel-duty checks passed");
    return 0;
}
