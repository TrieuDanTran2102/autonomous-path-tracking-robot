#include "motor_cmd.h"

#include "app_main.h"
#include "link_watchdog.h"
#include "motor_control.h"
#include "motor_console.h"
#include "rear_speed_watchdog.h"
#include "robot_motion.h"
#include "speed_controller.h"

#define MOTOR_CMD_QUEUE_LEN     8U
#define MOTOR_TASK_PERIOD_MS    10U     /* nhịp app_step() khi không có lệnh */
#define MOTOR_TASK_STACK_BYTES  3072U   /* kiểm tra high-water mark rồi chỉnh */

static osMessageQueueId_t motor_cmd_queue;
static osThreadId_t motor_task_handle;
static uint8_t stop_request;
static uint8_t motion_allowed;
static uint16_t stop_cookie;
static uint16_t requested_cookie;
static motor_cmd_msg_t stop_replies[MOTOR_CMD_QUEUE_LEN];
static uint8_t stop_reply_count;
/* UART must set fresh targets after STOP before enabling the rear controller. */
static uint8_t rear_target_fresh;
/* Armed by a UART 0x71; each executed 0x70 feeds it; STOP, 0x72 and cuts disarm it. */
static rear_speed_watchdog_t rear_watchdog;
static uint32_t ms_to_ticks(uint32_t ms);

static const osThreadAttr_t motor_task_attr = {
    .name = "taskMotor",
    .stack_size = MOTOR_TASK_STACK_BYTES,
    .priority = (osPriority_t)osPriorityNormal,
};

/* ---------------- Bảng lệnh + policy ---------------- */
typedef robot_result_t (*robot_fn_t)(void);

typedef struct {
    robot_fn_t fn;      /* NULL: lệnh chỉ có ý nghĩa ở tầng giao thức */
    uint8_t    flags;   /* MCF_* */
} motor_cmd_entry_t;

/* Lệnh chạy: bị chặn khi FAILSAFE. */
#define RUN(fn_)  { (fn_), MCF_KNOWN | MCF_MOTION | MCF_BLOCK_FAILSAFE }
/* Lệnh dừng: luôn được phép, kể cả FAILSAFE. */
#define HALT(fn_) { (fn_), MCF_KNOWN | MCF_MOTION }

static const motor_cmd_entry_t cmd_table[CMD_MAX_COMMANDS] = {
    /* Tầng giao thức */
    [CMD_IDLE]              = { NULL, MCF_KNOWN },
    [CMD_START]             = { NULL, MCF_KNOWN | MCF_EXIT_FAILSAFE },
    [CMD_HEARTBEAT]         = { NULL, MCF_KNOWN },   /* thường bị lọc trước dispatch */

    /* Dừng khẩn cấp: không qua queue */
    [CMD_STOP]              = { robot_stop, MCF_KNOWN | MCF_MOTION | MCF_EMERGENCY },

    /* Bánh / snhóm bánh */
    [CMD_START_REAR_PAIR]   = RUN(robot_start_rear_pair),
    [CMD_START_REAR_LEFT]   = RUN(robot_start_rear_left),
    [CMD_START_REAR_RIGHT]  = RUN(robot_start_rear_right),
    [CMD_START_FRONT_LEFT]  = RUN(robot_start_front_left),
    [CMD_START_FRONT_RIGHT] = RUN(robot_start_front_right),
    [CMD_START_LEFT_GROUP]  = RUN(robot_start_left_group),
    [CMD_START_RIGHT_GROUP] = RUN(robot_start_right_group),

    /* Maneuver */
    [CMD_FORWARD]           = RUN(robot_forward),
    [CMD_REVERSE]           = RUN(robot_reverse),
    [CMD_TURN_LEFT]         = RUN(robot_turn_left),
    [CMD_TURN_RIGHT]        = RUN(robot_turn_right),
    [CMD_ROTATE_LEFT]       = RUN(robot_rotate_left),
    [CMD_ROTATE_RIGHT]      = RUN(robot_rotate_right),

    /* Các kiểu dừng còn lại (đi qua queue) */
    [CMD_RAMP_STOP]         = HALT(robot_ramp_stop),
    [CMD_COAST]             = HALT(robot_coast),
    [CMD_BRAKE]             = HALT(robot_brake),
    [CMD_SET_REAR_SPEED_PERCENT] = { NULL, MCF_KNOWN | MCF_MOTION | MCF_BLOCK_FAILSAFE },
    [CMD_ENABLE_REAR_SPEED]      = RUN(robot_enable_rear_speed_control),
    [CMD_DISABLE_REAR_SPEED]     = HALT(robot_disable_rear_speed_control),
    /* Tuning only: allowed while running, leaves the target and its watchdog alone. */
    [CMD_SET_SPEED_KP]           = { NULL, MCF_KNOWN | MCF_MOTION },
    [CMD_SET_WHEEL_DUTY]         = { NULL, MCF_KNOWN | MCF_MOTION | MCF_BLOCK_FAILSAFE },
};

uint8_t motor_cmd_flags(uint8_t cmd)
{
    return (cmd < CMD_MAX_COMMANDS) ? cmd_table[cmd].flags : 0U;
}

