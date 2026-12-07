"""Iterate the public LongBench v2 JSON array while retaining only the current record."""

import json


def rows(path):
    parser = json.JSONDecoder()
    with path.open() as handle:
        buffer = ""
        opened = False
        while True:
            buffer = buffer.lstrip()
            if not opened:
                if not buffer:
                    buffer = handle.read(1024 * 1024)
                    if not buffer:
                        raise ValueError("Empty input")
                    continue
                if buffer[0] != "[":
                    raise ValueError("Expected an array")
                opened = True
                buffer = buffer[1:]
                continue
            if buffer.startswith("]"):
                return
            if buffer.startswith(","):
                buffer = buffer[1:]
                continue
            try:
                item, end = parser.raw_decode(buffer)
            except json.JSONDecodeError:
                block = handle.read(1024 * 1024)
                if not block:
                    raise
                buffer += block
                continue
            yield item
            buffer = buffer[end:]
