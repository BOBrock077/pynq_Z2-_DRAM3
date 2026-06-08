"""DDR3 test for PYNQ-Z2 (PS side).

Two parts:
  1. Integrity  - write known patterns into a contiguous DRAM buffer
                  (pynq.allocate / CMA), flush to DDR, read back, compare.
  2. Bandwidth  - time large sequential writes/reads as a rough DDR throughput.

The buffer comes from the CMA pool (same memory type used for PL<->DDR DMA),
so this also doubles as a sanity check before building a DMA overlay.

Run as root with the PYNQ env sourced:
    sudo bash -lc 'source /etc/profile.d/pynq_venv.sh; \
        source /etc/profile.d/xrt_setup.sh; \
        python3 /home/xilinx/ddr_test.py --mb 64'

Note: limited by the CMA pool size (often ~128 MB), NOT the full 512 MB.
To stress the whole 512 MB of DDR use `memtester` instead (tests system RAM).
"""

from __future__ import annotations

import argparse
import time

import numpy as np
from pynq import allocate

WORD = np.uint32
PATTERNS = {
    "zeros ": 0x00000000,
    "ones  ": 0xFFFFFFFF,
    "AA    ": 0xAAAAAAAA,
    "55    ": 0x55555555,
    "walk1 ": 0x00000001,   # could be extended to a true walking-1 sweep
}


def integrity(buf) -> int:
    """Write/verify several patterns. Returns total mismatched words."""
    errors = 0
    for name, val in PATTERNS.items():
        buf[:] = WORD(val)
        buf.flush()              # push CPU cache -> DDR
        buf.invalidate()         # drop cache -> force re-read from DDR
        bad = int(np.count_nonzero(buf != WORD(val)))
        errors += bad
        print(f"  pattern {name} 0x{val:08X}: {'OK' if bad == 0 else f'{bad} BAD'}")

    # address-in-address: each word stores its own index
    idx = np.arange(buf.size, dtype=WORD)
    buf[:] = idx
    buf.flush(); buf.invalidate()
    bad = int(np.count_nonzero(buf != idx)); errors += bad
    print(f"  pattern addr   (i==mem[i]): {'OK' if bad == 0 else f'{bad} BAD'}")

    # random
    rnd = np.random.randint(0, 2**32, size=buf.size, dtype=WORD)
    buf[:] = rnd
    buf.flush(); buf.invalidate()
    bad = int(np.count_nonzero(buf != rnd)); errors += bad
    print(f"  pattern random            : {'OK' if bad == 0 else f'{bad} BAD'}")
    return errors


def bandwidth(buf, reps: int = 5) -> tuple[float, float]:
    """Best-of-N sequential write/read throughput in bytes/s."""
    nbytes = buf.nbytes
    best_w = 0.0
    for _ in range(reps):
        t0 = time.perf_counter()
        buf[:] = WORD(0xDEADBEEF)
        buf.flush()
        dt = time.perf_counter() - t0
        best_w = max(best_w, nbytes / dt)
    best_r = 0.0
    for _ in range(reps):
        buf.invalidate()
        t0 = time.perf_counter()
        _ = int(buf.sum())          # touches every word -> forces DDR read
        dt = time.perf_counter() - t0
        best_r = max(best_r, nbytes / dt)
    return best_w, best_r


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mb", type=int, default=64, help="buffer size in MiB")
    ap.add_argument("--reps", type=int, default=5, help="bandwidth repetitions")
    args = ap.parse_args()

    n_words = (args.mb * 1024 * 1024) // 4
    print(f"DDR3 test: allocating {args.mb} MiB contiguous DRAM buffer...")
    try:
        buf = allocate(shape=(n_words,), dtype=WORD)
    except Exception as e:
        print(f"allocate failed ({e}).")
        print("CMA pool is probably smaller than requested — try a smaller --mb,")
        print("or use `memtester` to test the full 512 MB of system RAM.")
        return

    try:
        print(f"  phys_addr = 0x{buf.physical_address:08X}  bytes = {buf.nbytes}")
        print("integrity:")
        errors = integrity(buf)
        print("bandwidth:")
        w, r = bandwidth(buf, reps=args.reps)
        print(f"  write = {w/1e6:8.1f} MB/s")
        print(f"  read  = {r/1e6:8.1f} MB/s")
        print()
        print(f"RESULT: {'PASS - 0 errors' if errors == 0 else f'FAIL - {errors} mismatched words'}")
    finally:
        buf.freebuffer()


if __name__ == "__main__":
    main()
