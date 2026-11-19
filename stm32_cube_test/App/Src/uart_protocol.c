#include "uart_protocol.h"
// #include "status.h"
#include "link_watchdog.h"

extern UART_HandleTypeDef huart3;

extern osThreadId_t taskUartHandle;
extern const osThreadAttr_t taskUart_attributes;
extern osMessageQueueId_t messageQueueHandle;
extern osMessageQueueAttr_t messageQueue_attributes;

static uint8_t uart_rx_buffer[UART_RXHBUFFER_SIZE]; // sizeof(uart_packet_t)
static uart_packet_t packet;

static uart_command_handler_t command_handlers[CMD_MAX_COMMANDS] = {NULL};

void uart_protocol_init(void) { 
    DWT_Init();
    messageQueueHandle = osMessageQueueNew (16, sizeof(uart_msg_t), &messageQueue_attributes);
    taskUartHandle = osThreadNew(uartTask_handle, NULL, &taskUart_attributes);
    link_watchdog_init();
    HAL_UART_Receive_DMA(&huart3, uart_rx_buffer, sizeof(uart_packet_t));
}

void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart) {
    if (huart->Instance == USART3) {
        uart_msg_t msg;
        memcpy(msg.raw, uart_rx_buffer, sizeof(uart_rx_buffer));
        msg.timestamp = DWT_GetCycles();
        osMessageQueuePut(messageQueueHandle, &msg, 0, 0);
        HAL_UART_Receive_DMA(&huart3, uart_rx_buffer, sizeof(uart_packet_t));
    }
}

// CRC-8/AUTOSAR: poly 0x2F, init 0xFF, xorout 0xFF, MSB-first (khong dao bit)
#define CRC8_POLY   0x2FU
#define CRC8_INIT   0xFFU
#define CRC8_XOROUT 0xFFU

static const uint8_t crc8_nibble_tbl[16] = {
    0x00, 0x2F, 0x5E, 0x71, 0xBC, 0x93, 0xE2, 0xCD,
    0x57, 0x78, 0x09, 0x26, 0xEB, 0xC4, 0xB5, 0x9A
};

// Test vector: crc8_autosar("123456789", 9) == 0xDF
static uint8_t crc8_autosar(const uint8_t *data, size_t length)
{
    uint8_t crc = CRC8_INIT;

    while (length--)
    {
        crc ^= *data++;
        crc = (uint8_t)(crc << 4) ^ crc8_nibble_tbl[crc >> 4];
        crc = (uint8_t)(crc << 4) ^ crc8_nibble_tbl[crc >> 4];
    }
    return (uint8_t)(crc ^ CRC8_XOROUT);
}

// CRC tren 5 byte: command, data_length, data (thap), data (cao), seq. Header/footer khong nam trong vung CRC.
static uint8_t calculate_crc(uint8_t command, uint8_t data_length, uint16_t data, uint8_t seq)
{
    uint8_t buf[5] = {
        command,
        data_length,
        (uint8_t)(data & 0xFF),
        (uint8_t)((data >> 8) & 0xFF),
        seq
    };
    return crc8_autosar(buf, sizeof(buf));
}

void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data, uint8_t seq) {
    if (packet == NULL) return;
    *packet = (uart_packet_t){
        .header = PACKET_HEADER,
        .command = command,
        .data_length = PACKET_DATA_LEN,
        .data = data,
        .seq = seq,
        .crc = calculate_crc(command, PACKET_DATA_LEN, data, seq),
        .footer = PACKET_FOOTER
    };
}

static int uart_protocol_process(void) {
    // Validate the packet (goi hong => seq khong con dang tin => PACKET_SEQ_NONE)
    if (packet.header != PACKET_HEADER) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_HEADER, packet.header, PACKET_HEADER, PACKET_SEQ_NONE)) {
            // DEBUG_LOG_ERROR("Status queue full. Status dropped");
            // => status_drops++;
        }
        return 0;
    }

    if (packet.footer != PACKET_FOOTER) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_FOOTER, packet.footer, PACKET_FOOTER, PACKET_SEQ_NONE)) {
            // DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    if (packet.data_length != PACKET_DATA_LEN) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_LENGTH, packet.data_length, 0, PACKET_SEQ_NONE)) {
            // DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    uint8_t calculated_crc = calculate_crc(packet.command, packet.data_length, packet.data, packet.seq); 
    if (calculated_crc != packet.crc) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_CRC, packet.crc, calculated_crc, PACKET_SEQ_NONE)) {
            // DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    return 1;
}

