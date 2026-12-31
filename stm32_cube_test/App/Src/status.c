/*
 * Output paths:
 * status_post_ack() -> statusQueueHandle -> taskWireStatus
 *                   -> frame 8 byte -> USART3 (Pi).
 * STATUS_INFO/WARN() -> debug_queue -> taskStatus
 *                    -> text log -> USART1 (console).
 *
 * Selected errors are sent on both paths. Producers only enqueue;
 * UART transmission happens in the respective output tasks.
 */

#include "status.h"
#include "uart_protocol.h"
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

extern osThreadId_t taskStatusHandle;
extern const osThreadAttr_t taskStatus_attributes;
extern osMessageQueueId_t statusQueueHandle;
extern osMessageQueueAttr_t statusQueue_attributes;
extern UART_HandleTypeDef huart3;

#define DEBUG_ARGS 20U
#define DEBUG_QUEUE_LEN 16U
#define HEARTBEAT_REPORT_MS 2000U

typedef struct {
    const char *format;
    uintptr_t args[DEBUG_ARGS];
    debug_log_level_t level;
} debug_event_t;

static osMessageQueueId_t debug_queue;
static osThreadId_t wire_task;
static volatile uint32_t debug_drops;
#define TELEMETRY_FRAMES 4U
static status_event_t telemetry_pending[TELEMETRY_FRAMES];
static status_event_t telemetry_active[TELEMETRY_FRAMES]; /* owned by taskWireStatus */
static uint8_t telemetry_pending_valid;
static volatile uint32_t telemetry_replaced;
static status_event_t imu_gz_pending;      /* newest sample only */
static status_event_t imu_state_pending;
static uint8_t imu_gz_valid;
static uint8_t imu_state_valid;
static volatile uint32_t imu_gz_replaced;
static volatile struct {
    uint32_t queue_init_failures;
    uint32_t task_init_failures;
    uint32_t drops;
    uint32_t errors;
    uint32_t heartbeat_ack_sent;
    HAL_StatusTypeDef last_tx_status;
} uart_tx_diag;

static const char *conversion(const char *format)
{
    while (*format && *format != '%') ++format;
    return format;
}

/* Call sites use constant formats and strings with static lifetime. No printf
 * or UART access here. Capture only the argument values for taskStatus. */
int status_post_debug(debug_log_level_t level, const char *format, ...)
{
    debug_event_t event = { .format = format, .level = level };
    const char *p = format;
    unsigned count = 0U;
    int valid = 1;
    va_list args;
    va_start(args, format);
    while (*(p = conversion(p))) {
        ++p;
        if (*p == '%') { ++p; continue; }
        if (count == DEBUG_ARGS) { valid = 0; break; }
        if (*p == 's') event.args[count++] = (uintptr_t)va_arg(args, const char *);
        else if (*p == 'c') event.args[count++] = (uintptr_t)va_arg(args, int);
        else if (*p == 'u') event.args[count++] = va_arg(args, unsigned int);
        else if (*p == 'l' && p[1] == 'u') {
            event.args[count++] = va_arg(args, unsigned long);
            ++p;
        } else if (*p == 'l' && p[1] == 'd') {
            event.args[count++] = (uintptr_t)va_arg(args, long);
            ++p;
        } else { valid = 0; break; }
        ++p;
    }
    va_end(args);
    if (valid && debug_queue != NULL && osMessageQueuePut(debug_queue, &event, 0, 0) == osOK)
        return 1;
    __atomic_fetch_add(&debug_drops, 1U, __ATOMIC_RELAXED);
    return 0;
}

static void render_debug(const debug_event_t *event)
{
    char message[384];
    size_t used = 0U;
    unsigned arg = 0U;
    const char *p = event->format;
    while (*p && used < sizeof(message) - 1U) {
        if (*p++ != '%') { message[used++] = p[-1]; continue; }
        if (*p == '%') { message[used++] = *p++; continue; }
        uintptr_t value = event->args[arg++];
        size_t room = sizeof(message) - used;
        char *out = message + used;
        int n;
        switch (*p++) {
        case 's': n = snprintf(out, room, "%s", (const char *)value); break;
        case 'c': n = snprintf(out, room, "%c", (int)value); break;
        case 'u': n = snprintf(out, room, "%u", (unsigned int)value); break;
        case 'l':
            if (*p++ == 'd') n = snprintf(out, room, "%ld", (long)value);
            else n = snprintf(out, room, "%lu", (unsigned long)value);
            break;
        default: return;
        }
        if (n < 0) return;
        used += (size_t)n < room ? (size_t)n : room - 1U;
    }
    message[used] = '\0';
    debug_log_printf(event->level, "%s", message);
}

