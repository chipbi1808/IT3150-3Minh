"""Bounded JSON frames on a private local socket; never executable serialization."""
import json
import socket
import struct
from time import monotonic

from src.contracts.io import loads_json

MAX_FRAME = 96 * 1024 * 1024
VERSION = 1


def send(channel, value, timeout):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if not 0 < len(data) <= MAX_FRAME:
        raise ValueError('Invalid worker frame size')
    channel.settimeout(timeout)
    channel.sendall(struct.pack('!I', len(data)) + data)


def receive(channel, timeout):
    deadline = monotonic() + timeout
    def read(count):
        result = bytearray()
        while len(result) < count:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError('Worker response timeout')
            channel.settimeout(remaining)
            chunk = channel.recv(min(count - len(result), 65536))
            if not chunk:
                raise EOFError('Worker disconnected')
            result.extend(chunk)
        return bytes(result)
    size = struct.unpack('!I', read(4))[0]
    if not 0 < size <= MAX_FRAME:
        raise ValueError('Invalid worker frame size')
    value = loads_json(read(size).decode('utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Worker frame must be an object')
    return value
