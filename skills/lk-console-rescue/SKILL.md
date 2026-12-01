---
name: lk-console-rescue
description: 进入 Realtek LK 控制台或 USB rescue，使用 rtkemmc、boot ru、dd 处理 BCB、eMMC、分区和 WIC 镜像校验。适用于需要绕过 Linux、抢 LK 启动窗口、写入 bootloader、从 USB rescue 恢复开发板，或处理 Realtek/RTK 板型刷写问题的场景。
metadata:
  short-description: 进入 Realtek LK 与 USB rescue
---

# lk-console-rescue

## 边界

用于：

- 需要进入 `Realtek>` LK 控制台。
- 需要用 `boot ru` 进入 USB rescue。
- 需要 `rtkemmc` 读写 eMMC、回写 BCB、处理分区或校验 WIC 镜像。
- Linux 已不可启动，需要从 bootloader 或 rescue 恢复。

不用于：

- 只想在 Linux 下执行普通命令、传小文件或复位：使用 `serial-debug-bridge`。
- 设备 SSH 可用且只需传大文件：使用 `reverse-ssh-scp`。

## 安全前提

重启、写 flash、`rtkemmc write`、`dd`、回写 BCB 都可能让设备无法启动。

- 执行前必须取得用户明确确认。
- **U 盘根目录严禁存在 `install.img`**：rescue 启动时 `loader_m`（S90LoaderM）
  会自动执行 `tar xvf /mnt/usb/install.img -C /` 并运行 installer，绕过一切人工确认。
  必须在 **`boot ru` 之前** 于宿主机删除或改名；等进了 rescue shell 再 `mv` 已经太晚。
- 先确认板型、目标设备、当前槽位、分区表和镜像哈希。
- 本文的 USB rescue、分区偏移和 `rtkemmc` 流程只在 51 server / RTK1761（Prince）验证。
- 其他板型必须重新核对分区表、块号和镜像布局，禁止直接复用本文数值。
- 写错或回读不一致时停在 rescue shell，不要直接 reboot。

## 先确认目标

```bash
S="$HOME/.codex/skills/serial-debug-bridge/scripts/sdb"
$S info
$S exec "uname -a; hostname; cat /proc/cmdline"
```

判读：

- `info` 返回 `ERR: INFO` 说明该端点**已经是 raw agent**（raw 不支持协议命令），
  不是链路故障：跳过"切换 raw agent"，直接进入第 2 步。
- 脚本报 `Permission denied`：`chmod +x ~/.codex/skills/serial-debug-bridge/scripts/sdb`。
- 如果 Linux 已不可用，至少先确认串口端点、client 串口号和板型。

## 进入 LK

协议模式 `sdb shell` 在 LK 启动阶段会产生输入反压，ESC/q 可能直到 Linux `login:` 才送达。
进入 bootloader 必须在 **client 侧使用 raw agent**。

### 1. 确认 raw agent 端口（不要假设 17801）

raw agent 空闲时不发送任何数据，僵死的监听也能 accept，所以只靠 connect 成功无法判断。

```bash
ss -ltn | grep -E '7801|17801'
cat ~/.config/serial-debug-bridge/target    # 例如 SDB_TCP=127.0.0.1:7801
```

判定：`sdb info` 回 `ERR: INFO` 的那个端口就是 raw；以配置文件或操作者确认为准，
不要沿用示例端口。

若 client 还没启动 raw agent，先停掉协议模式 agent，再启动 raw（端口按实际填）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File <client>\agent\serial_agent.ps1 `
  -Port COM3 -Baud 460800 -TcpPort <port> -Raw
```

### 2. 启动 raw helper

```bash
RAW="$HOME/.codex/skills/lk-console-rescue/scripts/sdb-enter-lk-raw.py"
python3 "$RAW" --timeout 600 --log /tmp/lk-console.log
```

**不要加 `--tcp`**：helper 会依次解析 `SDB_TCP`、配置文件、默认值；
显式 `--tcp` 会覆盖配置，指到错误的端口。

### 3. 触发重启（不需要拔电源）

helper 打印 `POWER-CYCLE NOW` 后按优先级选择：

1. **板子还活着，停在 Linux/root shell（最常见）**：直接在 raw 控制台执行

   ```sh
   sync; reboot
   ```

   ESC 流会在 LK 阶段抓到窗口，全程不需要现场断电。
2. 协议 agent 可用且 DTR 确实接到复位脚：`sdb reset`。
3. 以上都不行：才现场断电再上电。

捕获 `Realtek>` 后 helper 停止发送 ESC，把 stdin/stdout 透明转发到串口。

成功标志：

```text
*** ESC Pressed ***
Enter Console...
Realtek>
[RAW_LK_CONSOLE_READY] ESC stopped; stdin -> UART
```

### 4. 先冲掉 ESC 残渣再操作