/* ---------------- Thực thi ---------------- */
static void execute(const motor_cmd_msg_t *m)
{
    /* A queued command may predate the start of the local square route. */
    if (motor_console_square_active()) {
        rear_target_fresh = 0U;
        status_post_ack(SRC_MOTOR, EVT_LINK_CMD_BLOCKED, m->data, m->seq);
        return;
    }
    uint8_t flags = motor_cmd_flags(m->cmd);
    robot_fn_t fn = (m->cmd < CMD_MAX_COMMANDS) ? cmd_table[m->cmd].fn : NULL;

    if ((flags & MCF_BLOCK_FAILSAFE) != 0U && link_get_state() == LINK_FAILSAFE) {
        status_post_ack(SRC_SYSTEM, EVT_LINK_CMD_BLOCKED, m->data, m->seq);
        return;
    }

    robot_result_t result;
    status_id_t code;
    if (m->cmd == CMD_SET_REAR_SPEED_PERCENT) {
        int16_t left = (int16_t)(uint8_t)m->data;
        int16_t right = (int16_t)(uint8_t)(m->data >> 8);
        if (left >= 128) left -= 256;
        if (right >= 128) right -= 256;
        if (left < -100 || left > 100 || right < -100 || right > 100)
            result = ROBOT_ERROR_INVALID_ARGUMENT;
        else
            result = robot_set_rear_speed_targets(
                (float)left * SPEED_CONTROLLER_MAX_TARGET_RPM / 100.0F,
                (float)right * SPEED_CONTROLLER_MAX_TARGET_RPM / 100.0F);
        code = result == ROBOT_OK ? ACK_MOTOR :
               result == ROBOT_ERROR_INVALID_ARGUMENT ? ERR_MOTOR_SPEED_RANGE :
               ERR_MOTOR_SPEED_NOT_READY;
        if (result == ROBOT_OK) {
            rear_target_fresh = 1U;
            rear_speed_watchdog_feed(&rear_watchdog, osKernelGetTickCount());
        }
    } else if (m->cmd == CMD_SET_SPEED_KP) {
        result = (m->data == 0U) ? ROBOT_ERROR_INVALID_ARGUMENT :
                 robot_set_rear_speed_kp((float)m->data / SPEED_CONTROLLER_KP_UART_SCALE);
        code = result == ROBOT_OK ? ACK_MOTOR :
               result == ROBOT_ERROR_INVALID_ARGUMENT ? ERR_MOTOR_SPEED_RANGE :
               ERR_MOTOR_SPEED_NOT_READY;
    } else if (m->cmd == CMD_SET_WHEEL_DUTY) {
        uint8_t wheel = (uint8_t)(m->data >> 8);
        result = wheel == 0U ? ROBOT_ERROR_INVALID_ARGUMENT :
                 robot_set_wheel_duty_percent((uint8_t)(wheel - 1U), (uint8_t)m->data);
        code = result == ROBOT_OK ? ACK_MOTOR : ERR_MOTOR_SPEED_RANGE;
    } else {
        if (fn == NULL) return;
        if (m->cmd == CMD_ENABLE_REAR_SPEED && !rear_target_fresh)
            result = ROBOT_ERROR_INVALID_STATE;
        else
            result = fn();
        code = result == ROBOT_OK ? ACK_MOTOR :
               m->cmd == CMD_ENABLE_REAR_SPEED ? ERR_MOTOR_SPEED_NOT_READY :
               ERR_MOTOR_INVALID_CMD;
        if (m->cmd != CMD_ENABLE_REAR_SPEED) rear_target_fresh = 0U;
        if (m->cmd == CMD_ENABLE_REAR_SPEED && result == ROBOT_OK)
            rear_speed_watchdog_arm(&rear_watchdog, osKernelGetTickCount(),
                                    ms_to_ticks(REAR_SPEED_TARGET_TIMEOUT_MS));
        else if (m->cmd != CMD_ENABLE_REAR_SPEED)
            rear_speed_watchdog_disarm(&rear_watchdog);
    }
    uint32_t value = m->data;
    if (value == 0U && result == ROBOT_OK && m->cmd != CMD_SET_REAR_SPEED_PERCENT)
        value = DWT_CyclesToUs(DWT_GetCycles() - m->timestamp);
    status_post_ack(SRC_MOTOR, code, value, m->seq);
}

static int cut_motor(void)
{
    motion_allowed = 0U;
    rear_target_fresh = 0U;
    rear_speed_watchdog_disarm(&rear_watchdog);
    stop_cookie = 0U;
    requested_cookie = 0U;
    stop_request = 1U;
    return motor_control_stop_all() == MOTOR_CONTROL_OK;
}

void motor_cmd_request_stop(void)
{
    int32_t lock = osKernelLock();
    (void)cut_motor();
    if (lock == 0) osKernelRestoreLock(lock);
}

void motor_cmd_sequence_gap(void)
{
    int32_t lock = osKernelLock();
    if (motion_allowed) (void)cut_motor();
    if (lock == 0) osKernelRestoreLock(lock);
}

