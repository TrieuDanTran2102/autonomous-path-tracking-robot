#include <stdio.h>
#include "sdkconfig.h"
#include "esp_err.h"

#include "uart_protocol.h"
#include "status.h"

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"

static const char *TAG_TEST = "UART_TEST";

static void uartTestTask(void *arg)
{
    while (1) {
        esp_err_t err;

        err = uart_protocol_send(CMD_IDLE, 0);
        ESP_LOGI(TAG_TEST, "Send CMD_IDLE, result=%s",
                 esp_err_to_name(err));
        vTaskDelay(pdMS_TO_TICKS(5000));

        err = uart_protocol_send(CMD_SET_SPEED, 100);
        ESP_LOGI(TAG_TEST, "Send CMD_SET_SPEED, data=100, result=%s",
                 esp_err_to_name(err));
        vTaskDelay(pdMS_TO_TICKS(5000));

        err = uart_protocol_send(CMD_SET_DIRECTION, 1);
        ESP_LOGI(TAG_TEST, "Send CMD_SET_DIRECTION, data=1, result=%s",
                 esp_err_to_name(err));
        vTaskDelay(pdMS_TO_TICKS(5000));

        err = uart_protocol_send(CMD_STOP, 0);
        ESP_LOGI(TAG_TEST, "Send CMD_STOP, result=%s",
                 esp_err_to_name(err));
        vTaskDelay(pdMS_TO_TICKS(10000));
    }
}

void app_main(void)
{
    ESP_ERROR_CHECK(status_init());
    ESP_ERROR_CHECK(uart_protocol_init());
    
    xTaskCreate(uartTestTask, "uartTestTask", 3072, NULL, 5, NULL);

    // while (1)
    // {
    //     uart_protocol_send(CMD_START, 0x0123);
    //     vTaskDelay(pdMS_TO_TICKS(1000));    
    // }
    // uart_protocol_send(CMD_START, 0x0123);
    // vTaskDelay(pdMS_TO_TICKS(1000));
}
