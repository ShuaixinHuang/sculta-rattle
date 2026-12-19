# Sculta Rattle · Rust → Rattle

### 中文宣传片　·　60 秒静音循环　·　[1080p 有声版](https://raw.githubusercontent.com/ShuaixinHuang/sculta-rattle/main/showcase/promo/Sculta-Rattle-Promo-ZH.mp4)

![Sculta Rattle 中文宣传片，展示十二段模型动画、渐进迁移与盒体性能对比](showcase/promo/Sculta-Rattle-Promo-ZH.webp)

### English trailer　·　60 s silent loop　·　[1080p with sound](https://raw.githubusercontent.com/ShuaixinHuang/sculta-rattle/main/showcase/promo/Sculta-Rattle-Promo-EN.mp4)

![Sculta Rattle trailer featuring twelve animations, incremental migration and box benchmarks](showcase/promo/Sculta-Rattle-Promo-EN.webp)

**一份源码，两条编译路径。** 用 Rattle 的 Rust 方言逐个函数迁移几何内核，保留现有的 Rust 类型、循环和测试。修改一次 [`src/main.rt`](src/main.rt)，无需同步维护第二份实现。

**One source, two compiler paths.** Rattle’s Rust dialect lets you migrate a geometry kernel one function at a time. Keep your Rust types, loops and tests, and maintain a single implementation.

