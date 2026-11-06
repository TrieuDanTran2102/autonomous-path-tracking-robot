#include "uart_protocol.h"
#include <stdint-gcc.h>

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

// static uint16_t calculate_checksum(uint8_t header, uint8_t command, uint8_t data_length, uint16_t data) {
//         return (uint16_t)(
//           header
//         + command
//         + data_length
//         + (data & 0xFFU)
//         + ((data >> 8) & 0xFFU)
//     );
// }

static const uint16_t crc16_nibble_tbl[16] = {
    0x0000, 0xCC01, 0xD801, 0x1400, 0xF001, 0x3C00, 0x2800, 0xE401,
    0xA001, 0x6C00, 0x7800, 0xB401, 0x5000, 0x9C01, 0x8801, 0x4400
};

static uint16_t crc16_modbus(const uint8_t *data, size_t length)
{
    uint16_t crc = 0xFFFF;

    while (length--)
    {
        crc ^= *data++;
        crc = (crc >> 4) ^ crc16_nibble_tbl[crc & 0x0F];
        crc = (crc >> 4) ^ crc16_nibble_tbl[crc & 0x0F];
    }
    return crc;
}

static uint16_t calculate_crc(uint8_t command, uint8_t data_length, uint16_t data)
{
    uint8_t buf[4] = {
        command,
        data_length,
        (uint8_t)(data & 0xFF),
        (uint8_t)((data >> 8) & 0xFF)
    };
    return crc16_modbus(buf, sizeof(buf));
}

void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data) {
    if (packet == NULL) return;
    *packet = (uart_packet_t){
        .header = PACKET_HEADER,
        .command = command,
        .data_length = PACKET_DATA_LEN,
        .data = data,
        // .checksum = calculate_checksum(PACKET_HEADER, command, 0x20, data),
        .crc = calculate_crc(command, PACKET_DATA_LEN, data),
        .footer = PACKET_FOOTER
    };
}

static int uart_protocol_process(void) {
    // static char log_buffer[128];
    // int len = snprintf(log_buffer, sizeof(log_buffer),
    //         "\nHeader: 0x%02X\r\n"
    //         "Command: 0x%02X\r\n"
    //         "Data Length: 0x%02X\r\n"
    //         "Data: 0x%04X\r\n"
    //         "Checksum: 0x%04X\r\n"
    //         "Footer: 0x%02X\r\n", 
    //         packet.header,
    //         packet.command,
    //         packet.data_length,
    //         packet.data,    
    //         packet.checksum,
    //         packet.footer
    //     );
    // HAL_UART_Transmit(&huart3, (uint8_t*)log_buffer, len, 100);

    // Validate the packet
    if (packet.header != PACKET_HEADER) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_HEADER, packet.header, PACKET_HEADER)) {
            DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    if (packet.footer != PACKET_FOOTER) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_FOOTER, packet.footer, PACKET_FOOTER)) {
            DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    if (packet.data_length != PACKET_DATA_LEN) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_LENGTH, packet.data_length, 0)) {
            DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    uint16_t calculated_crc = calculate_crc(packet.command, packet.data_length, packet.data); 
    if (calculated_crc != packet.crc) {
        if (!status_post_error(SRC_UART, ERR_UART_BAD_CRC, packet.crc, calculated_crc)) {
            DEBUG_LOG_ERROR("Status queue full. Status dropped");
        }
        return 0;
    }

    return 1;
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
            // if (!status_post_ack(SRC_UART, ACK_UART, latency_us)) {
            //     // DEBUG_LOG_ERROR("Status queue full; status dropped");
            // }
            status_post_ack(SRC_UART, ACK_UART, latency_us);

            // push packet vao commandQueue
                // Call execution function from table => Push into queue, uart countinue receiving new packet
                // if (packet.command < CMD_MAX_COMMANDS && command_handlers[packet.command] != NULL) {
                //     command_handlers[packet.command](packet.data);
                // }  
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
void motor_handle_start(uint16_t data) {
    uint32_t current_time = DWT_GetMicroseconds();

    DEBUG_LOG_INFO("Motor Speed set to: %u | Latency from UART: %lu us", data, current_time - uart_rx_timestamp);

    // Execute command...
}
void motor_handle_stop(uint16_t data)  {
    (void)data;
}
void motor_handle_speed(uint16_t data) {}

void motor_init(void) {
    // Thư viện Motor tự đăng ký các hàm của mình vào bảng của UART
    uart_register_callback(CMD_START, motor_handle_start);
    uart_register_callback(CMD_STOP, motor_handle_stop);
    uart_register_callback(CMD_SET_SPEED, motor_handle_speed);
}
*/