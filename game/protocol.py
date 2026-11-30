"""Newline-delimited UTF-8 JSON. Handles coalesced and fragmented TCP reads."""
import json

MAX_MESSAGE = 64 * 1024


class ProtocolError(ValueError):
    pass


def encode(message):
    return (json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


class JsonLines:
    def __init__(self):
        self.buffer = bytearray()

    def feed(self, chunk):
        self.buffer.extend(chunk)
        messages = []
        while b"\n" in self.buffer:
            line, _, rest = self.buffer.partition(b"\n")
            self.buffer = bytearray(rest)
            if len(line) > MAX_MESSAGE:
                raise ProtocolError("訊息超過大小限制")
            if not line.strip():
                continue
            try:
                value = json.loads(line.decode("utf-8"), parse_constant=lambda _: None)
            except (ValueError, UnicodeDecodeError) as exc:
                raise ProtocolError("訊息必須是有效的 UTF-8 JSON") from exc
            if not isinstance(value, dict) or not isinstance(value.get("type"), str):
                raise ProtocolError("訊息必須包含 type 字串")
            messages.append(value)
        if len(self.buffer) > MAX_MESSAGE:
            raise ProtocolError("訊息超過大小限制")
        return messages
