#!/usr/bin/env python3
"""Synthetic EaglercraftX 1.8.8 client for the scab-edge -> Bloodcraft game bridge.

It does the EaglercraftX login, the Java 1.8.8 handshake and Login Start, then checks that the bridge brings
the player into the core's world: Login Success, Join Game, Player Position, at least one chunk, and no
disconnect. Start a Bloodcraft core and `scab-edge --core HOST:PORT`, then run this script with the Eagler port.
"""
import socket, struct, sys, time

HOST = "127.0.0.1"
EAGLER = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
NAME = "Alex"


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


def read_vi(buf, at=0):
    n = sh = 0
    while True:
        b = buf[at]
        at += 1
        n |= (b & 0x7F) << sh
        sh += 7
        if b < 0x80:
            return n, at


def ws_frame(op, payload, mask=b"\x11\x22\x33\x44"):
    n = len(payload)
    h = bytes([0x80 | op])
    if n < 126:
        h += bytes([0x80 | n])
    elif n <= 0xFFFF:
        h += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        h += bytes([0x80 | 127]) + struct.pack(">Q", n)
    return h + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))


def recv(sock, buf):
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
                return buf, b0 & 0xF, bool(b0 & 0x80), payload
        c = sock.recv(65536)
        if not c:
            raise EOFError("WebSocket closed")
        buf += c


def main():
    s = socket.create_connection((HOST, EAGLER), 3)
    s.settimeout(8)
    req = (
        f"GET / HTTP/1.1\r\nHost: {HOST}:{EAGLER}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        "Sec-WebSocket-Key: AQIDBAUGBwgJCgsMDQ4PEA==\r\nSec-WebSocket-Version: 13\r\n\r\n"
    ).encode()
    s.sendall(req)
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += s.recv(4096)
    assert b"101" in resp, resp
    buf = bytearray(resp.split(b"\r\n\r\n", 1)[1])
    # EaglercraftX login: identify, username, skin, ready.
    s.sendall(ws_frame(2, bytes([1, 2]) + struct.pack(">HHHH", 1, 3, 1, 47) + vs("EaglercraftX") + vs("u31") + b"\x00" + vs(NAME)))
    buf, op, _, p = recv(s, buf)
    assert op == 2 and p[0] == 2 and p[1:3] == b"\x00\x03", p.hex()
    s.sendall(ws_frame(2, bytes([4]) + vs(NAME) + vs("default") + b"\x00"))
    buf, op, _, p = recv(s, buf)
    assert op == 2 and p[0] == 5 and p[2:6] == b"Alex", p.hex()
    s.sendall(ws_frame(2, bytes([7]) + vs("skin_v1") + b"\x00\x05\x01\x00\x00\x00\x00"))
    s.sendall(ws_frame(2, b"\x08"))
    buf, op, _, p = recv(s, buf)
    assert op == 2 and p == b"\x09", p.hex()
    # Java 1.8.8 handshake and Login Start.
    hs = vi(47) + vs("localhost") + struct.pack(">H", 25565) + vi(2)
    s.sendall(ws_frame(2, vi(1 + len(hs)) + b"\x00" + hs))
    ls = vs(NAME)
    s.sendall(ws_frame(2, vi(1 + len(ls)) + b"\x00" + ls))
    join_game = position = chunks = False
    login_success = False
    chat_sent = False
    start = time.time()
    deadline = start + 8
    while time.time() < deadline:
        try:
            buf, op, _, p = recv(s, buf)
        except socket.timeout:
            break
        if op == 8:
            raise AssertionError("bridge closed the WebSocket")
        if op != 2:
            continue
        ln, at = read_vi(p, 0)
        pid, at = read_vi(p, at)
        body = p[at:at + ln]
        if pid == 0x40:
            raise AssertionError(f"1.8.8 Disconnect: {body[:200]!r}")
        if pid == 0x02:
            assert b'"name":"Alex"' in body, body[:120]
            login_success = True
        elif pid == 0x01:
            assert len(body) >= 7
            join_game = True
        elif pid == 0x08:
            x, y, z = struct.unpack(">ddd", body[:24])
            assert -100.0 < x < 100.0 and -100.0 < y < 400.0 and -100.0 < z < 100.0, (x, y, z)
            position = True
        elif pid == 0x21:
            assert body[8] == 1 and struct.unpack(">H", body[9:11])[0] == 0xFFFF
            size, sat = read_vi(body, 11)
            assert size == 196_864 and len(body) == sat + size, (size, len(body))
            chunks += 1
        elif pid == 0x00:
            tok, _ = read_vi(body, 0)
            s.sendall(ws_frame(2, vi(1 + len(vi(tok))) + b"\x00" + vi(tok)))
        if join_game and position and chunks >= 1 and not chat_sent:
            msg = "Hello from Eaglercraft"
            s.sendall(ws_frame(2, vi(1 + len(vi(len(msg))) + len(msg)) + b"\x00" + vi(len(msg)) + msg.encode()))
            chat_sent = True
            deadline = min(deadline, time.time() + 0.8)
    assert login_success and join_game and position and chunks >= 1, (login_success, join_game, position, chunks)
    print(f"bridge join ok: Login Success, Join Game, Position, {chunks} chunks in {time.time() - start:.2f}s")
    s.close()


if __name__ == "__main__":
    main()
