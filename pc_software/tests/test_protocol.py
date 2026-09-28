from autonomous_robot_pc.communication.protocol import crc16_modbus


def test_crc16_modbus_known_vector() -> None:
    assert crc16_modbus(b"123456789") == 0x4B37
