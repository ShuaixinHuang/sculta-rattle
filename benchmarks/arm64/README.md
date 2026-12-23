# Sculta Rattle · ARM64 原生 CLI 与 Meridian 01

当前版本仅提供源码和历史报告。原始测量来自 #45 的 dab418f，未独立验证预编译程序的来源。下表不代表修正半径边界后的性能。

本次实验使用 [Sculta Rattle 0.1.0 的 e231cde](https://github.com/ShuaixinHuang/sculta-rattle/commit/e231cdebe0bac0642107daa95603416359445703) 和独立的 [Rattle ARM64 0.20.0 SDK](https://github.com/mengyun250-max/rattle-arm64#下载-0200)。[优化版源码](native/src/main.rt) 直接借用参数，常见输入在栈上暂存截面与角度，大输入仍动态分配。标准库的 `StdoutRecords` 流式写出 OBJ。默认构建和 `src/main.rt` 保持原样。

## 复核历史数据

从仓库根目录执行，需 Git 和 Python 3.11+。浅克隆若缺少原提交，可先运行 git fetch origin refs/pull/45/head。脚本直接读取该提交中的 Git 对象，核对两层清单、当时的源码及测量所用程序的哈希，从各轮数据重算中位数，不解包到磁盘或运行程序。

```sh
python3 benchmarks/arm64/verify.py
```

| 工作负载 | Rust 兼容版 | Rattle ARM64 | 统计口径 |
| --- | ---: | ---: | --- |
| 22 组独立 OBJ | 77.299 ms | 46.829 ms | 各输入 6 轮的中位数之和 |
| 高精度腕表 · 几何 | 1.0951 s | 1.0332 s | 3,631,312 个装配三角形，4 轮中位数 |
| 最高压力 · 几何 | 2.4602 s | 2.4099 s | 9,930,904 个装配三角形，4 轮中位数 |
| 最高压力 · 完整 GLB | 10.0100 s | 9.9235 s | 包含共用 Python 导出步骤 |
| 另测玑镂预计算 · 几何 | 2.6168 s | 1.8416 s | 两端均采用预计算，独立的 4 轮复测 |

- [OBJ 详细报告](native/实测.txt) 覆盖启动、几何计算、数字格式化和文件写出。22 组中有 5 组与 Rust 的 OBJ 文本完全相同，全部面的索引、绕序及分组一致。顶点坐标最大绝对差约为 1.78 × 10⁻¹⁵，转为 float32 后一致。包内 `bench/original-source.json` 另列未经应用层改动的对照。
- [腕表详细报告](meridian/Meridian-01-Report.txt) 包含 24 次基准构建和 8 次预计算复测。每表启动 127 条标准建模命令和 196 条[腕表专用命令](meridian/src/horology.inc)，两端使用相同的[装配定义](meridian/scene/watch.py)。测试程序在一个 ARM64 Linux 环境绑定 CPU 7，未锁频。高精度和最高压力档的完整导出均各胜两轮，差距小于 1%。复测中共用导出程序有明显波动。结果涵盖实现、运行库和编译器的共同影响。
- 两包均附源码和授权说明。应用采用 GPL-3.0-or-later。[编译器与运行库源码](https://github.com/mengyun250-max/rattle-arm64/tree/aarch64-v0.20.0) 独立维护。目标为 `aarch64-android`，实测宿主为 ARM64 Linux。编译使用 `--unproved`，仅处理可信输入，整段几何程序的机器码尚无形式化证明。未单独验证 Android Bionic 终端。

## 从源码重建

在 ARM64 Linux 仓库根目录执行。将 RATTLE_ARM64_SDK 设为自行验证过的 Rattle 0.20.0 SDK 绝对路径。脚本检查版本并运行几何测试。腕表另需 Rust 的 aarch64-unknown-linux-musl 目标、Zig 或本机 C 编译器、Python 3.11+ 和 NumPy。

```bash
set -e
bash benchmarks/arm64/native/rebuild-native.sh "$RATTLE_ARM64_SDK"
kit=benchmarks/arm64/meridian
bash "$kit/rebuild.sh" "$RATTLE_ARM64_SDK"
work=$(mktemp -d)
bash "$kit/build-watch.sh" rust travel "$work/rust.glb"
bash "$kit/build-watch.sh" rattle travel "$work/rattle.glb"
python3 "$kit/scene/attributes.py" "$work/rust.glb" "$work/rattle.glb"
```

## 重新运行压力测试

重建后在 benchmarks/arm64/meridian 下执行。请预留至少 2 GiB 空间，选择新的输出目录。

```bash
python3 scene/stress.py ../baseline-run
python3 scene/breakdown.py ../baseline-run/results
bash cached.sh ../cached-kit "$RATTLE_ARM64_SDK"
python3 ../cached-kit/scene/stress.py ../cached-run --levels stress
python3 ../cached-kit/scene/breakdown.py ../cached-run/results
```
