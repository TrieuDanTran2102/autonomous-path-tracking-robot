from robot_pi.uart import PacketParser, crc8_autosar, encode


def test_stm32_contract_vectors() -> None:
    assert crc8_autosar(b"123456789") == 0xDF
    assert encode(1, 0x0123, 1).hex().upper() == "AA01022301019E55"


def test_parser_fragmentation_and_bad_crc_resync() -> None:
    valid = encode(0x10, 23, 7)
    bad = bytearray(valid)
    bad[6] ^= 0x80
    parser = PacketParser()
    assert list(parser.feed(b"noise" + bad + valid[:3])) == []
    decoded = list(parser.feed(valid[3:]))
    assert len(decoded) == 1
    assert (decoded[0].message_id, decoded[0].data, decoded[0].seq) == (0x10, 23, 7)
    assert parser.invalid_frames >= 1
