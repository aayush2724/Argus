"""Forward TLS only to the publishers needed to provision the clean guest."""

import ipaddress
import os
import select
import socket
import sys

ALLOWED = {
    b"archive.ubuntu.com:443",
    b"security.ubuntu.com:443",
    b"github.com:443",
    b"release-assets.githubusercontent.com:443",
}


def main() -> None:
    header = bytearray()
    while not header.endswith(b"\r\n\r\n"):
        byte = os.read(0, 1)
        if not byte or len(header) >= 8192:
            return
        header.extend(byte)
    request = bytes(header).split(b"\r\n", 1)[0].split()
    if (
        len(request) != 3
        or request[0] != b"CONNECT"
        or request[1] not in ALLOWED
        or request[2] not in (b"HTTP/1.0", b"HTTP/1.1")
    ):
        sys.stdout.buffer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
        return
    hostname = request[1].split(b":", 1)[0].decode("ascii")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as upstream:
        upstream.settimeout(30)
        for _, _, _, _, address in socket.getaddrinfo(
            hostname, 443, family=socket.AF_INET, type=socket.SOCK_STREAM
        ):
            ip = ipaddress.ip_address(address[0])
            if ip.is_global and not ip.is_multicast:
                upstream.connect(address)
                break
        else:
            return
        sys.stdout.buffer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        sys.stdout.buffer.flush()
        while readable := select.select([0, upstream], [], [], 60)[0]:
            for endpoint in readable:
                if endpoint == 0:
                    data = os.read(0, 65536)
                    if not data:
                        return
                    upstream.sendall(data)
                else:
                    data = upstream.recv(65536)
                    if not data:
                        return
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
