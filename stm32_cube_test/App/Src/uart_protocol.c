#include "uart_protocol.h"
#include "link_watchdog.h"
#include "motor_cmd.h"

extern UART_HandleTypeDef huart3;
extern osThreadId_t taskUartHandle;
extern const osThreadAttr_t taskUart_attributes;

/* At 115200 8N1 a 512-byte lap takes at least 44.4 ms. Leave margin
 * for tick quantization and discard any window that might contain a lap. */
#define RX_RING_SIZE 512U
#define RX_MAX_WINDOW_MS 40U
#define RX_RETRY_MS 20U
#define RX_ERROR_REPORT_MS 100U

static volatile uint8_t rx_ring[RX_RING_SIZE];
static uint8_t rx_batch[RX_RING_SIZE];
static volatile uint32_t rx_fault;
static volatile uart_rx_diagnostics_t uart_rx_diag;

static uint8_t candidate[UART_FRAME_SIZE];
static uint16_t rx_cursor;
static uint8_t candidate_len;
static uint8_t error_reported;
static uint32_t last_error_ms;
static uint32_t cursor_ms;
static uint32_t cursor_cycles;

void uart_protocol_init(void)
{
    DWT_Init();
    link_watchdog_init();
    taskUartHandle = osThreadNew(uartTask_handle, NULL, &taskUart_attributes);
    if (taskUartHandle == NULL) ++uart_rx_diag.task_start_failures;
}

uart_rx_diagnostics_t uart_protocol_rx_diagnostics(void)
{
    return uart_rx_diag;
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
    if (huart == &huart3) {
        uart_rx_diag.last_hal_error = huart->ErrorCode;
        ++uart_rx_diag.uart_errors;
        rx_fault = 1U;
    }
}
// CRC-8/AUTOSAR: poly 0x2F, init 0xFF, xorout 0xFF, MSB-first (khong dao bit)
#define CRC8_POLY   0x2FU
#define CRC8_INIT   0xFFU
#define CRC8_XOROUT 0xFFU

static const uint8_t crc8_nibble_tbl[16] = {
    0x00, 0x2F, 0x5E, 0x71, 0xBC, 0x93, 0xE2, 0xCD,
    0x57, 0x78, 0x09, 0x26, 0xEB, 0xC4, 0xB5, 0x9A
};

// Test vector: crc8_autosar("123456789", 9) == 0xDF
static uint8_t crc8_autosar(const uint8_t *data, size_t length)
{
    uint8_t crc = CRC8_INIT;

    while (length--)
    {
        crc ^= *data++;
        crc = (uint8_t)(crc << 4) ^ crc8_nibble_tbl[crc >> 4];
        crc = (uint8_t)(crc << 4) ^ crc8_nibble_tbl[crc >> 4];
    }
    return (uint8_t)(crc ^ CRC8_XOROUT);
}

// CRC tren 5 byte: command, data_length, data (thap), data (cao), seq. Header/footer khong nam trong vung CRC.
static uint8_t calculate_crc(uint8_t command, uint8_t data_length, uint16_t data, uint8_t seq)
{
    uint8_t buf[5] = {
        command,
        data_length,
        (uint8_t)(data & 0xFF),
        (uint8_t)((data >> 8) & 0xFF),
        seq
    };
    return crc8_autosar(buf, sizeof(buf));
}

void uart_protocol_encode(uart_packet_t *packet, uint8_t command, uint16_t data, uint8_t seq) {
    if (packet == NULL) return;
    *packet = (uart_packet_t){
        .header = PACKET_HEADER,
        .command = command,
        .data_length = PACKET_DATA_LEN,
        .data = data,
        .seq = seq,
        .crc = calculate_crc(command, PACKET_DATA_LEN, data, seq),
        .footer = PACKET_FOOTER
    };
}

static void malformed(status_id_t code, uint8_t actual, uint8_t expected)
{
    ++uart_rx_diag.malformed;
    uint32_t now = HAL_GetTick();
    if (!error_reported || now - last_error_ms >= RX_ERROR_REPORT_MS) {
        error_reported = 1U;
        last_error_ms = now;
        if (!status_post_error(SRC_UART, code, actual, expected, PACKET_SEQ_NONE))
            ++uart_rx_diag.status_drops;
    }
}

