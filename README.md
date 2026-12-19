# Sculta

**One geometry source. Two compiler paths.**

Rattle’s Rust dialect lets you migrate a geometry kernel one function at a time. Keep your Rust types, loops and tests. Build the same [source](src/main.rt) with rustc today and try the native Rattle compiler without maintaining a second implementation.

**一份几何源码，两条编译路径。** Rattle 的 Rust 方言让你按函数逐步迁移，沿用现有的类型、循环和测试。修改一次几何逻辑，两条构建路径同步更新。

| What you get | How Sculta uses it |
| --- | --- |
| Incremental adoption | `#![dialect(Rust)]` selects the dialect. Strip that single line for rustc. |
| Shared geometry | `corners` returns `[Point; 4]`. The same two rings define a box or a tapered frustum. |
| Verifiable output | [Compare both builds](tests/compare_cli.py) byte for byte with the same CLI inputs. |

**Sculta vs. Forma** · [28.1× geometry throughput · 14.9% less time for batch OBJ export](#box-benchmarks) · rustc builds

![Sculta in action — six articulated designs. Full 24-second silent loop.](showcase/demo.webp)

<details>
<summary>中文演示 · 24 秒</summary>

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

In *Pulse Squad*, a mechanical hand sends a signal to five other machines. The click lands at 4.88 seconds in both soundtracks. The README loops are silent. The snap is stylized for readability at 25 fps.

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
