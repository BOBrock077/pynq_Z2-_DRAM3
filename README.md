# pynq_Z2 — DDR3 記憶體測試

PYNQ-Z2 外部 **DDR3（512 MB）** 的測試方法、流程、程式碼與實測結果。

板上環境：PynqLinux（PYNQ image 3.1, Carlisle）/ kernel `6.6.10-xilinx-v2024.1` / `armv7l`（Zynq-7020）。

---

## 板上記憶體一覽

| 類型 | 規格 | Linux 來源 |
| ---- | ---- | ---------- |
| **DDR3 SDRAM** | 512 MB（16-bit @ ~525 MHz，理論峰值 ~2 GB/s） | 系統主記憶體 `MemTotal ≈ 503 MB` |
| MicroSD | 64 GB SDXC（`SN64G`） | `/dev/mmcblk0`，rootfs |

DDR3 由 FSBL 在開機時初始化；Linux 把它當作一般系統 RAM。

---

## 兩種測試路徑

| | **A. PS 側軟體測** | **B. PL 側硬體測** |
| --- | --- | --- |
| 測什麼 | DDR3 **完整性**（壞位元/接線）+ CPU↔DDR 頻寬 | **PL↔DDR 資料路徑**（HP port + DMA 實際吞吐） |
| 工具 | `memtester`、`pynq.allocate` 寫入/讀回比對 | AXI DMA / AXI Traffic Generator overlay |
| 需要 | 無，登入 Linux 直接跑 | 先在 Vivado 建含 DMA 的 bitstream → 部署 overlay |
| 代表性 | 抓 DDR 顆粒/佈線問題最實用 | FPGA 加速真正在乎的頻寬指標 |

對 FPGA 工程最有意義的是 **B**（PL 透過 DMA 打 DDR），但需先跑完 Vivado 部署流程。
**現在登入 Linux 就能做的是 A**，而且 A 用的 `pynq.allocate` 緩衝區正好是之後做 DMA 要用的同一種連續實體記憶體，是很好的起點。

---

## 路線 A-1：`pynq.allocate` 樣式 + 頻寬測試 — `ddr_test.py`

### 原理

1. 用 `pynq.allocate()` 配置一塊**連續實體記憶體**（來自 CMA 池）。
2. 寫入已知樣式 → `flush()` 推到 DDR → `invalidate()` 清快取 → 讀回逐字比對。
3. 計時大區塊循序讀寫，作為粗略頻寬指標。

### ⚠️ CMA 限制

`pynq.allocate` 受 **CMA（連續記憶體配置器）池**大小限制，**不是**整顆 512 MB：

```bash
grep -i cma /proc/meminfo
# CmaTotal:  131072 kB   (128 MB)
# CmaFree:    72244 kB   (實際可配置更少)
```

所以單次緩衝最多測到 ~64 MB。要驗整顆 512 MB 請改用 `memtester`（路線 A-2）。

### 執行流程

```bash
# 1. 把 ddr_test.py 放到板子（從開發機）
scp ddr_test.py xilinx@<board-ip>:/home/xilinx/

# 2. 在板子上執行
#    關鍵：要先 source PYNQ 環境，否則 pynq 會報 "No Devices Found"
sudo bash -lc 'source /etc/profile.d/pynq_venv.sh; \
    source /etc/profile.d/xrt_setup.sh; \
    python3 /home/xilinx/ddr_test.py --mb 32'
```

參數：`--mb` 緩衝大小（MiB，需 ≤ CMA free）、`--reps` 頻寬重複次數。

### 實測結果（32 MB）

```
DDR3 test: allocating 32 MiB contiguous DRAM buffer...
  phys_addr = 0x15900000  bytes = 33554432
integrity:
  pattern zeros  0x00000000: OK
  pattern ones   0xFFFFFFFF: OK
  pattern AA     0xAAAAAAAA: OK
  pattern 55     0x55555555: OK
  pattern walk1  0x00000001: OK
  pattern addr   (i==mem[i]): OK
  pattern random            : OK
bandwidth:
  write =   1680.4 MB/s
  read  =     68.1 MB/s

RESULT: PASS - 0 errors
```

### 結果解讀

- **完整性（integrity）是最有價值的部分**：寫入已知樣式、flush 到 DDR、清快取、讀回逐字比對，全對代表這段記憶體 cell 沒問題。
- **頻寬數字要保留看待**：`write 1680 / read 68 MB/s` 是用 numpy 在 PS 側量的，**被 CPU 快取嚴重影響**，不是 DDR3 真實頻寬（寫看起來超快是因為寫進快取就回來；讀慢是因為 `invalidate()` 後變成未快取逐字讀）。
- DDR3 真實頻寬（理論 ~2 GB/s）要走 **路線 B（PL DMA）** 才量得準。

---

## 路線 A-2：`memtester`（測整顆系統 RAM）

`pynq.allocate` 只能測 CMA 池內的記憶體；要驗整顆 512 MB 的系統 RAM 完整性，用標準工具 `memtester`：

```bash
sudo apt-get update && sudo apt-get install -y memtester

# 測 300MB、跑 1 輪（含 walking-bit、checkerboard、bit-flip 等多種樣式）
sudo memtester 300M 1
```

> 測試量不能超過可用 RAM（避免觸發 OOM）。板子總 RAM ~512 MB，扣掉系統佔用，建議 300 MB 上下。

---

## 路線 B：PL↔DDR 真實頻寬（DMA overlay，需 Vivado）

量 FPGA 加速真正在乎的吞吐量，要讓 **PL 透過 HP/ACP port 直接讀寫 DDR**：

1. 在 Vivado Block Design 加入 **AXI DMA**（或 **AXI Traffic Generator**），master 接到 PS 的 **HP slave port**（`S_AXI_HP0`）。
2. 合成出 bitstream + `.hwh`，包成 overlay 部署到板上。
3. PS 端用 `pynq.allocate()` 配 DDR 緩衝，把實體位址交給 DMA，啟動搬移、計時。

```python
# 概念示意（需搭配含 axi_dma 的 overlay）
from pynq import Overlay, allocate
import numpy as np, time

ol  = Overlay("dma_test.bit")
dma = ol.axi_dma_0
buf = allocate(shape=(16*1024*1024//4,), dtype=np.uint32)  # 16 MB

t0 = time.perf_counter()
dma.sendchannel.transfer(buf); dma.sendchannel.wait()      # PL 從 DDR 讀
dt = time.perf_counter() - t0
print(f"PL<-DDR read BW = {buf.nbytes/dt/1e6:.1f} MB/s")
```

> 這條路徑量到的才是 DDR3 的真實可用頻寬，也是判斷加速器是否被記憶體頻寬卡住的依據。

---

## 檔案

| 路徑 | 說明 |
| ---- | ---- |
| `ddr_test.py` | 路線 A-1 測試程式（板上執行，需 `numpy` + `pynq`） |
| `tools/ssh_board.py` | 從開發機用 SSH/paramiko 推送並執行的 helper（需 `paramiko`） |
| `tools/console.py` | 序列主控台 helper（`COM105 @ 115200`，需 `pyserial`） |

### 開發機端依賴

```bash
pip install paramiko pyserial
```

板上 `ddr_test.py` 用 PYNQ image 內建的 `numpy` 與 `pynq`，免另裝。

---

## 摘要

- ✅ 路線 A-1 已實作並通過（32 MB，0 錯誤）→ 該段 DDR3 健康。
- ⬜ 路線 A-2（`memtester` 整顆 RAM）：裝好工具即可跑。
- ⬜ 路線 B（PL DMA 真實頻寬）：需先完成 Vivado 部署流程。
