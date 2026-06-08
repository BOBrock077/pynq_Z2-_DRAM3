"""Tiny serial-console driver for the PYNQ board over USB-UART.

Sends a shell command, waits for the prompt, returns the captured output.
Default port/baud match the board's Linux console (UART0 / ttyPS0).

CLI:
    python sim/console.py "uname -a"
    python sim/console.py            # interactive: type commands, Ctrl-C to quit
"""

from __future__ import annotations

import sys
import time

import serial

PORT = "COM105"
BAUD = 115200
PROMPT = b"$ "          # xilinx@pynq:~$


def run(cmd: str, port: str = PORT, baud: int = BAUD,
        timeout_s: float = 8.0) -> str:
    with serial.Serial(port, baud, timeout=0.2) as s:
        s.reset_input_buffer()
        # marker lets us know the command finished and isolates its output
        marker = "___DONE___"
        s.write(f"{cmd}; echo {marker}$?\r".encode())
        buf = bytearray()
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            chunk = s.read(4096)
            if chunk:
                buf += chunk
                if marker.encode() in buf:
                    break
        return buf.decode(errors="replace")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(run(" ".join(sys.argv[1:])))
    else:
        try:
            while True:
                cmd = input("board$ ")
                if cmd.strip():
                    print(run(cmd))
        except (KeyboardInterrupt, EOFError):
            print()