static int valid_frame(const uart_packet_t *packet)
{
    if (packet->footer != PACKET_FOOTER) {
        malformed(ERR_UART_BAD_FOOTER, packet->footer, PACKET_FOOTER);
        return 0;
    }
    if (packet->data_length != PACKET_DATA_LEN) {
        malformed(ERR_UART_BAD_LENGTH, packet->data_length, 0);
        return 0;
    }
    uint8_t crc = calculate_crc(packet->command, packet->data_length, packet->data, packet->seq);
    if (crc != packet->crc) {
        malformed(ERR_UART_BAD_CRC, packet->crc, crc);
        return 0;
    }
    return 1;
}
static uint8_t last_seq;

static status_id_t sequence_error(uint8_t seq)
{
    if (seq == PACKET_SEQ_NONE) return ERR_UART_SYNC_REQUIRED;
    if (last_seq == PACKET_SEQ_NONE) return 0;
    if (seq == last_seq) return ERR_UART_SEQ_DUP;
    uint8_t expected = last_seq % 255U + 1U;
    uint8_t ahead = ((int)seq - (int)expected + 255) % 255;
    if (ahead == 0U) return 0;
    return ahead <= 127U ? ERR_UART_SEQ_GAP : ERR_UART_SEQ_BACK;
}

static void accept_frame(const uart_packet_t *p, uint32_t rx_cycles)
{
    uint32_t value = p->data;
    /* The speed opcode uses both data bytes as payload, including 0/0. */
    if ((value == 0U && p->command != CMD_SET_REAR_SPEED_PERCENT) ||
        p->command == CMD_HEARTBEAT)
        value = DWT_CyclesToUs(DWT_GetCycles() - rx_cycles);
    status_id_t ack = p->command == CMD_HEARTBEAT ? ACK_HEARTBEAT : ACK_UART;
    if (p->command == CMD_HEARTBEAT && p->seq == PACKET_SEQ_NONE)
        ++uart_rx_diag.heartbeat_received;
    if (!status_post_ack(SRC_UART, ack, value, p->seq))
        ++uart_rx_diag.status_drops;
    link_watchdog_feed(link_now_ms());

    if (p->command == CMD_HEARTBEAT) return;
    if (p->command == CMD_SYNC) {
        int synced = p->seq != PACKET_SEQ_NONE && motor_cmd_sync(p->data);
        if (synced) last_seq = p->seq;
        status_post_ack(SRC_UART, synced ? ACK_SYNC : ERR_UART_SYNC_REQUIRED,
                        p->data, p->seq);
        return;
    }

    status_id_t error = sequence_error(p->seq);
    if (p->command == CMD_STOP) {
        if (error) status_post_ack(SRC_UART, error, p->data, p->seq);
        if (motor_cmd_post(p->command, p->data, p->seq, rx_cycles) && !error)
            last_seq = p->seq;
        return;
    }
    uint8_t flags = motor_cmd_flags(p->command);
    if (!(flags & MCF_KNOWN)) {
        status_post_ack(SRC_MOTOR, ERR_MOTOR_INVALID_CMD, p->data, p->seq);
        return;
    }
    if (error) {
        if (error == ERR_UART_SEQ_GAP) motor_cmd_sequence_gap();
        status_post_ack(SRC_UART, error, p->data, p->seq);
        return;
    }
    if (flags & MCF_EXIT_FAILSAFE) {
        link_watchdog_on_start();
        status_post_ack(SRC_UART, ACK_LINK_RECOVERED, p->data, p->seq);
    }
    if ((flags & MCF_MOTION) && !motor_cmd_post(p->command, p->data, p->seq, rx_cycles))
        return;
    last_seq = p->seq;
}

