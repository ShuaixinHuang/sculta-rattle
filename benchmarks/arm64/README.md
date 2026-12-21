# Sculta Rattle · ARM64 原生 CLI 与 Meridian 01

[原生 CLI 包](../../downloads/arm64/sculta-rattle-native-0.20.0.tar.gz) · [机械腕表测试套件](../../downloads/arm64/Meridian-01-kit.tar.gz) · [SHA-256](../../downloads/arm64/SHA256SUMS)

本次实验使用 [Sculta Rattle 0.1.0 的 e231cde](https://github.com/ShuaixinHuang/sculta-rattle/commit/e231cdebe0bac0642107daa95603416359445703) 和独立的 [Rattle ARM64 0.20.0 SDK](https://github.com/mengyun250-max/rattle-arm64#下载-0200)。[优化版源码](native/src/main.rt) 直接借用参数，常见输入在栈上暂存截面与角度，大输入仍动态分配。标准库的 `StdoutRecords` 流式写出 OBJ。默认构建和 `src/main.rt` 保持原样。

The first archive includes the measured AArch64 ELF, complete CLI sources, an upstream diff, rebuild instructions, licenses and individual timings. The second includes both engines, the procedural watch, raw samples and validation records. The files under `native/` and `meridian/` expose the build inputs and reports for review. Run the complete kits from fresh directories. No prebuilt program is run by the verification step.

## 复核数据

在仓库根目录运行以下命令。Python 3.11 或更新版本即可，可在其他架构离线复核。脚本只读取文件，校验两层清单、源码副本及测量所用程序的哈希，并从各轮数据重算中位数。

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

## 运行和重建

从仓库根目录执行。请先审阅源码和校验值。预编译程序需在允许执行文件的 ARM64 Linux 目录运行。腕表另需 Python 3.11+ 和 NumPy。下列命令会在临时目录生成两个轻量 GLB，不会改动检出的源码。

```bash
set -e
(cd downloads/arm64 && sha256sum -c SHA256SUMS)
work=$(mktemp -d)
tar -xzf downloads/arm64/sculta-rattle-native-0.20.0.tar.gz -C "$work"
tar -xzf downloads/arm64/Meridian-01-kit.tar.gz -C "$work"
cli="$work/sculta-rattle-native-0.20.0"
kit="$work/Meridian-01-kit"
"$cli/build/sculta-rattle-native" torus 8 2 256 128 > "$work/ring.obj"
bash "$kit/build-watch.sh" rust travel "$work/rust.glb"
bash "$kit/build-watch.sh" rattle travel "$work/rattle.glb"
python3 "$kit/scene/attributes.py" "$work/rust.glb" "$work/rattle.glb"
echo "$work"
```

如需从源文件构建，将 `RATTLE_ARM64_SDK` 设为已校验的 0.20.0 SDK 解压目录。下列步骤不依赖预编译的建模程序。构建脚本会对照原测试 ELF 的 SHA-256。SDK 只在编译时使用。

```bash
work=$(mktemp -d)
cp -R benchmarks/arm64/native "$work/"
bash "$work/native/rebuild-native.sh" "$RATTLE_ARM64_SDK"
python3 tests/geometry.py "$work/native/build/rebuilt-mir"
```

## 重新运行压力测试

在解压后的 `Meridian-01-kit` 根目录执行。基础三档会保留各档最后一轮的 OBJ 和 GLB。请预留至少 2 GiB 的可用空间，选择新的输出路径。可指定允许的 CPU 编号，例如在 `stress.py` 后的参数中追加 `--cpu 7`。六份基准 GLB 的原始校验值在 `evidence/baseline/results/files.json` 中。

```bash
python3 scene/stress.py ../baseline-run
python3 scene/breakdown.py ../baseline-run/results
bash cached.sh ../cached-kit
python3 ../cached-kit/scene/stress.py ../cached-run --levels stress
python3 ../cached-kit/scene/breakdown.py ../cached-run/results
```

套件中的 `rebuild.sh` 可重建两个版本的标准命令、专用命令和计时器。工具链版本、附加验证依赖和逐项复现指令见各包的 README。
