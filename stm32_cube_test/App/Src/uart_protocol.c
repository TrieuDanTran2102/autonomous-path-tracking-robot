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
    if (packet.header != PACKET_HEADER || packet.footer != PACKET_FOOTER) {
        status_post_error(SRC_UART, ERR_UART_BAD_HEADER_FOOTER, packet.header, packet.footer);
        return 0;
    }

    if (packet.data_length != 2U) {
        status_post_error(SRC_UART, ERR_UART_BAD_LENGTH, packet.data_length, 0);
        return 0;
    }

    uint16_t calculated_checksum = packet.header + packet.command + packet.data_length + (packet.data & 0xFF) + ((packet.data >> 8) & 0xFF);    
    if (calculated_checksum != packet.checksum) {
        status_post_error(SRC_UART, ERR_UART_BAD_CHECKSUM, packet.checksum, calculated_checksum);
        return 0;
    }
    
    // Call execution function from table => Push into queue, uart countinue receiving new packet
    // if (packet.command < CMD_MAX_COMMANDS && command_handlers[packet.command] != NULL) {
    //     command_handlers[packet.command](packet.data);
    // }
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
            status_post_ack(SRC_UART, ACK_UART, latency_us);
        }
    }
  }
  /* USER CODE END 5 */
}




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