#ifndef ROBOT_PROTOCOL_H
#define ROBOT_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#define ROBOT_PROTOCOL_SOF 0xA5U
#define ROBOT_PROTOCOL_MAX_PAYLOAD 256U

typedef enum
{
    ROBOT_MSG_HEARTBEAT = 0x01,
    ROBOT_MSG_POSE = 0x10,
    ROBOT_MSG_PATH_CHUNK = 0x11,
    ROBOT_MSG_COMMAND = 0x12,
    ROBOT_MSG_TELEMETRY = 0x20,
    ROBOT_MSG_FAULT = 0x21
} robot_message_type_t;

uint16_t robot_protocol_crc16(const uint8_t *data, size_t length);

#endif