// Phat hien mat goi (chi log, khong tu choi goi)
static seq_result_t  track_seq(uint8_t seq) {
    static uint8_t last_seq = PACKET_SEQ_NONE;
    if (seq == PACKET_SEQ_NONE) return SEQ_OK;
    if (last_seq == PACKET_SEQ_NONE) { last_seq = seq; return SEQ_OK; }

    if (seq == last_seq) {                       // retry: giữ nguyên last_seq
        status_post_error(SRC_UART, ERR_UART_SEQ_DUP, seq, 0, seq);
        return SEQ_DUP;
    }

    uint8_t expected = (uint8_t)(last_seq % 255U + 1U);
    uint8_t ahead = (uint8_t)(((int)seq - (int)expected + 255) % 255);  // 0..254
    last_seq = seq;

    if (ahead == 0) return SEQ_OK;
    if (ahead <= 127) {
        status_post_error(SRC_UART, ERR_UART_SEQ_GAP, expected, seq, seq);
        return SEQ_GAP;
    }
    status_post_error(SRC_UART, ERR_UART_SEQ_BACK, expected, seq, seq);
    return SEQ_BACK;
}

/* Điều phối lệnh theo trạng thái liên kết */
static void dispatch_command(const uart_packet_t *p)
{
    switch (p->command) {
    case CMD_IDLE:
    case CMD_STOP:
        break;                          /* luôn được cho qua */

    case CMD_START:
        if (link_get_state() == LINK_FAILSAFE) {
            link_watchdog_on_start();   /* gọi hook exit TRƯỚC khi motor nhận START */
        }
        break;

    case CMD_SET_SPEED:
    case CMD_SET_DIRECTION:
        if (link_get_state() == LINK_FAILSAFE) {
            status_post_error(SRC_SYSTEM, EVT_LINK_CMD_BLOCKED, p->command, 0, p->seq);
            return;                     /* vẫn đã ACK ở bước trước */
        }
        break;

    default:
        break;
    }

    // if (p->command < CMD_MAX_COMMANDS && command_handlers[p->command] != NULL) {
    //     command_handlers[p->command](p->data, p->seq);
    // }
}

void uartTask_handle(void *argument)
{
  /* USER CODE BEGIN 5 */
    uart_msg_t msg;
  /* Infinite loop */
  for(;;)
  {
    if (osMessageQueueGet(messageQueueHandle, &msg, NULL, osWaitForever) == osOK) {
        memcpy(&packet, msg.raw, sizeof(uart_packet_t));
        if (uart_protocol_process()) {     
            uint32_t latency_us = DWT_CyclesToUs(DWT_GetCycles() - msg.timestamp);
            seq_result_t sr = track_seq(packet.seq);

            // if (!status_post_ack(SRC_UART, ACK_UART, latency_us, packet.seq)) {
            //     // DEBUG_LOG_ERROR("Status queue full; status dropped");
            // }
            status_id_t ack = (packet.command == CMD_HEARTBEAT) ? ACK_HEARTBEAT : ACK_UART;
            (void)status_post_ack(SRC_UART, ack, latency_us, packet.seq);

            /* Mọi frame hợp lệ (kể cả SEQ_DUP) reset watchdog; gói hỏng thì không vào đây */
            link_watchdog_feed(link_now_ms());

            if (packet.command != CMD_HEARTBEAT && sr != SEQ_DUP) {
            // push packet vao commandQueue
                // Call execution function from table => Push into queue, uart countinue receiving new packet
                // if (packet.command < CMD_MAX_COMMANDS && command_handlers[packet.command] != NULL) {
                //     command_handlers[packet.command](packet.data, packet.seq);
                // }  
                dispatch_command(&packet);
            }
        }
    }
  }
  /* USER CODE END 5 */
}

// => Motor.c/Motor.h
void uart_protocol_register_command_handler(uart_command_t command, uart_command_handler_t handler) {
    if (command < CMD_MAX_COMMANDS) {command_handlers[command] = handler;}
}


/*
In motor_control.c:

#include "motor_control.h"
#include "uart_protocol.h" // Nhìn thấy API của thư viện UART

extern volatile uint32_t uart_rx_timestamp;

// Các hàm xử lý thuộc CHÍNH CHỦ thư viện Motor
void motor_handle_start(uint16_t data, uint8_t seq) {
    uint32_t current_time = DWT_GetMicroseconds();

    DEBUG_LOG_INFO("Motor Speed set to: %u | Latency from UART: %lu us", data, current_time - uart_rx_timestamp);

    // Execute command...
    // status_post_ack(SRC_MOTOR, ACK_MOTOR, ..., seq);
}
void motor_handle_stop(uint16_t data, uint8_t seq)  {
    (void)data;
    (void)seq;
}
void motor_handle_speed(uint16_t data, uint8_t seq) {}

void motor_init(void) {
    // Thư viện Motor tự đăng ký các hàm của mình vào bảng của UART
    uart_register_callback(CMD_START, motor_handle_start);
    uart_register_callback(CMD_STOP, motor_handle_stop);
    uart_register_callback(CMD_SET_SPEED, motor_handle_speed);
}
*/