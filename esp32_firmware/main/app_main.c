#include "esp_log.h"
#include "heartbeat.h"
#include "network_bridge.h"
#include "uart_bridge.h"
#include "wifi_manager.h"

static const char *TAG = "robot_gateway";

void app_main(void)
{
    ESP_LOGI(TAG, "ESP32 gateway skeleton starting");

    /* TODO: replace sequential placeholders with checked initialization. */
    wifi_manager_init();
    uart_bridge_init();
    network_bridge_init();
    heartbeat_start();
}
