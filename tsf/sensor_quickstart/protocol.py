"""
USB Protocol Implementation for Robotiq Tactile Sensor
Based on the protocol from tactile_sensor_ui/src/communicator.cpp
"""

import re
import struct
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

# Protocol Constants
USB_PACKET_START_BYTE = 0x9A
USB_PACKET_MAX_SIZE = 64
USB_PACKET_HEADER_SIZE = 4
USB_PACKET_MAX_DATA_SIZE = 256

# Commands
USB_COMMAND_READ_SENSORS = 0x61
USB_COMMAND_AUTOSEND_SYNC_SENSORS = 0x58
USB_COMMAND_AUTOSEND_ASYNC_SENSORS = 0x59
USB_COMMAND_ENTER_BOOTLOADER = 0xE2
USB_COMMAND_GET_VERSION = 0XE3
USB_COMMAND_GET_DEVICES_INFO = 0xE4
USB_COMMAND_GET_IMU_RANGE = 0xE6
USB_COMMAND_SET_IMU_RANGE = 0xE7
STREAM_COMMANDS = (USB_COMMAND_READ_SENSORS, USB_COMMAND_AUTOSEND_SYNC_SENSORS, USB_COMMAND_AUTOSEND_ASYNC_SENSORS)

# Sensor Type Identifiers (high nibble)
SENSOR_TYPE_STATIC_TACTILE = 0x10
SENSOR_TYPE_DYNAMIC_TACTILE = 0x20
SENSOR_TYPE_ACCELEROMETER = 0x30
SENSOR_TYPE_GYROSCOPE = 0x40
SENSOR_TYPE_MAGNETOMETER = 0x50
SENSOR_TYPE_TEMPERATURE = 0x60
SENSOR_TYPE_TIMESTAMP = 0x70

# Sensor sizes
STATIC_TACTILE_SIZE = 28  # 7x4 grid (7 rows, 4 columns)
DYNAMIC_TACTILE_SIZE = 1
IMU_SIZE = 3  # 3 axes
NUM_FINGERS = 2

REPLY_TIMEOUT_S = 1.0

# Device info (0xE4): EEA_row_struct, one row for the hub then one per finger:
# id, hardware_version[4] = [product code, major, minor, patch], serial_number[8], production_year[2] (MSB first),
# checksum.
FIRST_FIRMWARE_WITH_DEVICES_INFO = (2, 1, 0)
DEVICE_INFO_ROW_SIZE = 16
DEVICE_INFO_ROW_COUNT = 1 + NUM_FINGERS
DEVICE_INFO_ROW_ID = 0x01
BLANK_HARDWARE_VERSIONS = ((0x00, 0x00, 0x00), (0xFF, 0xFF, 0xFF))
BLANK_PRODUCTION_YEARS = (0x0000, 0xFFFF)

# IMU full scale (0xE6 get, 0xE7 set [accel, gyro]): one ICM-20948 FS_SEL code, 0 to 3, per sensor. Both reply
# [f0 accel, f0 gyro, f1 accel, f1 gyro]; 0xFF while a finger's range is unknown (reconnecting, or no finger).
# Packets after the 0xE7 reply are at the new scale. Hubs before 2.4.0 don't answer: ±2 g / ±250 dps.
FIRST_FIRMWARE_WITH_IMU_RANGE = (2, 4, 0)
IMU_RANGE_REPLY_SIZE = 2 * NUM_FINGERS
ACCEL_FULL_SCALE_G = (2, 4, 8, 16)
GYRO_FULL_SCALE_DPS = (250, 500, 1000, 2000)
# The datasheet's sensitivities, rounded as it rounds them, rather than 32768 / full scale.
ACCEL_LSB_PER_G = (16384.0, 8192.0, 4096.0, 2048.0)
GYRO_LSB_PER_DPS = (131.0, 65.5, 32.8, 16.4)


