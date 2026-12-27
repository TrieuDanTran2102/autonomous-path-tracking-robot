/* Wire order and replacement rules for the IMU frames in status.c, host-only. */
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>

#include "../App/Src/status.c"

/* Only the frame fields the checks look at; the real CRC is not under test. */
void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data, uint8_t seq)
{
    *packet = (uart_packet_t){ .command = command, .data = data, .seq = seq };
}
uart_rx_diagnostics_t uart_protocol_rx_diagnostics(void) { return (uart_rx_diagnostics_t){0}; }
int debug_log_printf(debug_log_level_t level, const char *format, ...)
{ (void)level; (void)format; return 0; }

UART_HandleTypeDef huart3;
osThreadId_t taskUartHandle, linkWatchdogHandle, taskStatusHandle;
const osThreadAttr_t taskUart_attributes = {0}, linkWatchdog_attributes = {0};
const osThreadAttr_t taskStatus_attributes = {0};
osMessageQueueId_t statusQueueHandle;
osMessageQueueAttr_t statusQueue_attributes;

static jmp_buf done;
static status_event_t queue_item;
static int queue_has_item;
static uart_packet_t sent[16];
static unsigned sent_count;
static int drain;   /* idle polls left before the test leaves taskWireStatus */

osThreadId_t osThreadNew(void (*func)(void *), void *arg, const osThreadAttr_t *attr)
{ (void)func; (void)arg; (void)attr; return (osThreadId_t)1; }
osMessageQueueId_t osMessageQueueNew(uint32_t count, uint32_t size, const void *attr)
{ (void)count; (void)size; (void)attr; return (osMessageQueueId_t)1; }
osStatus_t osMessageQueuePut(osMessageQueueId_t q, const void *msg, uint8_t p, uint32_t t)
{
    (void)q; (void)p; (void)t;
    queue_item = *(const status_event_t *)msg;
    queue_has_item = 1;
    return osOK;
}
osStatus_t osMessageQueueGet(osMessageQueueId_t q, void *msg, uint8_t *p, uint32_t t)
{
    (void)q; (void)p; (void)t;
    if (queue_has_item) {
        *(status_event_t *)msg = queue_item;
        queue_has_item = 0;
        return osOK;
    }
    if (drain > 0 && --drain == 0) longjmp(done, 1);   /* enough idle passes */
    return osErrorTimeout;
}
uint32_t osKernelGetTickCount(void) { return 0U; }
uint32_t osKernelGetTickFreq(void) { return 1000U; }
int32_t osKernelLock(void) { return 0; }
int32_t osKernelRestoreLock(int32_t lock) { return lock; }
void osDelay(uint32_t t) { (void)t; }
void osDelayUntil(uint32_t t) { (void)t; }
uint32_t HAL_GetTick(void) { return 0U; }
HAL_StatusTypeDef HAL_UART_Transmit(UART_HandleTypeDef *u, const uint8_t *data, uint16_t size, uint32_t t)
{
    (void)u; (void)t;
    assert(size == sizeof(uart_packet_t) && sent_count < 16U);
    memcpy(&sent[sent_count++], data, size);
    return HAL_OK;
}

static void run_wire(void)
{
    sent_count = 0U;
    drain = 8;
    if (setjmp(done) == 0) taskWireStatus(NULL);
}

static void test_state_goes_before_gz_and_after_acks_and_wheels(void)
{
    wire_task = (osThreadId_t)1;
    status_post_imu_gz(-1234, 7);
    status_post_imu_state(2);
    status_post_motor_sample(10, -20, 0x0102U, 0x0304U, 3);
    queue_item = (status_event_t){ .code = ACK_HEARTBEAT };
    queue_has_item = 1;
    run_wire();
    assert(sent_count == 7U);
    assert(sent[0].command == ACK_HEARTBEAT);
    assert(sent[1].command == TELEMETRY_REAR_LEFT_SPEED_MMPS);
    assert(sent[2].command == TELEMETRY_REAR_RIGHT_SPEED_MMPS);
    assert(sent[3].command == TELEMETRY_LEFT_PWM);
    assert(sent[4].command == TELEMETRY_RIGHT_PWM);
    assert(sent[5].command == TELEMETRY_IMU_STATE && sent[5].data == 2U && sent[5].seq == 0U);
    assert(sent[6].command == TELEMETRY_IMU_GZ_MRAD_S && sent[6].seq == 7U);
    assert((int16_t)sent[6].data == -1234);
}

static void test_newest_gz_replaces_the_unsent_one(void)
{
    status_post_imu_gz(100, 1);
    status_post_imu_gz(200, 2);
    status_post_imu_gz(300, 3);
    run_wire();
    assert(sent_count == 1U);
    assert(sent[0].command == TELEMETRY_IMU_GZ_MRAD_S && sent[0].seq == 3U);
    assert((int16_t)sent[0].data == 300);
    assert(imu_gz_replaced >= 2U);
}

static void test_state_is_not_resent_and_seq_zero_is_refused(void)
{
    status_post_imu_state(1);
    status_post_imu_state(0);   /* a newer state replaces the older one */
    status_post_imu_gz(5, 0);   /* seq 0 is reserved: dropped */
    run_wire();
    assert(sent_count == 1U);
    assert(sent[0].command == TELEMETRY_IMU_STATE && sent[0].data == 0U);
    run_wire();
    assert(sent_count == 0U);
}

int main(void)
{
    test_state_goes_before_gz_and_after_acks_and_wheels();
    test_newest_gz_replaces_the_unsent_one();
    test_state_is_not_resent_and_seq_zero_is_refused();
    puts("imu wire checks passed");
    return 0;
}
