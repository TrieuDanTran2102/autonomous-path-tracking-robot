idf_component_register(
    SRCS
        "app_main.c"
        "wifi_manager.c"
        "network_bridge.c"
        "uart_bridge.c"
        "heartbeat.c"
    INCLUDE_DIRS "."
    REQUIRES robot_protocol esp_wifi esp_event nvs_flash driver
)
