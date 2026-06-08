"""SSH helper for the PYNQ board over the network.

Runs a command (or several) over SSH and prints the output. Password auth
with the PYNQ defaults; override via env or args as needed.

CLI:
    python sim/ssh_board.py "uname -a"
    python sim/ssh_board.py            # interactive shell-ish loop
"""

from __future__ import annotations

import os
import sys

import paramiko

HOST = os.environ.get("BOARD_HOST", "100.192.0.99")
USER = os.environ.get("BOARD_USER", "xilinx")
PASS = os.environ.get("BOARD_PASS", "xilinx")


def connect() -> paramiko.SSHClient:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PASS, timeout=10,
              look_for_keys=False, allow_agent=False)
    return c


def run(client: paramiko.SSHClient, cmd: str) -> tuple[int, str, str]:
    stdin, stdout, stderr = client.exec_command(cmd, timeout=30)
    out = stdout.read().decode(errors="replace")
    err = stderr.read().decode(errors="replace")
    rc = stdout.channel.recv_exit_status()
    return rc, out, err


if __name__ == "__main__":
    client = connect()
    try:
        if len(sys.argv) > 1:
            rc, out, err = run(client, " ".join(sys.argv[1:]))
            sys.stdout.write(out)
            if err:
                sys.stderr.write(err)
            sys.exit(rc)
        else:
            while True:
                try:
                    cmd = input(f"{USER}@{HOST}$ ")
                except (EOFError, KeyboardInterrupt):
                    print()
                    break
                if not cmd.strip():
                    continue
                rc, out, err = run(client, cmd)
                sys.stdout.write(out)
                if err:
                    sys.stderr.write(err)
    finally:
        client.close()
