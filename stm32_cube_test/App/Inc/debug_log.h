#ifndef DEBUG_LOG_H
#define DEBUG_LOG_H

#include "stm32f4xx_hal.h"

#include <stdarg.h>

typedef enum
{
    DEBUG_LOG_LEVEL_DEBUG = 0,
    DEBUG_LOG_LEVEL_INFO,
    DEBUG_LOG_LEVEL_WARNING,
    DEBUG_LOG_LEVEL_ERROR
} debug_log_level_t;

/*
 * The selected UART must already have been initialized by CubeMX.
 * Do not call debug_log_printf() from an interrupt handler.
 */
void debug_log_init(UART_HandleTypeDef *uart);
int debug_log_vprintf(debug_log_level_t level, const char *format, va_list args);
int debug_log_printf(debug_log_level_t level, const char *format, ...);

#define DEBUG_LOG_DEBUG(...)   debug_log_printf(DEBUG_LOG_LEVEL_DEBUG, __VA_ARGS__)
#define DEBUG_LOG_INFO(...)    debug_log_printf(DEBUG_LOG_LEVEL_INFO, __VA_ARGS__)
#define DEBUG_LOG_WARNING(...) debug_log_printf(DEBUG_LOG_LEVEL_WARNING, __VA_ARGS__)
#define DEBUG_LOG_ERROR(...)   debug_log_printf(DEBUG_LOG_LEVEL_ERROR, __VA_ARGS__)

#endif