[迁移示例 · Migration](#migration)　·　[实测数据 · Benchmarks](#box-benchmarks)　·　[模型视频 · 12 model clips](showcase/films)　·　[快速开始 · Quick start](#build-and-run)

| [**Aureon**](showcase/films/Aureon.mp4) | [**Vektor**](showcase/films/Vektor.mp4) |
|:---:|:---:|
| [![Aureon · motion preview](showcase/loops/Aureon.webp)](showcase/films/Aureon.mp4) | [![Vektor · motion preview](showcase/loops/Vektor.webp)](showcase/films/Vektor.mp4) |

*双铠甲展示 · Armor studies　/　2160 × 2160 · 60 fps · 10 s　/　点击动图打开高清版 · Select a preview for the full clip.*

## Sculta Rattle vs. Sculta

| 盒体基准 · Box benchmark | Sculta 原版 · Original | Sculta Rattle | 结果 · Result |
| :--- | ---: | ---: | :--- |
| 生成 50 万个盒体 · Generate 500,000 boxes | 200.33 ms | 7.13 ms | **28.1×** 吞吐量 · throughput |
| 生成并写出 3 万条 OBJ · Generate and write 30,000 OBJ records | 91.92 ms | 78.20 ms | **−14.9%** 耗时 · elapsed time |
| 逐字节比较 · Byte comparison | 7,986,056 B | 7,986,056 B | **10/10** 轮完全一致 · identical files |

两种实现均由 **rustc** 编译，数据不代表原生 Rattle 编译器的速度。Sculta Rattle 直接填充定长数组，省去原版 Sculta 构造通用网格和转换数据的开销。文件格式化与写盘占了大部分时间，因此导出提速较小。

**rustc compiled both implementations.** Sculta Rattle fills fixed-size arrays directly, skipping the original Sculta implementation’s general mesh construction and conversion. Formatting and I/O account for much of the export time. These results measure the box implementation only. Native Rattle performance remains unverified.

[296 条原始记录 · Raw measurements](benchmarks/box/raw.csv) · [中位数 · Medians](benchmarks/box/summary.csv) · [环境 · Environment](benchmarks/box/environment.txt)

## Migration

**渐进迁移 · Incremental adoption**

在已有 Rust 函数上方声明方言。默认构建只移除首行，交给 rustc 编译。原生 Rattle 目标保留首行，读取同一份源码。这样可以沿用现有测试，逐步验证迁移。

Declare the dialect above existing Rust code. The default build removes the first line for rustc. The experimental native Rattle target reads the same file with that line intact. Both paths share the geometry logic and test cases.

```rust
#![dialect(Rust)]

// src/main.rt
struct Point {
    x: f64,
    y: f64,
    z: f64,
}
```

[`corners`](src/main.rt#L11) 返回四个顶点。上下两层使用相同尺寸即可生成盒体，改变顶层尺寸即可生成矩形棱台。两个形状共用同一段代码。

[`corners`](src/main.rt#L11) returns four vertices. Call it twice with equal dimensions for a box, or vary the top dimensions for a rectangular frustum. A single edit covers both shapes.

[兼容构建 · rustc](#build-and-run) · [原生构建 · Native Rattle](#rattle-build) · [输出对比 · Compare builds](#comparing-compiler-builds)

## Motion gallery · 动态展示

**机械装配 · Mechanical assemblies**　/　2160 × 2160 · 25 fps

| [**Kite**](showcase/films/Kite.mp4) | [**Scarab**](showcase/films/Scarab.mp4) | [**Bastion**](showcase/films/Bastion.mp4) |
|:---:|:---:|:---:|
| [![Kite · motion preview](showcase/loops/Kite.webp)](showcase/films/Kite.mp4) | [![Scarab · motion preview](showcase/loops/Scarab.webp)](showcase/films/Scarab.mp4) | [![Bastion · motion preview](showcase/loops/Bastion.webp)](showcase/films/Bastion.mp4) |

| [**Fist**](showcase/films/Fist.mp4) | [**Snap**](showcase/films/Snap.mp4) | [**Pulse**](showcase/films/Pulse.mp4) |
|:---:|:---:|:---:|
| [![Fist · motion preview](showcase/loops/Fist.webp)](showcase/films/Fist.mp4) | [![Snap · motion preview](showcase/loops/Snap.webp)](showcase/films/Snap.mp4) | [![Pulse · motion preview](showcase/loops/Pulse.webp)](showcase/films/Pulse.mp4) |

**武器与机关 · Blades and mechanisms**　/　2160 × 2160 · 25 fps

| [**Ember**](showcase/films/Ember.mp4) | [**Tempest**](showcase/films/Tempest.mp4) | [**Meridian**](showcase/films/Meridian.mp4) | [**Rime**](showcase/films/Rime.mp4) |
|:---:|:---:|:---:|:---:|
| [![Ember · motion preview](showcase/loops/Ember.webp)](showcase/films/Ember.mp4) | [![Tempest · motion preview](showcase/loops/Tempest.webp)](showcase/films/Tempest.mp4) | [![Meridian · motion preview](showcase/loops/Meridian.webp)](showcase/films/Meridian.mp4) | [![Rime · motion preview](showcase/loops/Rime.webp)](showcase/films/Rime.mp4) |

点击任意动图查看 MP4。两段铠甲视频已按原分辨率和帧率重新压缩，另外十段保留原文件。Kite、Grip（Fist / Snap）、Ember、Scarab、Bastion 和 Pulse 对应六组机械装配。其余五段为扩展视觉作品。视频仅展示造型和动作，渲染不计入基准。

Select any loop to open its MP4. The two armor clips were re-encoded at their original resolution and frame rate. The other ten files are unchanged. The [assembly scripts](#rattle-migration-showcase) cover six designs, with two motions for Grip. Aureon, Vektor, Tempest, Meridian and Rime are additional visual studies. The benchmarks exclude animation and rendering.

<details>
<summary>Pulse Squad · 24 秒双语演示 / Original 24-second demos</summary>

![Pulse Squad · English](showcase/demo.webp)

![六款机械装备中文演示](showcase/demo-zh.webp)

</details>

## Build and run

Generate closed, Z-up meshes from dimensions on the command line. Version 0.1.0 includes a box and a rectangular frustum. Both export Wavefront OBJ with eight vertices, six outward-facing quads and named face groups.

Use GNU Make, Bash, rustc and Python 3. The default build strips the Rattle dialect attribute from `src/main.rt` and compiles the same geometry code with rustc.

```sh
make test
build/sculta-rattle box 40 24 12 > box.obj
build/sculta-rattle frustum 40 30 16 10 20 > frustum.obj
```

Open [box.obj](examples/box.obj) or [frustum.obj](examples/frustum.obj) in an OBJ viewer. Import with Z as the up axis. Coordinates use the same units as the input.

| Command | Dimensions in order |
| --- | --- |
| `box` | Width, depth, height |
| `frustum` | Base width, base depth, top width, top depth, height |

The base lies at −height/2 and the top at +height/2. Each rectangle is centered on the Z axis. The groups are `top`, `bottom`, `front`, `back`, `left` and `right`. The CLI rejects non-finite dimensions and values at or below 1e-9 with exit code 2 and no mesh on stdout.

## Rattle build

The source uses [Rattle's Rust dialect](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/first_programs). On x86-64 Linux, [bootstrap the compiler](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source), then run:

```sh
make native-test RATTLE_DIR=/absolute/path/to/rattle/rattle
build/sculta-rattle-native box 12 8 4 > part.obj
```

The native target uses `--unproved`. Version 0.1.0 was tested with rustc 1.88.0. Native Rattle compilation and formal proofs remain open.

## Geometry tests

The suite compares OBJ examples, checks every directed edge against its reverse, tests outward winding and integrates signed volume over triangles. Fifty seeded frusta are compared with the analytic volume from the linearly interpolated cross sections.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE) and [source attribution](NOTICE.md).

## Rattle migration showcase

[Model generator](showcase/models.py) · [Renderer](showcase/render.py) · [Snap and formation](showcase/choreography.py)

In *Pulse Squad*, a mechanical hand sends a signal to five other machines. The click lands at 4.88 seconds in both soundtracks. The two Pulse Squad README loops are silent. The snap is stylized for readability at 25 fps.

The port extends the original Rust box routine with a shared frustum path and CLI.
The six designs use only the two example meshes.

| Model | Parts | Motion |
| --- | ---: | --- |
| Kite | 398 | Wing deployment and arm lift |
| Grip | 401 | A 14-segment hand snaps its fingers and opens from a fist |
| Ember | 360 | A two-sided guard unfolds around the blade |
| Scarab | 350 | Two sets of three legs alternate |
| Bastion | 370 | Turret swivel and barrel recoil |
| Pulse | 366 | Opposing rotor spins |


The Python showcase scales, rotates and places each part. It does not execute
a native Rattle binary or prove geometry properties.

From the repository root on Linux, use Python 3.10+ with NumPy and Pillow 10+.
Rendering also requires a C++17 compiler, FFmpeg with libx264 and AAC, and
Debian fonts-noto-cjk and fonts-dejavu-core in the default system locations.

```sh
make showcase-test    # regenerate build/*.obj and *.mtl, check exported faces
make showcase-video     # English MP4 with original music
make showcase-video-zh  # Chinese MP4
python3 showcase/preview.py  # README loops from both films
python3 showcase/pack.py     # OBJ/MTL archive including four hand poses
```

The six assemblies have 2,245 parts and 13,470 quads total.
The motion tests check all 14 finger segments and the stationary palm. They also check fingertip proximity before the snap, separation after release and middle-finger travel.
Tests verify indices, reverse edge pairs and outward winding per convex part.
Parts may intersect. This is not a watertight union or a printability test.
The renderer uses a software depth buffer and screen-space shading.

## Box benchmarks

[Raw data · 296 measurements](benchmarks/box/raw.csv) · [Summary](benchmarks/box/summary.csv) · [Test environment](benchmarks/box/environment.txt)

In the CSV files, `forma` is the original Rust baseline, `port` is the adapted Sculta kernel, and `cli` is the rustc compatibility build. Filter `test` by `file`, `memory` or `geometry` to reproduce the table below using the median of `ms` for each variant.

Sculta writes eight corners and six faces directly into fixed-size arrays in the benchmark. Forma builds a general-purpose `PolyMesh` with labels and lineage before conversion to those arrays. For simple boxes, Sculta skips work that matters when editing richer meshes.

| Work per round | Forma | Sculta port | Median time saved |
| --- | ---: | ---: | ---: |
| Generate and write 30,000 OBJ records | 91.92 ms | 78.20 ms | **14.9%** |
| Generate and format 30,000 records in memory | 91.38 ms | 77.25 ms | **15.5%** |
| Generate 500,000 boxes into arrays | 200.33 ms | 7.13 ms | **96.4%** |

The geometry-only test includes Forma’s mesh allocation, conversion and cleanup. Its **28.1×** ratio narrows to **1.18×** once both paths format and write OBJ.

<details>
<summary>Method, source revisions and limitations · 测试方法与适用范围</summary>

- Linux x86-64, AMD EPYC 9V74, rustc 1.85.1, edition 2021, `-O`. Shared host with variable CPU frequency. One warm-up and ten timed rounds per variant, rotating order. Savings use unrounded medians.
- The harness extracts [Forma’s make_box](https://github.com/ShuaixinHuang/forma/blob/bbd102391bb58932fdbcc3a5865486ccb5245487/crates/forma-core/src/primitives.rs) and adapts [Sculta’s solid and corners](https://github.com/ShuaixinHuang/sculta-rattle/blob/e9a4624c4bd988ca0eb7787ae6db9f2facbd8b25/src/main.rt) to the same array layout. Both run single-threaded.
- Each file round concatenates independent OBJ records into one file per variant using a 64 KiB buffer with flush, without fsync. All ten pairs matched byte for byte (7,986,056 bytes per file). File times ranged from 85.92–114.50 ms for Forma and 72.82–84.11 ms for Sculta.
- 两侧均使用 rustc 编译。Sculta 直接填充定长数组，省去了 Forma 通用网格的分配、标签、谱系维护和转换。28.1 倍仅适用于几何构建环节。写出 OBJ 时，耗时减少 14.9%。这些数据无法推断原生 Rattle 编译器、Blender 渲染或 GPU 性能。

</details>

### Comparing compiler builds

[Rattle's 10x debug build and sub-100 ms incremental targets](https://github.com/anthropics/rattle)
are language goals. Use the commands below to measure native Rattle on your machine.
Once both builds pass their suites, compare identical CLI workloads:

```sh
make test
make native-test RATTLE_DIR=/absolute/path/to/rattle/rattle
python3 tests/compare_cli.py build/sculta-rattle build/sculta-rattle-native --rounds 50
```

The script checks exact stdout equality, alternates execution order and reports
median wall time including startup and stdout capture. This measures two builds
of the port, not historical Forma, compiler speed or isolated geometry throughput.
Record CPU, OS, toolchain revisions and optimization flags alongside any results.