/* State goes before gz so the Pi learns about a recalibration first. */
static int take_imu_event(status_event_t *event)
{
    int taken = 0;
    int32_t lock = osKernelLock();
    if (imu_state_valid) {
        *event = imu_state_pending;
        imu_state_valid = 0U;
        taken = 1;
    } else if (imu_gz_valid) {
        *event = imu_gz_pending;
        imu_gz_valid = 0U;
        taken = 1;
    }
    if (lock == 0) osKernelRestoreLock(lock);
    return taken;
}

static void taskWireStatus(void *argument)
{
    (void)argument;
    status_event_t event;
    uint8_t active_next = TELEMETRY_FRAMES;
    for (;;) {
        /* ACK/errors have their own queue and always go first. A replaceable
         * telemetry sample cannot fill that queue or block heartbeat replies. */
        osStatus_t queued = osMessageQueueGet(statusQueueHandle, &event, NULL, 5U);
        if (queued != osOK) {
            if (active_next == TELEMETRY_FRAMES) {
                int32_t lock = osKernelLock();
                if (telemetry_pending_valid) {
                    memcpy(telemetry_active, telemetry_pending, sizeof(telemetry_active));
                    telemetry_pending_valid = 0U;
                    active_next = 0U;
                }
                if (lock == 0) osKernelRestoreLock(lock);
            }
            if (active_next < TELEMETRY_FRAMES) {
                event = telemetry_active[active_next++];
                queued = osOK;
            } else if (take_imu_event(&event)) {
                queued = osOK;
            }
        }
        if (queued != osOK) continue;
        uart_packet_t packet;
        uart_protocol_encode(&packet, event.code, event.arg0, event.seq);
        HAL_StatusTypeDef status = HAL_UART_Transmit(&huart3, (uint8_t *)&packet,
                                                     sizeof(packet), 5U);
        uart_tx_diag.last_tx_status = status;
        if (status != HAL_OK)
            ++uart_tx_diag.errors;
        else if (event.code == ACK_HEARTBEAT)
            ++uart_tx_diag.heartbeat_ack_sent;
        else if (event.code == ACK_UART || event.code == ACK_MOTOR ||
                 event.code == ACK_SYNC || event.code == ACK_LINK_RECOVERED)
            status_post_debug(DEBUG_LOG_LEVEL_INFO, "USART3 ACK code=%u seq=%u data=%u",
                              (unsigned)event.code, (unsigned)event.seq,
                              (unsigned)event.arg0);
    }
}

/* PWM goes first: the Pi closes a sample when both speed frames have arrived. */
void status_post_motor_sample(int16_t left_mm_s, int16_t right_mm_s,
                              uint16_t left_pwm, uint16_t right_pwm, uint8_t sample_seq)
{
    if (wire_task == NULL || sample_seq == 0U) return;
    int32_t lock = osKernelLock();
    if (telemetry_pending_valid) ++telemetry_replaced;
    telemetry_pending[0] = (status_event_t){ .src = SRC_MOTOR,
        .code = TELEMETRY_LEFT_PWM, .arg0 = left_pwm, .seq = sample_seq };
    telemetry_pending[1] = (status_event_t){ .src = SRC_MOTOR,
        .code = TELEMETRY_RIGHT_PWM, .arg0 = right_pwm, .seq = sample_seq };
    telemetry_pending[2] = (status_event_t){ .src = SRC_MOTOR,
        .code = TELEMETRY_REAR_LEFT_SPEED_MMPS, .arg0 = (uint16_t)left_mm_s, .seq = sample_seq };
    telemetry_pending[3] = (status_event_t){ .src = SRC_MOTOR,
        .code = TELEMETRY_REAR_RIGHT_SPEED_MMPS, .arg0 = (uint16_t)right_mm_s, .seq = sample_seq };
    telemetry_pending_valid = 1U;
    if (lock == 0) osKernelRestoreLock(lock);
}

void status_post_imu_gz(int16_t gz_mrad_s, uint8_t sample_seq)
{
    if (wire_task == NULL || sample_seq == 0U) return;
    int32_t lock = osKernelLock();
    if (imu_gz_valid) ++imu_gz_replaced;
    imu_gz_pending = (status_event_t){ .src = SRC_SYSTEM, .code = TELEMETRY_IMU_GZ_MRAD_S,
        .arg0 = (uint16_t)gz_mrad_s, .seq = sample_seq };
    imu_gz_valid = 1U;
    if (lock == 0) osKernelRestoreLock(lock);
}

void status_post_imu_state(uint8_t state)
{
    if (wire_task == NULL) return;
    int32_t lock = osKernelLock();
    imu_state_pending = (status_event_t){ .src = SRC_SYSTEM, .code = TELEMETRY_IMU_STATE,
        .arg0 = state, .seq = 0U };
    imu_state_valid = 1U;
    if (lock == 0) osKernelRestoreLock(lock);
}

