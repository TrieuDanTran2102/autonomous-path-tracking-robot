#include "include/uart_protocol.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_log.h"

static const char *TAG = "uart_protocol";
static QueueHandle_t uartTxQueue;
static QueueHandle_t uartRxQueue;
static void uartTxTask_handle(void *arg);
static void uartRxTask_handle(void *arg);


esp_err_t uart_protocol_init(void) {
    const uart_config_t uc = {
        .baud_rate = BAUD,
        .data_bits  = UART_DATA_8_BITS,
        .parity     = UART_PARITY_DISABLE,
        .stop_bits  = UART_STOP_BITS_1,
        .flow_ctrl  = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };

    uartTxQueue = xQueueCreate(TX_QUEUE_LEN, sizeof(uart_packet_t));
    uartRxQueue = xQueueCreate(RX_QUEUE_LEN, sizeof(uint8_t));
    if (!uartTxQueue | !uartRxQueue) return ESP_ERR_NO_MEM;
    if (xTaskCreatePinnedToCore(&uartTxTask_handle, "uartTxTask",  UART_TASK_STACK, NULL, UART_TX_TASK_PRIO, NULL, UART_TASK_CORE) != pdPASS ||
        xTaskCreatePinnedToCore(&uartRxTask_handle, "uartRxTask",  UART_TASK_STACK, NULL, UART_RX_TASK_PRIO, NULL, UART_TASK_CORE) != pdPASS) 
    {
        ESP_LOGE(TAG, "failed to create uart tasks");
        return ESP_ERR_NO_MEM;
    }

    ESP_ERROR_CHECK(uart_driver_install(UART_PORT, RX_BUF_SIZE, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_PORT, &uc));
    ESP_ERROR_CHECK(uart_set_pin(UART_PORT, pinTX, pinRX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));

    return ESP_OK;
}

esp_err_t uart_protocol_send(uart_command_t command, uint16_t data) {
    if (!uartTxQueue) return ESP_ERR_INVALID_STATE;
    if (command >= CMD_MAX_COMMANDS) return ESP_ERR_INVALID_ARG;

    const uint8_t data_length = sizeof(uint16_t);
    uint16_t checksum = HEADER + command + data_length + (data & 0xFF) + ((data >> 8) & 0xFF);

    const uart_packet_t packet = {
        .header      = HEADER,
        .command     = (uint8_t)command,
        .data_length = data_length,
        .data        = data,
        .checksum    = checksum,
        .footer      = FOOTER,
    };
    
    return (xQueueSend(uartTxQueue, &packet, 0) == pdTRUE ? ESP_OK : ESP_ERR_TIMEOUT);
}

static void uartTxTask_handle(void *arg) {
    uart_packet_t packet;
    for (;;) {
        if (xQueueReceive(uartTxQueue, &packet, portMAX_DELAY) == pdTRUE) {
            uart_write_bytes(UART_PORT, &packet, sizeof(packet));
        }
    }
}

const char *status_to_str(uint8_t s) {
    switch (s) {
    case ACK_UART:                   return "ACK_UART";
    case ERR_UART_BAD_HEADER_FOOTER: return "ERR_UART_BAD_HEADER_FOOTER";
    case ERR_UART_BAD_LENGTH:        return "ERR_UART_BAD_LENGTH";
    case ERR_UART_BAD_CHECKSUM:      return "ERR_UART_BAD_CHECKSUM";
    case ACK_MOTOR:                  return "ACK_MOTOR";
    case ERR_MOTOR_OVERCURRENT:      return "ERR_MOTOR_OVERCURRENT";
    case ERR_MOTOR_STALL:            return "ERR_MOTOR_STALL";
    case ERR_MOTOR_INVALID_CMD:      return "ERR_MOTOR_INVALID_CMD";
    case ERR_MOTOR_CMD_QUEUE_FULL:   return "ERR_MOTOR_CMD_QUEUE_FULL";
    case ERR_MOTOR_SPEED_RANGE:      return "ERR_MOTOR_SPEED_RANGE";
    default:                         return "UNKNOWN";
    }
}

static void uartRxTask_handle(void *arg) {
    uint8_t rx[64];
    for (;;) {
        int n = uart_read_bytes(UART_PORT, rx, sizeof(rx), pdMS_TO_TICKS(20));
        for (int i = 0 ; i < n ; i++) {}
    } 
}