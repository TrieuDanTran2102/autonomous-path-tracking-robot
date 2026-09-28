#ifndef APP_CONFIG_H
#define APP_CONFIG_H

#define APP_UART_BAUD_RATE 921600
#define APP_PC_TCP_PORT 9000
#define APP_HEARTBEAT_PERIOD_MS 200
#define APP_LINK_TIMEOUT_MS 1000

/* GPIO numbers must be confirmed in hardware/wiring/pin_mapping.csv. */
#define APP_UART_TX_GPIO (-1)
#define APP_UART_RX_GPIO (-1)

#endif