void status_init(void)
{
    static const osThreadAttr_t wire_attr = {
        .name = "taskWireStatus", .stack_size = 512U, .priority = osPriorityNormal
    };
    statusQueueHandle = osMessageQueueNew(32, sizeof(status_event_t), &statusQueue_attributes);
    if (statusQueueHandle == NULL) {
        ++uart_tx_diag.queue_init_failures;
    } else {
        wire_task = osThreadNew(taskWireStatus, NULL, &wire_attr);
        if (wire_task == NULL) ++uart_tx_diag.task_init_failures;
    }

    debug_queue = osMessageQueueNew(DEBUG_QUEUE_LEN, sizeof(debug_event_t), NULL);
    if (debug_queue != NULL)
        taskStatusHandle = osThreadNew(taskStatus_handle, NULL, &taskStatus_attributes);
    if (wire_task == NULL)
        status_post_debug(DEBUG_LOG_LEVEL_ERROR,
                     "USART3 status unavailable: queue failures=%u task failures=%u",
                     (unsigned)uart_tx_diag.queue_init_failures,
                     (unsigned)uart_tx_diag.task_init_failures);
}

int status_post_ack(status_src_t src, status_id_t code, uint32_t value, uint8_t seq)
{
    status_event_t event = { .src = src, .code = code, .arg0 = value, .seq = seq };
    int queued = wire_task != NULL &&
                 osMessageQueuePut(statusQueueHandle, &event, 0, 0) == osOK;
    if (!queued) __atomic_fetch_add(&uart_tx_diag.drops, 1U, __ATOMIC_RELAXED);
    if ((code >= ERR_UART_SEQ_GAP && code <= ERR_UART_SEQ_BACK) ||
        code == ERR_UART_SYNC_REQUIRED || code == ERR_MOTOR_STOP_FAILED ||
        code == ERR_MOTOR_INVALID_CMD || code == ERR_MOTOR_CMD_QUEUE_FULL ||
        code == ERR_MOTOR_SPEED_RANGE || code == ERR_MOTOR_SPEED_NOT_READY ||
        code == EVT_LINK_CMD_BLOCKED)
        status_post_debug(DEBUG_LOG_LEVEL_WARNING, "status=%u src=%u data=%u seq=%u", (unsigned)code,
                    (unsigned)src, (unsigned)(uint16_t)value, (unsigned)seq);
    return queued;
}

int status_post_error(status_src_t src, status_id_t code, uint16_t arg0, uint16_t arg1, uint8_t seq)
{
    if (code == EVT_LINK_ACTIVE)
        return status_post_debug(DEBUG_LOG_LEVEL_INFO, "LINK - ACTIVE (explicit recovery=%u)",
                                 (unsigned)arg0);
    if (code == EVT_LINK_FAILSAFE)
        return status_post_debug(DEBUG_LOG_LEVEL_WARNING, "LINK - FAILSAFE after %u ms",
                                 (unsigned)arg0);
    status_post_debug(DEBUG_LOG_LEVEL_WARNING, "status=%u src=%u arg0=%u arg1=%u seq=%u", (unsigned)code,
                (unsigned)src, (unsigned)arg0, (unsigned)arg1, (unsigned)seq);
    uint16_t value = code >= ERR_MOTOR_OVERCURRENT && code <= ERR_MOTOR_SPEED_RANGE ? arg1 : arg0;
    return status_post_ack(src, code, value, seq);
}

void taskStatus_handle(void *argument)
{
    (void)argument;
    debug_event_t event;
    uint32_t last_report = HAL_GetTick();
    for (;;) {
        if (osMessageQueueGet(debug_queue, &event, NULL, osKernelGetTickFreq()) == osOK)
            render_debug(&event);
        uint32_t now = HAL_GetTick();
        if (now - last_report >= HEARTBEAT_REPORT_MS) {
            last_report = now;
            uart_rx_diagnostics_t rx = uart_protocol_rx_diagnostics();
            debug_log_printf(DEBUG_LOG_LEVEL_INFO,
                             "HEARTBEAT rx=%lu ack_tx=%lu rx_bytes=%lu malformed=%lu "
                             "rx_err=%lu rx_hal=%lu restart_fail=%lu rx_task_fail=%lu "
                             "overrun=%lu tx_err=%lu drops=%lu tx_hal=%u tel_replaced=%lu",
                             (unsigned long)rx.heartbeat_received,
                             (unsigned long)uart_tx_diag.heartbeat_ack_sent,
                             (unsigned long)rx.bytes_received, (unsigned long)rx.malformed,
                             (unsigned long)rx.uart_errors, (unsigned long)rx.last_hal_error,
                             (unsigned long)rx.restart_failures,
                             (unsigned long)rx.task_start_failures,
                             (unsigned long)rx.overrun_windows,
                             (unsigned long)uart_tx_diag.errors, (unsigned long)uart_tx_diag.drops,
                             (unsigned)uart_tx_diag.last_tx_status,
                             (unsigned long)telemetry_replaced);
        }
    }
}
