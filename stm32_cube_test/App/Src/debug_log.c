#include "debug_log.h"

#include <stdio.h>

#define DEBUG_LOG_BUFFER_SIZE 384U
#define DEBUG_LOG_TX_TIMEOUT_MS 20U

static UART_HandleTypeDef *debug_uart;
static uint8_t transmit_in_progress;

static const char *level_name(debug_log_level_t level)
{
    switch (level)
    {
    case DEBUG_LOG_LEVEL_DEBUG:   return "DEBUG";
    case DEBUG_LOG_LEVEL_INFO:    return "INFO";
    case DEBUG_LOG_LEVEL_WARNING: return "WARN";
    case DEBUG_LOG_LEVEL_ERROR:   return "ERROR";
    default:                      return "UNKNOWN";
    }
}

void debug_log_init(UART_HandleTypeDef *uart)
{
    debug_uart = uart;
    transmit_in_progress = 0U;
}

int debug_log_vprintf(debug_log_level_t level, const char *format, va_list args)
{
    char buffer[DEBUG_LOG_BUFFER_SIZE];
    int prefix_length;
    int message_length;
    uint16_t transmit_length;

    if ((debug_uart == NULL) || (format == NULL) || (transmit_in_progress != 0U)) return -1;

    transmit_in_progress = 1U;
    prefix_length = snprintf(buffer, sizeof(buffer), "[%10lu] %s: ",
                             (unsigned long)HAL_GetTick(), level_name(level));
    if ((prefix_length < 0) || ((size_t)prefix_length >= sizeof(buffer)))
    {
        transmit_in_progress = 0U;
        return -1;
    }

    message_length = vsnprintf(&buffer[prefix_length], sizeof(buffer) - (size_t)prefix_length,
                               format, args);
    if (message_length < 0)
    {
        transmit_in_progress = 0U;
        return -1;
    }

    transmit_length = (uint16_t)(prefix_length + (uint32_t)message_length);
    if (transmit_length > (DEBUG_LOG_BUFFER_SIZE - 3U))
        transmit_length = DEBUG_LOG_BUFFER_SIZE - 3U;

    buffer[transmit_length++] = '\r';
    buffer[transmit_length++] = '\n';

    if (HAL_UART_Transmit(debug_uart, (uint8_t *)buffer, transmit_length,
                          DEBUG_LOG_TX_TIMEOUT_MS) != HAL_OK)
    {
        transmit_in_progress = 0U;
        return -1;
    }

    transmit_in_progress = 0U;
    return (int)transmit_length;
}

int debug_log_printf(debug_log_level_t level, const char *format, ...)
{
    int result;
    va_list args;

    va_start(args, format);
    result = debug_log_vprintf(level, format, args);
    va_end(args);
    return result;
}