@dataclass(frozen=True)
class ImuRange:
    """FS_SEL codes of the accelerometer and the gyroscope."""
    accel: int = 0
    gyro: int = 0

    def __post_init__(self):
        if not (0 <= self.accel < len(ACCEL_FULL_SCALE_G) and 0 <= self.gyro < len(GYRO_FULL_SCALE_DPS)):
            raise ValueError(f"IMU range codes must be 0 to 3, got accel {self.accel}, gyro {self.gyro}")

    @classmethod
    def from_units(cls, accel_g: int, gyro_dps: int) -> "ImuRange":
        if accel_g not in ACCEL_FULL_SCALE_G or gyro_dps not in GYRO_FULL_SCALE_DPS:
            raise ValueError(f"No IMU range of ±{accel_g} g / ±{gyro_dps} dps")
        return cls(ACCEL_FULL_SCALE_G.index(accel_g), GYRO_FULL_SCALE_DPS.index(gyro_dps))

    @property
    def accel_g(self) -> int:
        return ACCEL_FULL_SCALE_G[self.accel]

    @property
    def gyro_dps(self) -> int:
        return GYRO_FULL_SCALE_DPS[self.gyro]

    @property
    def lsb_per_g(self) -> float:
        return ACCEL_LSB_PER_G[self.accel]

    @property
    def lsb_per_dps(self) -> float:
        return GYRO_LSB_PER_DPS[self.gyro]

    def __str__(self):
        return f"±{self.accel_g} g / ±{self.gyro_dps} dps"


DEFAULT_IMU_RANGE = ImuRange()


@dataclass
class FingerData:
    """Data structure for a single finger"""
    new_data_available: bool = False  # True when this finger's data was updated in the current packet
    static_tactile: List[int] = None  # 28 uint16 values
    dynamic_tactile: int = 0  # 1 int16 value
    accelerometer: List[int] = None  # 3 int16 values [x, y, z]
    gyroscope: List[int] = None  # 3 int16 values [x, y, z]
    magnetometer: List[int] = None  # 3 int16 values [x, y, z]
    temperature: int = 0  # 1 int16 value
    timestamp: int = 0  # 1 uint16 value
    imu_range: ImuRange = DEFAULT_IMU_RANGE  # the scale of accelerometer and gyroscope
    # True between a 0xE7 and its reply: the fingers switch one after the other, so the scale is unknown.
    imu_range_settling: bool = False

    def __post_init__(self):
        if self.static_tactile is None:
            self.static_tactile = [0] * STATIC_TACTILE_SIZE
        if self.accelerometer is None:
            self.accelerometer = [0, 0, 0]
        if self.gyroscope is None:
            self.gyroscope = [0, 0, 0]
        if self.magnetometer is None:
            self.magnetometer = [0, 0, 0]


@dataclass
class SensorData:
    """Complete sensor data for all fingers"""
    timestamp_ms: int = 0
    fingers: List[FingerData] = None

    def __post_init__(self):
        if self.fingers is None:
            self.fingers = [FingerData() for _ in range(NUM_FINGERS)]


