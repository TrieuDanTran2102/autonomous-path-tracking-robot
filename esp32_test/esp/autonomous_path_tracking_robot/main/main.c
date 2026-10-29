#include <stdio.h>
#include "sdkconfig.h"

#include "uart_protocol.h"

#include "driver/uart.h"

#define TEST_UART  UART_NUM_1
#define TX_PIN     43
#define RX_PIN     44

void app_main(void)
{
    // const uart_config_t cfg = {
    //     .baud_rate  = 115200,
    //     .data_bits  = UART_DATA_8_BITS,
    //     .parity     = UART_PARITY_DISABLE,
    //     .stop_bits  = UART_STOP_BITS_1,
    //     .flow_ctrl  = UART_HW_FLOWCTRL_DISABLE,
    //     .source_clk = UART_SCLK_DEFAULT,
    // };

    // uart_driver_install(TEST_UART, 256, 0, 0, NULL, 0);
    // uart_param_config(TEST_UART, &cfg);
    // uart_set_pin(TEST_UART, TX_PIN, RX_PIN, UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);

    // while (1) {
    //     uart_write_bytes(TEST_UART, "hello world\r\n", 13);
    //     vTaskDelay(pdMS_TO_TICKS(1000));
    // }

    uart_protocol_init();
    
    while (1)
    {
        uart_protocol_send(CMD_START, 0x0123);
        vTaskDelay(pdMS_TO_TICKS(1000));    
    }    
}
