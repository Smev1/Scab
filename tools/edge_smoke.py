#!/usr/bin/env python3
"""Smoke test for scab-edge: Bedrock ping, WebSocket upgrade, MOTD and Eagler handshake. The Java join through the
game bridge is tested by tools/bridge_smoke.py against a running Bloodcraft core."""
import base64, hashlib, json, socket, struct, sys

HOST = "127.0.0.1"
EAGLER = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
BEDROCK = int(sys.argv[2]) if len(sys.argv) > 2 else 19132
MAGIC = bytes([0x00, 0xFF, 0xFF, 0x00, 0xFE, 0xFE, 0xFE, 0xFE, 0xFD, 0xFD, 0xFD, 0xFD, 0x12, 0x34, 0x56, 0x78])


def vi(n):
    o = b""
    while n >= 0x80:
        o += bytes([(n & 0x7F) | 0x80])
        n >>= 7
    return o + bytes([n])


def vs(x):
    if isinstance(x, str):
        x = x.encode()
    return vi(len(x)) + x


def ws_frame(op, payload, fin=True, mask=b"\x11\x22\x33\x44"):
    b0 = (0x80 if fin else 0) | op
    n = len(payload)
    h = bytes([b0])
    if n < 126:
        h += bytes([0x80 | n])
    elif n <= 0xFFFF:
        h += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        h += bytes([0x80 | 127]) + struct.pack(">Q", n)
    return h + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


def ws_recv(sock, buf=bytearray()):
    while True:
        if len(buf) >= 2:
            b0, b1 = buf[0], buf[1]
            n = b1 & 0x7F
            at = 2
            if n == 126 and len(buf) >= 4:
                n = struct.unpack(">H", buf[2:4])[0]
                at = 4
            elif n == 127 and len(buf) >= 10:
                n = struct.unpack(">Q", buf[2:10])[0]
                at = 10
            if len(buf) >= at + n:
                payload = bytes(buf[at:at + n])
                del buf[:at + n]
                return b0 & 0xF, bool(b0 & 0x80), payload
        c = sock.recv(65536)
        if not c:
            raise EOFError("ws closed")
        buf += c


def http_upgrade(sock, key, extra=""):
    req = (
        f"GET / HTTP/1.1\r\nHost: {HOST}:{EAGLER}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n{extra}\r\n"
    ).encode()
    sock.sendall(req)
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += sock.recv(4096)
    head, rest = resp.split(b"\r\n\r\n", 1)
    assert b"101 Switching Protocols" in head, head
    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
    assert f"Sec-WebSocket-Accept: {accept}".encode() in head, head
    return rest


def bedrock_ping():
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    u.settimeout(3)
    t = 0x0102030405060708
    u.sendto(bytes([0x01]) + struct.pack(">Q", t) + MAGIC + struct.pack(">Q", 0x1112131415161718), (HOST, BEDROCK))
    d, _ = u.recvfrom(4096)
    assert d[0] == 0x1C and struct.unpack(">Q", d[1:9])[0] == t and d[17:33] == MAGIC, d[:50]
    mlen = struct.unpack(">H", d[33:35])[0]
    motd = d[35:35 + mlen].decode()
    parts = motd.split(";")
    assert parts[0] == "MCPE" and parts[1] == "Scab" and parts[2] == "0" and parts[3] == "0.1.0-status", parts
    print("bedrock ping ok:", motd)


def http_426():
    s = socket.create_connection((HOST, EAGLER))
    s.settimeout(3)
    s.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += s.recv(4096)
    assert b"426 Upgrade Required" in resp, resp
    s.close()
    # An old WebSocket version must be refused with 426 too.
    s = socket.create_connection((HOST, EAGLER))
    s.settimeout(3)
    s.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 12\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n")
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += s.recv(4096)
    assert b"426 Upgrade Required" in resp, resp
    s.close()
    print("http 426 ok")


def motd():
    s = socket.create_connection((HOST, EAGLER))
    s.settimeout(3)
    buf = bytearray(http_upgrade(s, "dGhlIHNhbXBsZSBub25jZQ=="))
    s.sendall(ws_frame(1, b"accept: motd"))
    op, fin, p = ws_recv(s, buf)
    assert op == 1 and fin
    m = json.loads(p.decode())
    assert m["type"] == "motd" and m["data"]["motd"][0] == "Scab" and m["brand"] == "Scab" and m["uuid"]
    print("eagler motd ok:", json.dumps(m)[:140])
    op, fin, p = ws_recv(s, buf)
    assert op == 8
    s.close()


def handshake():
    s = socket.create_connection((HOST, EAGLER))
    s.settimeout(3)
    buf = bytearray(http_upgrade(s, "AQIDBAUGBwgJCgsMDQ4PEA=="))
    name = "Alex"
    login = bytes([1, 2]) + struct.pack(">HHHH", 1, 3, 1, 47) + vs("EaglercraftX") + vs("u31") + b"\x00" + vs(name)
    s.sendall(ws_frame(2, login))
    op, fin, p = ws_recv(s, buf)
    assert op == 2 and p == bytes([2]) + struct.pack(">HH", 3, 47) + vs("Scab") + vs("0.1.0") + b"\x00\x00\x00", p.hex()
    s.sendall(ws_frame(2, bytes([4]) + vs(name) + vs("default") + b"\x00"))
    op, fin, p = ws_recv(s, buf)
    assert op == 2 and p[0] == 5 and p[1] == 4 and p[2:6] == b"Alex", p.hex()
    assert len(p) == 1 + 1 + 4 + 16
    s.sendall(ws_frame(2, bytes([7]) + vs("skin_v1") + b"\x00\x05\x01\x00\x00\x00\x00"))
    s.sendall(ws_frame(2, b"\x08"))
    op, fin, p = ws_recv(s, buf)
    assert op == 2 and p == b"\x09", p.hex()
    print("eagler handshake ok: identify, sync uuid, ready")
    s.close()


if __name__ == "__main__":
    bedrock_ping()
    http_426()
    motd()
    handshake()
    print("ALL EDGE CHECKS PASSED")