static void parse_byte(uint8_t byte, uint32_t rx_cycles)
{
    if (candidate_len == 0U && byte != PACKET_HEADER) {
        malformed(ERR_UART_BAD_HEADER, byte, PACKET_HEADER);
        return;
    }
    candidate[candidate_len++] = byte;
    if (candidate_len < UART_FRAME_SIZE) return;

    uart_packet_t packet;
    memcpy(&packet, candidate, sizeof(packet));
    if (valid_frame(&packet)) {
        candidate_len = 0U;
        accept_frame(&packet, rx_cycles);
        return;
    }

    /* Keep a possible header inside the rejected candidate. Payload and CRC
     * may themselves contain 0xAA, so only a validated candidate is consumed. */
    uint8_t next = 1U;
    while (next < UART_FRAME_SIZE && candidate[next] != PACKET_HEADER) ++next;
    candidate_len = UART_FRAME_SIZE - next;
    memmove(candidate, candidate + next, candidate_len);
}

static uint16_t dma_position(void)
{
    /* NDTR can read as either zero or RX_RING_SIZE at the reload boundary. */
    return (RX_RING_SIZE - __HAL_DMA_GET_COUNTER(huart3.hdmarx)) % RX_RING_SIZE;
}

static HAL_StatusTypeDef start_rx(void)
{
    DMA_HandleTypeDef *dma = huart3.hdmarx;

    if (dma->Init.Mode != DMA_CIRCULAR) return HAL_ERROR;
    if (HAL_UART_AbortReceive(&huart3) != HAL_OK) return HAL_ERROR;
    /* HAL may have already cleared DMAR on a DMA error. Finish stopping the
     * RX stream separately if it is still busy, without touching TX. */
    if (dma->State == HAL_DMA_STATE_BUSY && HAL_DMA_Abort(dma) != HAL_OK)
        return HAL_ERROR;
    if ((dma->Instance->CR & DMA_SxCR_EN) != 0U) return HAL_BUSY;
    if (dma->State != HAL_DMA_STATE_READY && HAL_DMA_Init(dma) != HAL_OK)
        return HAL_ERROR;

    rx_fault = 0U;
    candidate_len = 0U;
    rx_cursor = 0U;
    cursor_ms = HAL_GetTick();
    cursor_cycles = DWT_GetCycles();
    HAL_StatusTypeDef status = HAL_UART_Receive_DMA(&huart3, (uint8_t *)rx_ring, RX_RING_SIZE);
    if (status == HAL_OK) {
        /* Polling also sees short frames. Keep the DMA error IRQ enabled. */
        __HAL_DMA_DISABLE_IT(dma, DMA_IT_HT | DMA_IT_TC);
    }
    return status;
}

static void poll_rx(void)
{
    uint32_t sampled_ms = HAL_GetTick();
    uint32_t sampled_cycles = DWT_GetCycles();
    uint16_t producer = dma_position();
    uint16_t count = (producer + RX_RING_SIZE - rx_cursor) % RX_RING_SIZE;

    /* Stage the bytes so nothing reaches the parser until the entire copy
     * is inside a window in which the DMA could not lap the consumer. */
    uint16_t pos = rx_cursor;
    for (uint16_t i = 0; i < count; ++i) {
        rx_batch[i] = rx_ring[pos];
        pos = (pos + 1U) % RX_RING_SIZE;
    }

    if (rx_fault) {
        candidate_len = 0U;
        return;
    }
    if (HAL_GetTick() - cursor_ms >= RX_MAX_WINDOW_MS ||
        DWT_CyclesToUs(DWT_GetCycles() - cursor_cycles) >= RX_MAX_WINDOW_MS * 1000U) {
        ++uart_rx_diag.overrun_windows;
        candidate_len = 0U;
        sampled_ms = HAL_GetTick();
        sampled_cycles = DWT_GetCycles();
        producer = dma_position();
        count = 0U;
    }

    rx_cursor = producer;
    cursor_ms = sampled_ms;
    cursor_cycles = sampled_cycles;
    uart_rx_diag.bytes_received += count;
    for (uint16_t i = 0; i < count; ++i) parse_byte(rx_batch[i], sampled_cycles);
}

void uartTask_handle(void *argument)
{
    (void)argument;
    uint32_t retry_ticks = (RX_RETRY_MS * osKernelGetTickFreq() + 999U) / 1000U;
    rx_fault = 1U;
    for (;;) {
        if (rx_fault && start_rx() != HAL_OK) {
            rx_fault = 1U;
            ++uart_rx_diag.restart_failures;
            osDelay(retry_ticks);
            continue;
        }
        if (!rx_fault) poll_rx();
        osDelay(1U);
    }
}