int motor_cmd_sync(uint16_t cookie)
{
    int32_t lock = osKernelLock();
    int ok = cookie != 0U && cookie == stop_cookie && !stop_request &&
             !motor_control_is_enabled() && motor_control_is_idle();
    if (ok) {
        stop_cookie = 0U;
        motion_allowed = 1U;
    }
    if (lock == 0) osKernelRestoreLock(lock);
    return ok;
}

int motor_cmd_post(uint8_t cmd, uint16_t data, uint8_t seq, uint32_t rx_cycles)
{
    motor_cmd_msg_t msg = { .cmd = cmd, .seq = seq, .data = data, .timestamp = rx_cycles };
    int32_t lock = osKernelLock();
    status_id_t error = 0;
    int consumed_by_route = 0;
    if (cmd == CMD_STOP) {
        int cut_ok = cut_motor();
        if (cut_ok && stop_reply_count < MOTOR_CMD_QUEUE_LEN) {
            requested_cookie = data;
            stop_replies[stop_reply_count++] = msg;
        } else {
            error = ERR_MOTOR_STOP_FAILED;
        }
    } else if (motor_console_square_active()) {
        /* Consume the frame sequence but keep it out of the motor queue. */
        rear_target_fresh = 0U;
        error = EVT_LINK_CMD_BLOCKED;
        consumed_by_route = 1;
    } else if (stop_request || !motion_allowed) {
        error = ERR_UART_SYNC_REQUIRED;
    } else if ((motor_cmd_flags(cmd) & MCF_BLOCK_FAILSAFE) && link_get_state() == LINK_FAILSAFE) {
        error = EVT_LINK_CMD_BLOCKED;
    } else if (motor_cmd_queue == NULL ||
               osMessageQueuePut(motor_cmd_queue, &msg, 0, 0) != osOK) {
        error = ERR_MOTOR_CMD_QUEUE_FULL;
    }
    if (lock == 0) osKernelRestoreLock(lock);
    if (error) status_post_ack(SRC_MOTOR, error, data, seq);
    return error == 0 || consumed_by_route;
}

void motor_cmd_init(void)
{
    rear_target_fresh = 0U;
    rear_speed_watchdog_disarm(&rear_watchdog);
    motor_cmd_queue = osMessageQueueNew(MOTOR_CMD_QUEUE_LEN, sizeof(motor_cmd_msg_t), NULL);
    motor_task_handle = osThreadNew(taskMotor_handle, NULL, &motor_task_attr);
}

static uint32_t ms_to_ticks(uint32_t ms)
{
    uint32_t t = (uint32_t)(((uint64_t)ms * osKernelGetTickFreq()) / 1000U);
    return (t == 0U) ? 1U : t;
}

void taskMotor_handle(void *argument)
{
    (void)argument;
    motor_cmd_msg_t msg;
    const uint32_t period_ticks = ms_to_ticks(MOTOR_TASK_PERIOD_MS);

    for (;;) {
        osStatus_t st = osMessageQueueGet(motor_cmd_queue, &msg, NULL, period_ticks);

        /* Serialize STOP with the last check and execution of a dequeued command. */
        int32_t lock = osKernelLock();
        if (stop_request) {
            while (osMessageQueueGet(motor_cmd_queue, &msg, NULL, 0) == osOK) { }
            robot_result_t result = robot_stop();
            stop_cookie = result == ROBOT_OK ? requested_cookie : 0U;
            stop_request = 0U;
            for (uint8_t i = 0U; i < stop_reply_count; ++i) {
                const motor_cmd_msg_t *stop = &stop_replies[i];
                status_id_t code = result == ROBOT_OK ? ACK_MOTOR : ERR_MOTOR_STOP_FAILED;
                uint32_t value = stop->data;
                if (value == 0U && result == ROBOT_OK)
                    value = DWT_CyclesToUs(DWT_GetCycles() - stop->timestamp);
                status_post_ack(SRC_MOTOR, code, value, stop->seq);
            }
            stop_reply_count = 0U;
        } else {
            if (st == osOK && motion_allowed) execute(&msg);
            if (rear_speed_watchdog_expired(&rear_watchdog, osKernelGetTickCount())) {
                /* Same cut as a lost link: Pi must STOP -> SYNC -> START again. */
                (void)cut_motor();
                (void)STATUS_INFO("rear speed target older than %lu ms; motors cut",
                                  (unsigned long)REAR_SPEED_TARGET_TIMEOUT_MS);
            }
            /* The bounded console step may enable outputs. Serialize it with
             * emergency cuts as well as queue dispatch. */
            app_step();
        }
        if (lock == 0) osKernelRestoreLock(lock);
    }
}

/* ---------------- Ghi đè hàm weak trong link_watchdog.c ---------------- */
/* Chạy trong ngữ cảnh task linkWatchdog: KHÔNG gọi robot_* ở đây. */
void link_failsafe_enter(void)
{
    motor_cmd_request_stop();
}

/* Cố tình không làm gì: sau khi thoát FAILSAFE robot đứng yên đến khi có lệnh chạy mới. */
void link_failsafe_exit(void)
{
}
