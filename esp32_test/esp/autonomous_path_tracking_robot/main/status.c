#include "status.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_log.h"

#include "uart_protocol.h"
#include "string.h"

static const char *TAG = "status";
static QueueHandle_t statusQueue;
static void statusTask_handle(void *arg);

esp_err_t status_init(void) {
    statusQueue = xQueueCreate(STATUS_QUEUE_LEN, sizeof(status_msg_t));
    if (!statusQueue) return ESP_ERR_NO_MEM;
    if (xTaskCreatePinnedToCore(&statusTask_handle, "statusTask", STATUS_TASK_STACK, NULL, STATUS_TASK_PRIO, NULL, STATUS_TASK_CORE) != pdPASS) {
        ESP_LOGE(TAG, "failed to create status tasks");
        return ESP_ERR_NO_MEM;
    }
    return ESP_OK;
}

int status_post(uint8_t command, uint16_t data) {
    status_msg_t msg = {
        .id     = command,
        .data   = data
    };
    if (xQueueSend(statusQueue, &msg, 0U) != pdPASS) {return 0;}
    return 1;
}

const char *status_to_str(uint8_t s) {
    switch (s) {
    case ACK_UART:                   return "ACK_UART";
    case ERR_UART_BAD_HEADER:        return "ERR_UART_BAD_HEADER";
    case ERR_UART_BAD_FOOTER:        return "ERR_UART_BAD_FOOTER";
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

static void handle_uart_ack(status_msg_t *msg) {
    // char log_buff[128];
    // snprintf(log_buff, sizeof(log_buff), "\n[INFO] %s Command Valid (%u us)",status_to_str(msg->id), msg->data);
    // uart_write_bytes(UART_PORT, &log_buff, strlen(log_buff));
    ESP_LOGI(TAG, "%s Command Valid (%lu us)", status_to_str(msg->id), msg->data);
}

static void handle_motor_ack(status_msg_t *msg) {
    // char log_buff[128];
    // snprintf(log_buff, sizeof(log_buff), "\n[INFO] %s Command Executed (%u us)",status_to_str(msg->id), msg->data);
    // uart_write_bytes(UART_PORT, &log_buff, strlen(log_buff));
    ESP_LOGI(TAG, "%s Command Executed (%lu us)", status_to_str(msg->id), msg->data);
}

static void handle_bad_header(status_msg_t *msg) {
    ESP_LOGE(TAG, "%s rx=0x%02X", status_to_str(msg->id), msg->data);
}

static void handle_bad_footer(status_msg_t *msg) {
    ESP_LOGE(TAG, "%s rx=0x%02X", status_to_str(msg->id), msg->data);
}

static void handle_bad_length(status_msg_t *msg) {
    ESP_LOGE(TAG, "%s rx=0x%02X", status_to_str(msg->id), msg->data);
}

static void handle_bad_checksum(status_msg_t *msg) {
    ESP_LOGE(TAG, "%s rx=0x%02X", status_to_str(msg->id), msg->data);
}

static const status_handle_t status_handlers[] = {
    [ACK_UART]                   = handle_uart_ack,
    [ERR_UART_BAD_HEADER]        = handle_bad_header,
    [ERR_UART_BAD_FOOTER]        = handle_bad_footer,
    [ERR_UART_BAD_LENGTH]        = handle_bad_length,
    [ERR_UART_BAD_CHECKSUM]      = handle_bad_checksum,

    [ACK_MOTOR]                  = handle_motor_ack
};

static void statusTask_handle(void *arg) {
    status_msg_t msg;
    for (;;) {
        if (xQueueReceive(statusQueue, &msg, portMAX_DELAY) == pdTRUE) {
            status_handlers[msg.id](&msg);
        }
    }
}