class UsbPacketParser:
    """Parser for USB packets from tactile sensor"""

    def __init__(self):
        self.buffer = bytearray()
        self.sensor_data = SensorData()
        self.packet_count = 0
        # The range of the last 0xE7 sent: a finger reconnecting when it arrives replies 0xFF, then takes it.
        self.requested_imu_range: Optional[ImuRange] = None
        self._imu_range_deadline = 0.0

    @staticmethod
    def create_command_packet(command: int, data: bytes = b'') -> bytes:
        """Create a command packet to send to the sensor"""
        data_length = len(data)
        if data_length > USB_PACKET_MAX_DATA_SIZE:
            raise ValueError(f"Data too large: {data_length} > {USB_PACKET_MAX_DATA_SIZE}")

        # Build packet: start_byte, crc8 (placeholder), command, data_length, data
        packet = bytearray([USB_PACKET_START_BYTE])
        packet.append(0x00)  # CRC8 placeholder (not implemented in original code)
        packet.append(command)
        packet.append(data_length)
        packet.extend(data)

        return bytes(packet)

    def create_get_firmware_command(self) -> bytes:
        """Create command to request firmware version"""
        return self.create_command_packet(USB_COMMAND_GET_VERSION)

    def print_firmware_version(self, serial_port, timeout: float = 2.0):
        """Request and print the firmware version from the sensor."""
        serial_port.write(self.create_get_firmware_command())
        serial_port.flush()

        deadline = time.time() + timeout
        while time.time() < deadline:
            data = serial_port.read(64)
            if not data:
                continue
            for packet in self.feed_bytes(data):
                if len(packet) >= USB_PACKET_HEADER_SIZE and packet[2] == USB_COMMAND_GET_VERSION:
                    version = packet[USB_PACKET_HEADER_SIZE:].decode('ascii', errors='replace')
                    print(f"Firmware version: {version}")
                    return version
        return ""
        print("Warning: Could not read firmware version")

    def create_set_imu_range_command(self, imu_range: ImuRange) -> bytes:
        self.requested_imu_range = imu_range
        self._imu_range_deadline = time.monotonic() + REPLY_TIMEOUT_S
        for finger in self.sensor_data.fingers:
            finger.imu_range_settling = True
        return self.create_command_packet(USB_COMMAND_SET_IMU_RANGE, bytes([imu_range.accel, imu_range.gyro]))

    def apply_imu_range(self, ranges: List[Optional[ImuRange]]):
        """Takes the range of each finger from a 0xE6 / 0xE7 reply."""
        for finger, imu_range in zip(self.sensor_data.fingers, ranges):
            imu_range = imu_range or self.requested_imu_range
            if imu_range is not None:
                finger.imu_range = imu_range
            finger.imu_range_settling = False

    def create_autosend_command(self, period_ms: int = 1) -> bytes:
        """Create autosend command with specified period in milliseconds"""
        # Period is sent as 1 byte (max value 255)
        if period_ms > 255:
            raise ValueError(f"Period must be <= 255ms, got {period_ms}")
        period_byte = bytes([period_ms])
        return self.create_command_packet(USB_COMMAND_AUTOSEND_SYNC_SENSORS, period_byte)

    def feed_bytes(self, data: bytes) -> List[bytes]:
        """
        Feed incoming bytes to the parser.
        Returns list of complete packets found.
        """
        self.buffer.extend(data)
        packets = []

        while len(self.buffer) >= USB_PACKET_HEADER_SIZE:
            # Search for start byte
            start_idx = self.buffer.find(USB_PACKET_START_BYTE)

            if start_idx == -1:
                # No start byte found, clear buffer
                self.buffer.clear()
                break

            # Remove bytes before start byte
            if start_idx > 0:
                self.buffer = self.buffer[start_idx:]

            # Check if we have enough bytes for header
            if len(self.buffer) < USB_PACKET_HEADER_SIZE:
                break

            # Parse header
            # start_byte = self.buffer[0]  # Already verified as 0x9A
            # crc8 = self.buffer[1]  # Not validated in original code
            # command = self.buffer[2]
            data_length = self.buffer[3]

            # Check if we have complete packet
            packet_size = USB_PACKET_HEADER_SIZE + data_length
            if len(self.buffer) < packet_size:
                # Wait for more data
                break

            # Extract complete packet
            packet = bytes(self.buffer[:packet_size])
            self.buffer = self.buffer[packet_size:]
            packets.append(packet)
            self.packet_count += 1

        return packets

    def parse_sensor_packet(self, packet: bytes) -> list:
        """
        Parse a sensor data packet and update sensor_data.
        Returns list[bool], one entry per finger, True if new data was received for that finger.
        Based on parseSensors() from communicator.cpp
        """
        if len(packet) < USB_PACKET_HEADER_SIZE or packet[2] not in STREAM_COMMANDS:
            if len(packet) >= USB_PACKET_HEADER_SIZE and packet[2] in (USB_COMMAND_GET_IMU_RANGE,
                                                                      USB_COMMAND_SET_IMU_RANGE):
                ranges = parse_imu_range(packet[USB_PACKET_HEADER_SIZE:])
                if ranges is not None:
                    self.apply_imu_range(ranges)
            return [False] * len(self.sensor_data.fingers)

        if self._imu_range_deadline and time.monotonic() > self._imu_range_deadline:
            self._imu_range_deadline = 0.0
            for finger in self.sensor_data.fingers:
                finger.imu_range_settling = False

        data = packet[USB_PACKET_HEADER_SIZE:]
        data_length = len(data)

        idx = 0

        while idx < data_length:
            if idx >= len(data):
                break

            # First byte encodes sensor type and finger ID
            sensor_byte = data[idx]
            idx += 1

            # Extract sensor type (high nibble)
            sensor_type = sensor_byte & 0xF0

            # Extract finger ID (bits 2-3)
            finger_id = (sensor_byte >> 2) & 0x03

            if finger_id >= len(self.sensor_data.fingers):
                continue

            finger = self.sensor_data.fingers[finger_id]
            finger.new_data_available = True

            # Parse sensor data based on type
            if sensor_type == SENSOR_TYPE_STATIC_TACTILE:
                # 28 uint16 values (56 bytes)
                values, bytes_consumed = self._extract_uint16_array(data[idx:], STATIC_TACTILE_SIZE)
                finger.static_tactile = values
                idx += bytes_consumed

            elif sensor_type == SENSOR_TYPE_DYNAMIC_TACTILE:
                # 1 int16 value (2 bytes)
                values, bytes_consumed = self._extract_int16_array(data[idx:], DYNAMIC_TACTILE_SIZE)
                if len(values) > 0:
                    finger.dynamic_tactile = values[0]
                idx += bytes_consumed

            elif sensor_type == SENSOR_TYPE_ACCELEROMETER:
                # 3 int16 values (6 bytes)
                values, bytes_consumed = self._extract_int16_array(data[idx:], IMU_SIZE)
                finger.accelerometer = values if len(values) == IMU_SIZE else [0, 0, 0]
                idx += bytes_consumed

            elif sensor_type == SENSOR_TYPE_GYROSCOPE:
                # 3 int16 values (6 bytes)
                values, bytes_consumed = self._extract_int16_array(data[idx:], IMU_SIZE)
                finger.gyroscope = values if len(values) == IMU_SIZE else [0, 0, 0]
                idx += bytes_consumed

            elif sensor_type == SENSOR_TYPE_MAGNETOMETER:
                # 3 int16 values (6 bytes)
                values, bytes_consumed = self._extract_int16_array(data[idx:], IMU_SIZE)
                finger.magnetometer = values if len(values) == IMU_SIZE else [0, 0, 0]
                idx += bytes_consumed

            elif sensor_type == SENSOR_TYPE_TEMPERATURE:
                # 1 int16 value (2 bytes)
                values, bytes_consumed = self._extract_int16_array(data[idx:], 1)
                if len(values) > 0:
                    finger.temperature = values[0]
                idx += bytes_consumed

            elif sensor_type == SENSOR_TYPE_TIMESTAMP:
                # 1 uint64 value (8 bytes)
                values, bytes_consumed = self._extract_uint64_array(data[idx:], 1)
                if len(values) > 0:
                    finger.timestamp = values[0]
                idx += bytes_consumed

        return [f.new_data_available for f in self.sensor_data.fingers]

    def _extract_uint16_array(self, data: bytes, count: int) -> Tuple[List[int], int]:
        """Extract array of big-endian uint16 values"""
        values = []
        bytes_needed = count * 2
        bytes_available = min(len(data), bytes_needed)

        for i in range(0, bytes_available, 2):
            if i + 1 < len(data):
                # Big-endian: MSB first
                value = (data[i] << 8) | data[i + 1]
                values.append(value)

        return values, bytes_available

    def _extract_uint64_array(self, data: bytes, count: int) -> Tuple[List[int], int]:
        """Extract array of big-endian uint64 values"""
        values = []
        bytes_needed = count * 8
        bytes_available = min(len(data) // 8 * 8, bytes_needed)

        for i in range(0, bytes_available, 8):
            value = (
                (data[i]     << 56) |
                (data[i + 1] << 48) |
                (data[i + 2] << 40) |
                (data[i + 3] << 32) |
                (data[i + 4] << 24) |
                (data[i + 5] << 16) |
                (data[i + 6] << 8)  |
                (data[i + 7])
            )
            values.append(value)

        return values, bytes_available

    def _extract_int16_array(self, data: bytes, count: int) -> Tuple[List[int], int]:
        """Extract array of big-endian int16 values"""
        values = []
        bytes_needed = count * 2
        bytes_available = min(len(data), bytes_needed)

        for i in range(0, bytes_available, 2):
            if i + 1 < len(data):
                # Big-endian: MSB first
                value = (data[i] << 8) | data[i + 1]
                # Convert to signed int16
                if value >= 32768:
                    value -= 65536
                values.append(value)

        return values, bytes_available

    def get_sensor_data(self) -> SensorData:
        """Get the current sensor data"""
        return self.sensor_data


def request_reply(serial_port, command: int, length: int, timeout: float = REPLY_TIMEOUT_S,
                  data: bytes = b'') -> Optional[bytes]:
    """Returns the data of the reply to `command`, which must be `length` bytes long, or None on timeout."""
    serial_port.reset_input_buffer()
    serial_port.write(UsbPacketParser.create_command_packet(command, data))
    serial_port.flush()

    buffer = bytearray()
    deadline = time.time() + timeout
    while time.time() < deadline:
        buffer += serial_port.read(serial_port.in_waiting or 1)
        while True:
            start = buffer.find(USB_PACKET_START_BYTE)
            if start < 0:
                buffer.clear()
                break
            del buffer[:start]
            # A hub left streaming by an earlier run, or a stream packet cut by the flush, can hold 0x9A ?? command
            # in its data: only accept a header carrying both the command and the length expected.
            if (len(buffer) >= 3 and buffer[2] != command) or (len(buffer) >= 4 and buffer[3] != length):
                del buffer[:1]
                continue
            if len(buffer) < USB_PACKET_HEADER_SIZE + length:
                break
            return bytes(buffer[USB_PACKET_HEADER_SIZE:USB_PACKET_HEADER_SIZE + length])
    return None


@dataclass(frozen=True)
class DeviceInfo:
    product_code: int
    hardware_version: Optional[Tuple[int, int, int]]  # None when production didn't write it
    serial_number: str
    production_year: Optional[int]


def parse_device_info_row(row: bytes) -> Optional[DeviceInfo]:
    """None for a row with a bad checksum or no device behind it."""
    if (sum(row[:-1]) & 0xFF) != row[-1] or row[0] != DEVICE_INFO_ROW_ID:
        return None
    version = tuple(row[2:5])
    year = (row[13] << 8) | row[14]
    return DeviceInfo(
        product_code=row[1],
        hardware_version=None if version in BLANK_HARDWARE_VERSIONS else version,
        serial_number=row[5:13].strip(b"\x00\xff ").decode("ascii", errors="replace"),
        production_year=None if year in BLANK_PRODUCTION_YEARS else year,
    )


def parse_devices_info(data: bytes) -> Optional[List[Optional[DeviceInfo]]]:
    """The hub then each finger, None for an invalid row; None for a reply of the wrong size."""
    if len(data) != DEVICE_INFO_ROW_SIZE * DEVICE_INFO_ROW_COUNT:
        return None
    return [parse_device_info_row(data[i:i + DEVICE_INFO_ROW_SIZE])
            for i in range(0, len(data), DEVICE_INFO_ROW_SIZE)]


def read_devices_info(serial_port, timeout: float = REPLY_TIMEOUT_S) -> Optional[List[Optional[DeviceInfo]]]:
    data = request_reply(serial_port, USB_COMMAND_GET_DEVICES_INFO,
                         DEVICE_INFO_ROW_SIZE * DEVICE_INFO_ROW_COUNT, timeout)
    return parse_devices_info(data) if data is not None else None


def _at_least(firmware_version: str, first: Tuple[int, int, int]) -> bool:
    """An unreadable version is given the benefit of the doubt."""
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", firmware_version)
    return not match or tuple(int(x) for x in match.groups()) >= first


def supports_devices_info(firmware_version: str) -> bool:
    """Firmware older than 2.1.0 ignores 0xE4."""
    return _at_least(firmware_version, FIRST_FIRMWARE_WITH_DEVICES_INFO)


def supports_imu_range(firmware_version: str) -> bool:
    """Firmware older than 2.4.0 ignores 0xE6 and 0xE7, and runs at ±2 g / ±250 dps."""
    return _at_least(firmware_version, FIRST_FIRMWARE_WITH_IMU_RANGE)


def parse_imu_range(data: bytes) -> Optional[List[Optional[ImuRange]]]:
    """Each finger's range, None where unknown; None for a reply of the wrong size."""
    if len(data) != IMU_RANGE_REPLY_SIZE:
        return None
    ranges = []
    for f in range(NUM_FINGERS):
        accel, gyro = data[2 * f], data[2 * f + 1]
        known = accel < len(ACCEL_FULL_SCALE_G) and gyro < len(GYRO_FULL_SCALE_DPS)
        ranges.append(ImuRange(accel, gyro) if known else None)
    return ranges


def read_imu_range(serial_port, timeout: float = REPLY_TIMEOUT_S) -> Optional[List[Optional[ImuRange]]]:
    """None when the hub doesn't answer, as before 2.4.0."""
    data = request_reply(serial_port, USB_COMMAND_GET_IMU_RANGE, IMU_RANGE_REPLY_SIZE, timeout)
    return parse_imu_range(data) if data is not None else None


def set_imu_range(serial_port, imu_range: ImuRange,
                  timeout: float = REPLY_TIMEOUT_S) -> Optional[List[Optional[ImuRange]]]:
    """The range each finger applied, which differs from imu_range where a finger refused it; None when the hub
    doesn't answer. Not while streaming: the input is flushed."""
    data = request_reply(serial_port, USB_COMMAND_SET_IMU_RANGE, IMU_RANGE_REPLY_SIZE, timeout,
                         bytes([imu_range.accel, imu_range.gyro]))
    return parse_imu_range(data) if data is not None else None
