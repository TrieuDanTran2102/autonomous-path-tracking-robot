#include "status.h"

extern osThreadId_t taskStatusHandle;
extern const osThreadAttr_t taskStatus_attributes;
extern osMessageQueueId_t statusQueueHandle;
extern const osMessageQueueAttr_t statusQueue_attributes;

extern UART_HandleTypeDef huart3;

void status_init(void) {
    statusQueueHandle = osMessageQueueNew(16, sizeof(status_event_t), &statusQueue_attributes);
    taskStatusHandle = osThreadNew(taskStatus_handle, NULL, &taskStatus_attributes);
}

int status_post_ack(status_src_t src, status_id_t code, uint32_t timestamp) {
    status_event_t ev = {src, code, timestamp, 0, osKernelGetTickCount()};
    if (osMessageQueuePut(statusQueueHandle, &ev, 0, 0) != osOK) {
        return 0;
    };
    return 1;
}

int status_post_error(status_src_t src, status_id_t code, uint16_t arg0, uint16_t arg1) {
    status_event_t ev = {src, code, arg0, arg1, osKernelGetTickCount()};
    if (osMessageQueuePut(statusQueueHandle, &ev, 0, 0) != osOK) {
        return 0;
    }
    return 1;
}

static const char *src_name(uint8_t s) {
    switch (s)
    {
    case SRC_UART:  return "UART";
    case SRC_MOTOR: return "MOTOR";
    default:        return "SYS";
    }
}

static void handle_ack(const status_event_t *ev) {
    uart_packet_t packet;
    // uart_protocol_encode(&packet, (uint8_t)ev->code, ev->arg0);
    uart_protocol_encode(&packet, (uint8_t)ev->code, 500);
    HAL_UART_Transmit(&huart3, (uint8_t*)&packet, sizeof(packet), ev->arg0);
    if (ev->code == ACK_UART) {
        DEBUG_LOG_INFO("%s - Command Valid. Start Execution (%lu us)", src_name(ev->src), ev->arg0);
    } else {
        DEBUG_LOG_INFO("%s - Command Executed (%lu us)", src_name(ev->src), ev->arg0);
    }    
}

static void handle_uart_bad_header(const status_event_t *ev) {
    uart_packet_t packet;
    uart_protocol_encode(&packet, (uint8_t)ev->code, ev->arg0);
    HAL_UART_Transmit(&huart3, (uint8_t*)&packet, sizeof(packet), 100);
    DEBUG_LOG_ERROR("%s - Bad header. rx: H=0x%02X exp: H=0x%02X",src_name(ev->src), ev->arg0, ev->arg1);
}

static void handle_uart_bad_footer(const status_event_t *ev) {
    uart_packet_t packet;
    uart_protocol_encode(&packet, (uint8_t)ev->code, ev->arg0);
    HAL_UART_Transmit(&huart3, (uint8_t*)&packet, sizeof(packet), 100);
    DEBUG_LOG_ERROR("%s - Bad footer. rx: F=0x%02X exp: F=0x%02X", src_name(ev->src), ev->arg0, ev->arg1);
}

static void handle_uart_bad_length(const status_event_t *ev) {
    uart_packet_t packet;
    uart_protocol_encode(&packet, (uint8_t)ev->code, ev->arg0);
    HAL_UART_Transmit(&huart3, (uint8_t*)&packet, sizeof(packet), 100);
    DEBUG_LOG_ERROR("%s - Bad data length. rx=0x%02X, exp=0x02", src_name(ev->src), ev->arg0);
}

static void handle_uart_bad_crc(const status_event_t *ev) {
    uart_packet_t packet;
    uart_protocol_encode(&packet, (uint8_t)ev->code, ev->arg0);
    HAL_UART_Transmit(&huart3, (uint8_t*)&packet, sizeof(packet), 100);
    DEBUG_LOG_ERROR("%s - Bad crc. rx=0x%02X, exp=0x%02X", src_name(ev->src), ev->arg0, ev->arg1);
}

const status_handle_t status_handlers[] = {
    [ACK_UART]                   = handle_ack,
    [ERR_UART_BAD_HEADER]        = handle_uart_bad_header,
    [ERR_UART_BAD_FOOTER]        = handle_uart_bad_footer,
    [ERR_UART_BAD_LENGTH]        = handle_uart_bad_length,
    [ERR_UART_BAD_CRC]           = handle_uart_bad_crc,

    [ACK_MOTOR]                  = handle_ack
};

void taskStatus_handle(void *argument)
{
  /* USER CODE BEGIN taskStatus_handle */
  status_event_t ev;
  /* Infinite loop */
  for(;;)
  {
    if (osMessageQueueGet(statusQueueHandle, &ev, NULL, osWaitForever) == osOK) {
        status_handlers[ev.code](&ev);
    }
  }
  /* USER CODE END taskStatus_handle */
}