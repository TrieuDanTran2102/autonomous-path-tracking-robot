#include "motor_cmd.h"

#include "app_main.h"
#include "link_watchdog.h"
#include "motor_control.h"
#include "robot_motion.h"

#define MOTOR_CMD_QUEUE_LEN     8U
#define MOTOR_TASK_PERIOD_MS    10U     /* nhịp app_step() khi không có lệnh */
#define MOTOR_TASK_STACK_BYTES  3072U   /* kiểm tra high-water mark rồi chỉnh */

static osMessageQueueId_t motor_cmd_queue;
static osThreadId_t motor_task_handle;
static volatile uint8_t stop_request;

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
};

uint8_t motor_cmd_flags(uint8_t cmd)
{
    return (cmd < CMD_MAX_COMMANDS) ? cmd_table[cmd].flags : 0U;
}

/* ---------------- Thực thi ---------------- */
static void execute(const motor_cmd_msg_t *m)
{
    uint8_t flags = motor_cmd_flags(m->cmd);
    robot_fn_t fn = (m->cmd < CMD_MAX_COMMANDS) ? cmd_table[m->cmd].fn : NULL;

    if (fn == NULL) {
        (void)status_post_error(SRC_MOTOR, ERR_MOTOR_INVALID_CMD, m->cmd, 0U, m->seq);
        return;
    }

    /* Chốt chặn cuối: lệnh có thể đã vào queue trước khi link rơi vào FAILSAFE
     * (dispatch_command kiểm tra ở uartTask, còn đây là taskMotor). */
    if ((flags & MCF_BLOCK_FAILSAFE) != 0U && link_get_state() == LINK_FAILSAFE) {
        (void)status_post_error(SRC_SYSTEM, EVT_LINK_CMD_BLOCKED, m->cmd, 0U, m->seq);
        return;
    }

    robot_result_t rr = fn();
    if (rr == ROBOT_OK) {
        uint32_t latency_us = DWT_CyclesToUs(DWT_GetCycles() - m->timestamp);
        (void)status_post_ack(SRC_MOTOR, ACK_MOTOR, latency_us, m->seq);
    } else {
        /* arg0 = mã lệnh, arg1 = |robot_result_t| (1..4) để biết lý do */
        (void)status_post_error(SRC_MOTOR, ERR_MOTOR_INVALID_CMD, m->cmd,
                                (uint16_t)(-(int)rr), m->seq);
    }
}

/* ---------------- API công khai ---------------- */
void motor_cmd_request_stop(void)
{
    int32_t lock = osKernelLock();
    /* Cắt ngay (chỉ ghi vài thanh ghi/GPIO), rồi nhờ taskMotor đồng bộ trạng thái. */
    (void)motor_control_stop_all();
    stop_request = 1U;
    if (lock == 0) osKernelRestoreLock(lock);
}

int motor_cmd_post(uint8_t cmd, uint16_t data, uint8_t seq, uint32_t rx_cycles)
{
    motor_cmd_msg_t msg = { .cmd = cmd, .seq = seq, .data = data, .timestamp = rx_cycles };

    /* Lệnh khẩn cấp không qua queue để không bị mất khi queue đầy. */
    if ((motor_cmd_flags(cmd) & MCF_EMERGENCY) != 0U) {
        motor_cmd_request_stop();
        (void)status_post_ack(SRC_MOTOR, ACK_MOTOR,
                              DWT_CyclesToUs(DWT_GetCycles() - rx_cycles), seq);
        return 1;
    }

    if (motor_cmd_queue == NULL ||
        osMessageQueuePut(motor_cmd_queue, &msg, 0, 0) != osOK) {
        (void)status_post_error(SRC_MOTOR, ERR_MOTOR_CMD_QUEUE_FULL, cmd, 0U, seq);
        return 0;
    }
    return 1;
}

void motor_cmd_init(void)
{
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
        if (stop_request != 0U) {
            stop_request = 0U;
            /* Xả hết lệnh cũ để robot không lao đi sau khi đã dừng. */
            while (osMessageQueueGet(motor_cmd_queue, &msg, NULL, 0) == osOK) { }
            (void)robot_stop();     /* reset console_mode, auto route, speed controller */
            st = osErrorTimeout;    /* bỏ lệnh vừa lấy */
        }

        if (st == osOK) execute(&msg);
        if (lock == 0) osKernelRestoreLock(lock);

        app_step();                 /* motor_control_update + encoder + motor_console_process */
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