ESC 残渣会让字符重复或被吞掉。`[RAW_LK_CONSOLE_READY]` 之后先连发 2~3 个空行，
再用 `version` 确认控制台可交互。

在 Linux shell 里同理：先 `echo READY` 看到回显，再发关键命令。
实测 `sync; reboot` 曾被吃成 `c; reboot`，虽然仍重启，但关键命令必须确认未被破坏。

### 5. 需要在 Linux 侧手动登录时（raw 直通桥）

raw agent 没有协议通道，`sdb shell` 不能用（会回 `ERR: `）。用 skill 自带的最小桥：

```bash
python3 "$HOME/.codex/skills/lk-console-rescue/scripts/raw-console.py" 127.0.0.1:7801
```

不带端点时按 `SDB_TCP` / 配置文件解析。**必须在真 TTY 里跑**；进去后先 `echo READY`
确认回显，再发关键命令（残留 ESC 会吞掉首字节）。
root 为空密码时，`root` 回车后密码直接再敲一次回车。

## LK 常用命令

```text
help
version
usb start
fatload usb 0:1 0x30000000 <file-or-path>
rtkemmc read  uda <mem_addr> <blk_addr> <byte_size>
rtkemmc write uda <mem_addr> <blk_addr> <byte_size>
rtkemmc erase <from_blk> <to_blk>
hexdump <addr> <bytes>
boot ru
reboot
```

- LK 没有 BusyBox `dd`。需要在 rescue shell 执行 `dd` 时先 `boot ru`。
- 本版本 LK **没有 `fatls`**，无法在 LK 里列 U 盘目录；要列文件只能进 rescue
  后 `ls -l /mnt/usb/`。

## USB rescue 与写盘

0. U 盘根目录必须有下面三个文件，`boot ru` 就是从 USB 读它们（约 30 秒到 `/ #`）；
   同时**不得有 `install.img`**：

   ```text
   rescue.emmc.dtb
   emmc.uImage
   rescue.root.emmc.cpio.gz_pad.img
   ```

1. 写盘前先确认镜像布局：`fdisk -l <xxx.wic>`（rescue 的 busybox fdisk 能直接读文件）。
   只有**整盘 WIC**（GPT 里含 `part_area` / `trust_fw_*` / `bootcode_*` / `yocto_*`）
   才能 `dd of=/dev/mmcblk0`；分区或 rootfs WIC 写整盘会冲掉 GPT 和 bootloader。
2. 确认 `/dev/mmcblk0` 是目标 eMMC，不是 U 盘：

   ```sh
   cat /sys/class/block/mmcblk0/size    # eMMC
   cat /sys/class/block/sda/size        # U 盘，必须与上面不同
   mount | grep -E 'mmcblk|/mnt'        # 目标盘不应被挂载
   ```

3. 确认 U 盘镜像文件名、大小和 SHA256。rescue 的 busybox **没有 `stat`**，
   用 `wc -c < "$WIC"` 取字节数。
   如果镜像是先在 Linux 侧写进 U 盘的，**必须先 `sync` 再 `umount` 后重启**；
   否则 rescue 会报 `FAT-fs (sda): Volume was not properly unmounted`，vfat 可能已损坏。
4. 按 WIC 的真实字节数写入（`dd bs=4M conv=fsync`），不用近似 MiB/GiB 偏移。
5. 写后 `sync`，按风险选择关键区域校验或全量回读 SHA256。
6. 回读不一致时禁止 reboot，先停在 rescue shell 分析。

完整命令、Prince/RTK1761 整盘 WIC 流程、BCB 回写、分区提取和校验分级见
`references/lk-console.md`。

## 恢复协议模式

raw 模式没有协议通道，`sdb exec/push/pull` 在 raw 会话期间不可用。完成后：

1. `Ctrl+C` 退出 raw helper。
2. 在 client 停止 raw agent。
3. 重新启动协议模式 agent。

## 常见误判

- `sdb info` 回 `ERR: INFO` 是 raw agent 的正常应答，不是 agent 挂了。
- rescue 启动时 `tar: can't open '/mnt/usb/install.img'` 与 `loader [0]: Execute failed!`
  是 U 盘没有 `install.img` 时的正常噪声，不影响后续 shell。
- 新镜像可能没有 `misc` 分区，日志出现 `Error unable to find partition : [misc]`、
  `Failed to get emmc partition_b addr` 属正常；但这意味着 BCB 偏移不能沿用旧布局。
- 不要在协议模式 `sdb shell` 中反复 warm reboot 抢 ESC。
- `reset` 只拉 DTR，很多板子的 DTR 没有接复位脚。
- LK 的 `Reboot-Action=RESET_ACTION_RESCUE` 只设置启动策略，不保证进入交互 console。
- ESC 在 Linux 启动后才成批出现，通常是协议通道反压，不是 LK 不响应。
