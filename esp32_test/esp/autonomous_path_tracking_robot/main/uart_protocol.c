#include "include/uart_protocol.h"

#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_log.h"

static const char *TAG = "uart";
static QueueHandle_t uartTxQueue;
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

    ESP_ERROR_CHECK(uart_driver_install(UART_PORT, RX_BUF_SIZE, 0, 0, NULL, 0));
    ESP_ERROR_CHECK(uart_param_config(UART_PORT, &uc));
    ESP_ERROR_CHECK(uart_set_pin(UART_PORT, pinTX, pinRX, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE));

    uartTxQueue = xQueueCreate(TX_QUEUE_LEN, sizeof(uart_packet_t));
    if (!uartTxQueue) return ESP_ERR_NO_MEM;
    if (xTaskCreatePinnedToCore(&uartTxTask_handle, "uartTxTask",  UART_TASK_STACK, NULL, UART_TX_TASK_PRIO, NULL, UART_TASK_CORE) != pdPASS ||
        xTaskCreatePinnedToCore(&uartRxTask_handle, "uartRxTask",  UART_TASK_STACK, NULL, UART_RX_TASK_PRIO, NULL, UART_TASK_CORE) != pdPASS) 
    {
        ESP_LOGE(TAG, "failed to create uart tasks");
        return ESP_ERR_NO_MEM;
    }

    return ESP_OK;
}

esp_err_t uart_protocol_send(uart_command_t command, uint16_t data) {
    if (!uartTxQueue) return ESP_ERR_INVALID_STATE;
    if (command >= CMD_MAX_COMMANDS) return ESP_ERR_INVALID_ARG;

    const uint8_t data_length = sizeof(uint16_t);
    uint16_t checksum = PACKET_HEADER + command + data_length + (data & 0xFF) + ((data >> 8) & 0xFF);

    const uart_packet_t packet = {
        .header      = PACKET_HEADER,
        .command     = (uint8_t)command,
        .data_length = data_length,
        .data        = data,
        .checksum    = checksum,
        .footer      = PACKET_FOOTER,
    };
    
    return (xQueueSend(uartTxQueue, &packet, 0) == pdTRUE ? ESP_OK : ESP_ERR_TIMEOUT);
}

static void uartTxTask_handle(void *arg) {
    uart_packet_t packet;
    for (;;) {
        if (xQueueReceive(uartTxQueue, &packet, portMAX_DELAY) == pdTRUE) {
            if(uart_write_bytes(UART_PORT, &packet, sizeof(packet))) {
                ESP_LOGI(TAG, "Send successfully!");
            }
            
        }
    }
}

static uint16_t calc_checksum(const uart_packet_t *packet)
{
    return (uint16_t)(
        packet->header
        + packet->command
        + packet->data_length
        + (packet->data & 0xFFU)
        + ((packet->data >> 8) & 0xFFU)
    );
}

static int validate_packet(const uart_packet_t *packet)
{
    if (packet->header != PACKET_HEADER) {
        ESP_LOGW(TAG, "Invalid header rx=0x%02X", packet->header);
        return 0;
    }

    if (packet->footer != PACKET_FOOTER) {
        ESP_LOGW(TAG, "Invalid footer: rx=0x%02X", packet->footer);
        return 0;
    }

    if (packet->data_length != PACKET_DATA_LEN) {
        ESP_LOGW(TAG, "Invalid data length rx=%u", (unsigned int)packet->data_length);
        return 0;
    }

    if (packet->checksum != calc_checksum(packet)) {
        ESP_LOGW(TAG, "Invalid checksum: rx=0x%04X, cal=0x%04X", packet->checksum, calc_checksum(packet));
        return 0;
    }

    return 1;
}

static void parse_byte(uint8_t byte)
{
    static uint8_t buffer[sizeof(uart_packet_t)];
    static size_t index = 0U;

    if (index == 0U) {                      /* hunt for header */
        if (byte != PACKET_HEADER) {
            return;
        }

        buffer[index++] = byte;
        return;
    }

    buffer[index++] = byte;

    if (index < sizeof(buffer)) {return;}
    index = 0U;                             /* full frame: validate, then reset */

    uart_packet_t packet;
    memcpy(&packet, buffer, sizeof(packet));

    if (!validate_packet(&packet)) {return;}

    if (!status_post(packet.command, packet.data)) {
        ESP_LOGW(TAG, "Status queue full. Status dropped");
    }
}

static void uartRxTask_handle(void *arg) {
    uint8_t rx[64];
    for (;;) {
        int n = uart_read_bytes(UART_PORT, rx, sizeof(rx), pdMS_TO_TICKS(20));
        for (int i = 0 ; i < n ; i++) parse_byte(rx[i]);
    } 
}