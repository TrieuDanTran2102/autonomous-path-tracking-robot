#include "usb_cdc.h"

#include "usbd_cdc.h"
#include "usbd_core.h"
#include "usbd_desc.h"

#define USB_RX_BUFFER_SIZE 256U
#define USB_TX_BUFFER_SIZE 4096U

static USBD_HandleTypeDef usb_device;
static uint8_t usb_rx_packet[CDC_DATA_FS_OUT_PACKET_SIZE];
static uint8_t usb_tx_packet[CDC_DATA_FS_IN_PACKET_SIZE];
static uint8_t rx_buffer[USB_RX_BUFFER_SIZE];
static uint8_t tx_buffer[USB_TX_BUFFER_SIZE];
static volatile uint16_t rx_head;
static volatile uint16_t rx_tail;
static uint16_t tx_head;
static uint16_t tx_tail;
static uint8_t usb_started;
static uint8_t line_coding[7] = {0x00, 0x10, 0x0E, 0x00, 0x00, 0x00, 0x08};

static int8_t cdc_init(void)
{
    USBD_CDC_SetTxBuffer(&usb_device, usb_tx_packet, 0U);
    USBD_CDC_SetRxBuffer(&usb_device, usb_rx_packet);
    return USBD_OK;
}

static int8_t cdc_deinit(void) { return USBD_OK; }

static int8_t cdc_control(uint8_t command, uint8_t *buffer, uint16_t length)
{
    if (command == CDC_SET_LINE_CODING && length == sizeof(line_coding))
        USBD_memcpy(line_coding, buffer, sizeof(line_coding));
    else if (command == CDC_GET_LINE_CODING && length == sizeof(line_coding))
        USBD_memcpy(buffer, line_coding, sizeof(line_coding));
    return USBD_OK;
}

static int8_t cdc_receive(uint8_t *buffer, uint32_t *length)
{
    for (uint32_t i = 0U; i < *length; ++i)
    {
        uint16_t next = (uint16_t)((rx_head + 1U) % USB_RX_BUFFER_SIZE);
        if (next != rx_tail)
        {
            rx_buffer[rx_head] = buffer[i];
            rx_head = next;
        }
    }
    USBD_CDC_SetRxBuffer(&usb_device, usb_rx_packet);
    return (int8_t)USBD_CDC_ReceivePacket(&usb_device);
}

static int8_t cdc_transmit_complete(uint8_t *buffer, uint32_t *length, uint8_t epnum)
{
    (void)buffer;
    (void)length;
    (void)epnum;
    return USBD_OK;
}

static USBD_CDC_ItfTypeDef cdc_interface = {
    cdc_init, cdc_deinit, cdc_control, cdc_receive, cdc_transmit_complete
};

int usb_cdc_init(void)
{
    if (USBD_Init(&usb_device, &VCP_Desc, 0U) != USBD_OK) return -1;
    if (USBD_RegisterClass(&usb_device, &USBD_CDC) != USBD_OK) return -1;
    if (USBD_CDC_RegisterInterface(&usb_device, &cdc_interface) != USBD_OK) return -1;
    if (USBD_Start(&usb_device) != USBD_OK) return -1;
    usb_started = 1U;
    return 0;
}

int usb_cdc_write(const uint8_t *data, uint16_t length)
{
    uint16_t available;
    if (!usb_started || data == NULL) return -1;
    available = (uint16_t)((tx_tail + USB_TX_BUFFER_SIZE - tx_head - 1U) % USB_TX_BUFFER_SIZE);
    if (length > available) return -1;
    for (uint16_t i = 0U; i < length; ++i)
    {
        uint16_t next = (uint16_t)((tx_head + 1U) % USB_TX_BUFFER_SIZE);
        tx_buffer[tx_head] = data[i];
        tx_head = next;
    }
    return (int)length;
}

int usb_cdc_read_byte(uint8_t *byte)
{
    if (byte == NULL || rx_tail == rx_head) return 0;
    *byte = rx_buffer[rx_tail];
    rx_tail = (uint16_t)((rx_tail + 1U) % USB_RX_BUFFER_SIZE);
    return 1;
}

void usb_cdc_process(void)
{
    USBD_CDC_HandleTypeDef *cdc;
    uint16_t length = 0U;
    if (!usb_started) return;
    if (usb_device.dev_state != USBD_STATE_CONFIGURED)
    {
        tx_tail = tx_head;
        return;
    }
    cdc = (USBD_CDC_HandleTypeDef *)usb_device.pClassData;
    if (cdc == NULL || cdc->TxState || tx_tail == tx_head) return;
    while (tx_tail != tx_head && length < sizeof(usb_tx_packet))
    {
        usb_tx_packet[length++] = tx_buffer[tx_tail];
        tx_tail = (uint16_t)((tx_tail + 1U) % USB_TX_BUFFER_SIZE);
    }
    USBD_CDC_SetTxBuffer(&usb_device, usb_tx_packet, length);
    (void)USBD_CDC_TransmitPacket(&usb_device);
}
