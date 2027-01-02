<h1 align="center"><img src="showcase/identity.svg" width="100%" alt="Sculta Rattle · Rust → Rattle · OBJ"></h1>

<p align="center">
  <strong>Sculta 是用 Rattle 开发的开源三维建模工具。</strong> 通过 MCP，让 AI 根据尺寸生成参数化零件、检查齿轮干涉或制作机构运动动画。设计底板时，指定孔位、槽宽和型腔深度，即可一次生成 STEP 实体和 PDF 三视图。用离线 Studio 查看模型、转换格式。<br>
  <strong>Sculta is an open-source 3D modeling toolkit built with Rattle.</strong> Connect an AI assistant via MCP to create parametric parts, check gear interference, or animate mechanisms. For a mounting plate, specify hole positions, slot widths, and pocket depths to generate a STEP solid and a three-view PDF drawing in one call. Use Studio offline to inspect models and convert files.
</p>

<p align="center">
  <a href="#box-benchmarks">性能 · Benchmarks</a>　/　<a href="#gallery">模型 · Gallery</a>　/　<a href="#films">宣传片 · Films</a>　/　<a href="#build-and-run">快速开始 · Quick start</a>　/　<a href="#migration">迁移 · Migration</a>
</p>

<a name="box-benchmarks"></a>

## 性能对比 · Box benchmarks

| **28.1×** | **−14.9%** | **10/10** |
| :---: | :---: | :---: |
| 盒体生成吞吐量<br>Box throughput | OBJ 批量导出耗时<br>Batch export time | 输出逐字节一致<br>Byte-identical runs |

<p align="center"><sub>Sculta Rattle vs. Sculta 原版 · Original Sculta　/　<a href="benchmarks/box/summary.csv">10 轮中位数 · Median of 10 runs</a></sub></p>

**Sculta Rattle 与原版 Sculta** 在同一台 AMD EPYC 9V74 上使用 rustc 1.85.1 编译，表中耗时取 10 轮中位数。  
**Sculta Rattle and original Sculta** were built with rustc 1.85.1 on the same AMD EPYC 9V74 host. Times are medians of ten runs.

| 每轮任务 · Workload | Sculta | Sculta Rattle | 结果 · Result |
| :--- | ---: | ---: | ---: |
| 50 万个盒体 · 500k boxes | 200.33 ms | 7.13 ms | **28.1×** throughput |
| 内存格式化 · Format 30k records | 91.38 ms | 77.25 ms | **−15.5%** |
| OBJ 写盘 · Export 30k records | 91.92 ms | 78.20 ms | **−14.9%** |
| OBJ 文件大小 · File size | 7,986,056 B | 7,986,056 B | **0 B** |

Sculta Rattle 直接把 8 个顶点和 6 个面写进定长数组，省去构建和转换通用网格的开销。加入文本格式化和写盘后，整体导出速度为原版的 **1.18 倍**。10 轮输出均逐字节一致。

Sculta Rattle writes eight vertices and six faces directly into fixed-size arrays, avoiding general mesh allocation and conversion. Including formatting and disk writes, export runs **1.18×** as fast. All ten file pairs matched byte for byte.

[296 条原始记录 · Raw data](benchmarks/box/raw.csv)　·　[汇总 · Summary](benchmarks/box/summary.csv)　·　[环境 · Environment](benchmarks/box/environment.txt)

用 `python3 benchmarks/box/compare.py` 复算上表前三项。28.1× 仅适用于历史 rustc 内核对比。以下命令独立测量兼容版与原生版 CLI，包含进程启动和标准输出读取。每个模型预热一次，再交替顺序执行 100 轮，逐次检查 OBJ 字节一致性。请使用新的 CSV 路径。

Run `python3 benchmarks/box/compare.py` to recompute the first three rows. The 28.1× figure applies only to the historical rustc kernels. To compare compatibility and native CLIs including startup and stdout capture, use a fresh CSV path below. Each shape gets one warm-up per binary and 100 alternating paired rounds with byte-for-byte OBJ checks.

```sh
make native-check
python3 benchmarks/box/compare.py --cli build/sculta-rattle build/sculta-rattle-native --out build/cli-times.csv
```

<details>
<summary>测量方法与版本 · Method and revisions</summary>

原始数据中的 `forma` 对应原版 Sculta，`port` 对应 Sculta Rattle，`cli` 为兼容构建。  
In the CSVs, `forma` denotes original Sculta, `port` the adapted Sculta Rattle kernel and `cli` the compatibility build. Group by `test` and `variant` and take the median of `ms`.

- Linux x86-64, AMD EPYC 9V74, rustc 1.85.1, edition 2021, `-O`. Shared host with variable CPU frequency. One warm-up and ten timed rounds per variant, rotating order. Savings use unrounded medians.
- The harness extracts [the original make_box](https://github.com/ShuaixinHuang/forma/blob/bbd102391bb58932fdbcc3a5865486ccb5245487/crates/forma-core/src/primitives.rs) and adapts [Sculta Rattle’s solid and corners](https://github.com/ShuaixinHuang/sculta-rattle/blob/e9a4624c4bd988ca0eb7787ae6db9f2facbd8b25/src/main.rt) to the same array layout. Both run single-threaded.
- Each file round concatenates independent OBJ records into one file per variant using a 64 KiB buffer with flush, without fsync. All ten pairs matched byte for byte (7,986,056 bytes per file). File times ranged from 85.92–114.50 ms for Sculta and 72.82–84.11 ms for Sculta Rattle.

</details>

<a name="gallery"></a>

## 动态模型 · Motion gallery

12 段动画均可直接预览。点击模型查看 2160 × 2160 的 MP4。  
Watch all 12 loops here. Select a model to open its 2160 × 2160 MP4.

### 铠甲 · Armor

| [**Aureon**](showcase/films/Aureon.mp4) | [**Vektor**](showcase/films/Vektor.mp4) |
|:---:|:---:|
| [![Aureon](showcase/loops/Aureon.webp)](showcase/films/Aureon.mp4) | [![Vektor](showcase/loops/Vektor.webp)](showcase/films/Vektor.mp4) |

### 机械装配 · Machines

| [**Kite**](showcase/films/Kite.mp4) | [**Scarab**](showcase/films/Scarab.mp4) | [**Bastion**](showcase/films/Bastion.mp4) |
|:---:|:---:|:---:|
| [![Kite](showcase/loops/Kite.webp)](showcase/films/Kite.mp4) | [![Scarab](showcase/loops/Scarab.webp)](showcase/films/Scarab.mp4) | [![Bastion](showcase/loops/Bastion.webp)](showcase/films/Bastion.mp4) |

| [**Fist**](showcase/films/Fist.mp4) | [**Snap**](showcase/films/Snap.mp4) | [**Pulse**](showcase/films/Pulse.mp4) |
|:---:|:---:|:---:|
| [![Fist](showcase/loops/Fist.webp)](showcase/films/Fist.mp4) | [![Snap](showcase/loops/Snap.webp)](showcase/films/Snap.mp4) | [![Pulse](showcase/loops/Pulse.webp)](showcase/films/Pulse.mp4) |

### 武器与机关 · Blades and mechanisms

| [**Ember**](showcase/films/Ember.mp4) | [**Tempest**](showcase/films/Tempest.mp4) | [**Meridian**](showcase/films/Meridian.mp4) | [**Rime**](showcase/films/Rime.mp4) |
|:---:|:---:|:---:|:---:|
| [![Ember](showcase/loops/Ember.webp)](showcase/films/Ember.mp4) | [![Tempest](showcase/loops/Tempest.webp)](showcase/films/Tempest.mp4) | [![Meridian](showcase/loops/Meridian.webp)](showcase/films/Meridian.mp4) | [![Rime](showcase/loops/Rime.webp)](showcase/films/Rime.mp4) |

**2,245 个零件 · 13,470 个四边形面**　/　**2,245 parts · 13,470 quads**

[装配脚本](showcase/models.py)用长方体和矩形棱台构建六款机械模型。Grip 包含握拳和响指两段动作。两套铠甲与 Tempest、Meridian、Rime 为扩展作品。

The [assembly scripts](showcase/models.py) combine boxes and frusta into six machines. Grip appears twice as Fist and Snap. The two suits, Tempest, Meridian and Rime are additional design studies.

<details>
<summary>Pulse Squad · 24 秒双语演示 / Original 24-second demos</summary>

![Pulse Squad · English](showcase/demo.webp)

![六款机械装备中文演示](showcase/demo-zh.webp)

</details>

<details>
<summary>六款模型的零件数与复现步骤 · Parts and reproduction</summary>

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


The Python showcase scales, rotates and places each part.

From the repository root on Linux, use Python 3.10+ with NumPy and Pillow 10+.
Rendering also requires a C++17 compiler, FFmpeg with libx264 and AAC, and
Debian fonts-noto-cjk and fonts-dejavu-core in the default system locations.

```sh
make showcase-test      # regenerate build/*.obj and *.mtl, check exported faces
make showcase-video     # English MP4 with original music
make showcase-video-zh  # Chinese MP4
python3 showcase/preview.py  # README loops from both films
python3 showcase/pack.py     # OBJ/MTL archive including four hand poses
```

如果 GPU 宣传片已渲染完但合成失败，运行 `bash gpu.sh --encode-only`。
只用 CPU 和 FFmpeg 即可重建 `build/gpu/EN.mp4` 和 `build/gpu/ZH.mp4`。
需要 `build/gpu/0000.png` 到 `0599.png` 以及仓库内两部原始宣传片。两种语言都通过 600 帧解码检查后才替换旧视频。

If encoding fails after the GPU showcase render, run `bash gpu.sh --encode-only`
on a CPU machine with FFmpeg. Keep both original showcase movies and
`build/gpu/0000.png` through `0599.png`. The command skips Blender and GPU
setup and checks that both movies decode to 600 frames before replacing
`build/gpu/EN.mp4` and `build/gpu/ZH.mp4`.


The motion tests check all 14 finger segments and the stationary palm. They also check fingertip proximity before the snap, separation after release and middle-finger travel.
Tests verify indices, reverse edge pairs and outward winding per convex part.
Parts may intersect. This is not a watertight union or a printability test.
The renderer uses a software depth buffer and screen-space shading.

</details>

## 桌面版 · Desktop downloads

[下载三平台版本 · Desktop releases](https://github.com/ShuaixinHuang/sculta-rattle/releases) · 选择标题为 Sculta Desktop 的版本，解压并阅读 `START.txt`。双击包内的 `index.html` 打开 Studio。命令行程序可独立生成 OBJ。

| 系统 / Platform | ZIP | CLI |
|---|---|---|
| Windows x64 | Sculta-Windows-x64.zip | sculta-rattle.exe |
| Linux x64 | Sculta-Linux-x64.zip | sculta-rattle |
| macOS Apple Silicon | Sculta-macOS-arm64.zip | sculta-rattle |

Each ZIP includes browser-based offline Studio and an unsigned Rust compatibility CLI. Check SHA256SUMS.txt before use. MCP and STEP dependencies are separate. Intel Mac users can use the Studio ZIP or build locally with Python 3.10+ and Rust via `python3 tools/desktop.py`. On Windows run `py -3 tools/desktop.py` with Rust and MSVC build tools installed.

## 建模工具 · Modeling tools

### 让 AI 直接建模 · Local MCP server

在本机克隆仓库后执行以下命令。需要 GNU Make、rustc 和 Python 3.10+。  
Run from the repository root. The server uses local stdio and the compiled Sculta CLI.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/requirements-mcp.txt
make
.venv/bin/python tests/mcp_stdio.py
```

Windows 用户也可以将桌面版中的 `sculta-rattle.exe` 复制到仓库的 `build` 目录，跳过 `make`。虚拟环境中的 Python 路径为 `.venv\Scripts\python.exe`。

On Windows, you can skip `make` by copying the matching desktop release's CLI to `build\sculta-rattle.exe`. Use `.venv\Scripts\python.exe` for the virtual environment.

在支持本地 stdio 的客户端配置中加入以下条目，将路径替换为实际绝对路径，重启客户端。  
For clients using `mcpServers`, replace the paths and restart the client.

```json
{
  "mcpServers": {
    "sculta": {
      "command": "/absolute/path/sculta-rattle/.venv/bin/python",
      "args": ["/absolute/path/sculta-rattle/tools/sculta_mcp.py",
               "--output-dir", "/absolute/path/sculta-models"]
    }
  }
}
```

> 用 Sculta 生成外径 24、内径 18、高 30 的空心管，96 段，导出 STL，告诉我保存位置。

The corresponding call is `sculta_pipe` with `{"outer_radius":12,"inner_radius":9,"height":30,"segments":96,"format":"stl"}`.
Other tools: `sculta_box`, `sculta_frustum`, `sculta_cylinder`, `sculta_cone`, `sculta_sphere`, `sculta_torus`, `sculta_revolve`.
All eight save unique local files (OBJ by default, binary STL on request) and return the path, byte size, XYZ extents and mesh counts. Output defaults to `build/models`. Units are chosen by the caller. Open the saved path in Studio for preview. The server can also edit local solids using the following tool.

#### 底板工程图 · Plate drawings

> 绘制 100 × 80 × 20 mm 底板，四角各一个直径 8 mm 的通孔，孔心距相邻两边各 10 mm。中心开直径 35 mm 的通孔。输出三视图、孔位表和 DXF。

更新依赖后重启 MCP。调用 `sculta_plate_drawing`，坐标以俯视图左下角为原点，向右为 X 正向，向上为 Y 正向。

```json
{"width":100,"depth":80,"thickness":20,"holes":[
  {"x":10,"y":10,"diameter":8},{"x":90,"y":10,"diameter":8},
  {"x":90,"y":70,"diameter":8},{"x":10,"y":70,"diameter":8},
  {"x":50,"y":40,"diameter":35}
]}
```

The A3 PDF uses third-angle projection and a coordinate table. Use the stated dimensions in mm. Crowded views may omit hole labels. The CSV lists holes before pockets. The through-hole example retains the original six columns and OUTLINE and HOLES layers.

##### 混合特征 · Mixed plate features

```json
{"width":160,"depth":100,"thickness":20,"linear_tolerance":0.1,
 "holes":[
  {"x":15,"y":15,"diameter":8,"thread_pitch":1.25},
  {"x":145,"y":15,"diameter":8,"depth":12},
  {"x":15,"y":85,"diameter":8,"recess":"counterbore","outer":16,"recess_depth":5},
  {"x":145,"y":85,"diameter":8,"recess":"countersink","outer":16,"recess_depth":4},
  {"x":80,"y":65,"diameter":36,"depth":8}],
 "pockets":[{"x":80,"y":24,"width":76,"height":16,"depth":6}]}
```

所有 XY 为中心坐标。深度从顶面向下量，省略孔深表示贯通。矩形槽默认直角，宽沿 X、高沿 Y。螺纹孔只标公称直径和螺距，THREAD_NOMINAL 图层不能用作底钻尺寸。有螺纹时不估算净体积。线性公差由用户指定，示例值仅供演示。

Use up to 12 features and three decimal places in mm. Blind holes have flat bottoms. Counterbores have flat shoulders. Countersinks use outer diameter and axial depth. DXF layer suffixes such as BLIND_Z12 encode depth from the top. Nominal metric threads are callouts only. Threaded plates return null volume. Optional linear tolerance is a drawing note and does not affect nominal overlap checks. The tool rejects tangent or overlapping footprints. Review tolerances, tooling, corner radii and thread details separately before machining.

##### 图纸与实体同步输出 · Drawings and solids

在 `sculta_plate_drawing` 中加入 `"include_models":true`，用同一组参数生成五个文件。默认仍只生成 PDF、DXF 和 CSV。模型原点在底板左下角的底面，顶面 Z 等于板厚，切削深度从顶面向下量。

```json
{"width":100,"depth":80,"thickness":20,"include_models":true,
 "holes":[{"x":15,"y":15,"diameter":8},{"x":50,"y":40,"diameter":30,"depth":6}]}
```

Use `paths.stl` and `paths.3mf` for the same closed mesh in mm. Circular sections use 128 segments. Compare `mesh_volume_mm3` with the ideal `net_volume_mm3` to see the tessellation difference. Pockets default to square corners. The drawing tolerance does not resize the mesh.

两种网格共用 STL 的单精度坐标。若舍入导致顶点重合、三角形退化或法向偏转至少 90°，工具会在写入文件前停止。槽宽、槽高、圆角半径、孔径、沉孔外径和切削深度也必须保持图纸的 0.001 毫米精度。圆角型腔和腰形槽的半径沿 X、Y 两个方向分别检查两端。只需图纸和尺寸表时，可设 `"include_models":false`。

Both meshes use the same float32 coordinates. Export stops before writing files if rounding merges vertices, collapses a triangle or turns a face normal by 90° or more. Pocket widths, heights and corner radii, bore and recess diameters and cut depths must also match the drawing at 0.001 mm resolution. For rounded pockets and slots, the radius is checked at both ends along X and Y. Set `"include_models":false` for the PDF, DXF and CSV alone.

带螺纹标注的图纸需要显式设置 `"nominal_thread_preview":true` 才能导出模型。预览用公称直径光孔表示螺纹，不能据此确定攻丝底孔。Thread previews use smooth nominal bores, carry `nominal-preview` in the model filenames and leave analytic net volume unset. They omit thread geometry and tap drill sizing.

##### 圆角型腔、腰形槽与 STEP · Rounded pockets, slots and STEP

可选安装 `.venv/bin/python -m pip install -r tools/requirements-step.txt` 后重启 MCP。下面的底板带 R4 型腔和一条横向腰形槽。长宽均为外包尺寸，槽深从顶面向下量。

```json
{"width":100,"depth":80,"thickness":20,"holes":[],
 "pockets":[{"x":30,"y":20,"width":40,"height":16,"depth":5,"radius":8},
            {"x":30,"y":55,"width":40,"height":24,"depth":8,"radius":4}],
 "include_step":true,"include_models":true}
```

Set `radius` from zero to half the shorter side. The upper limit gives a horizontal or vertical slot, or a circle for equal sides. DXF profiles use circular arcs. The CSV adds `radius_mm` when a radius is nonzero. Features remain axis-aligned with flat floors.

当宽和高都等于半径的两倍时，型腔为圆形。原始图纸和尺寸表保留型腔标注。STEP 回读时，工具按几何形状将其识别为同位置、同直径、同深度的平底盲孔。

The drawing and CSV label a circular pocket as `POCKET`. When reading the STEP geometry back, Sculta recognizes it as a flat-bottom blind hole with the same center, diameter and depth.

Install the optional STEP requirements above and restart MCP. `include_step` returns `paths.step` independently of STL and 3MF. CadQuery builds the solid from dimensions and reopens it to verify validity and volume. Threaded holes still require explicit nominal previews. STEP export applies to plate drawings only.

使用 `sculta_step_plan` 或 `sculta_step_plate` 时，请只导出板件这一个实体。若文件中还有其他实体或独立的壳、面、曲线、点，工具会在生成图纸或清单前停止。可在 CAD 软件中单独选中板件，关闭辅助几何的导出后重试。

For `sculta_step_plan` and `sculta_step_plate`, export the plate as a single solid. Extra solids or standalone shells, faces, curves or points stop the import before any drawing or inventory is written. Select just the plate in your CAD tool and exclude construction geometry when exporting.

##### 六面特征清单 · STEP face inventory

将单个轴对齐的矩形板件放入 MCP 输出目录，调用 `sculta_step_plan`，参数为 `{"filename":"plate.step"}`。按几何上所需的最少进刀方向分组，通孔只列一次。每行包含所在面、世界坐标系下的面原点、局部 U/V 轴及中心坐标，深度向内量。设置 `export_csv=false` 只返回数据。最多支持 12 个独立特征，遇到相交或无法还原的切除体会拒绝整份清单。装夹、刀具可达性和工序顺序需另行审核。

Call `sculta_step_plan` on one axis-aligned rectangular STEP plate in the MCP output directory. The CSV groups features by the fewest geometric entry directions. Through holes appear once with alternative faces listed. U/V offsets use the indicated world-space surface corner. Depth runs inward. Review fixtures, reach and sequencing separately. With STEP dependencies installed, run `python3 tests/step_faces.py`.

STEP 导出会一次切除已通过间距校验的独立孔槽。生成六面清单时，程序直接重建每个候选特征的切除体，分别检查它与原始切除体之间两个方向的实体差集。

Run `python3 tests/bench_step.py` with the STEP dependencies to time export, face inventory and plate recognition on plates with 12 through holes or 12 mixed features. Add `--baseline /path/to/previous/tools/plate_drawing.py` to alternate versions. The benchmark reports medians of five runs after warm-up, compares inventories and dimensions, and checks both solid differences after reopening each export.

##### STEP 自动出图 · Drawings from STEP

安装上述可选依赖，将可信的单实体底板放入 MCP 输出目录。调用 `sculta_step_plate`，只传文件名。工具从顶面识别通孔、平底盲孔、沉孔、矩形及圆角型腔和腰形槽，并返回 PDF 三视图、DXF 和 CSV。设置 `draw` 为 false 可仅分析。返回的 `parameters` 可以直接传给 `sculta_plate_drawing` 修改再出图。

```json
{"filename":"plate.step","draw":true}
```

Use a single axis-aligned rectangular solid with independent cuts opening on +Z. Input must be a local .step or .stp basename up to 16 MiB. Dimensions must resolve to 0.001 mm. The tool subtracts the part from its bounding block, fits up to 12 features and checks both solid differences against a reconstruction before drawing. Unsupported cuts or a mismatch stop export.

Coordinates are local to the lower-left bottom corner. Add `origin_mm` to local XYZ to recover source coordinates. Review feature IDs, hole purpose, threads and tolerances separately. Geometry alone cannot recover that design intent.

#### 3MF 交换 · 3D printing via MCP

更新依赖并重启 MCP 服务。把闭合的 OBJ 或二进制 STL 放入输出目录，调用 `sculta_3mf`。输入坐标按毫米解释。导入 3MF 时，将返回的文件名填入第二个示例。双向转换都会去掉未被三角面引用的顶点。导入 3MF 时，经过变换和单位换算后，各坐标的绝对值不能超过 10¹⁵ 毫米。

导入器查找 3MF 包内的根关系文件和模型文件时，忽略 ASCII 字母的大小写。若同一路径匹配多个文件，导入会停止。请删除重复项或修正包内路径后再试。

导入非毫米模型时，导入器用 XML 中的十进制数计算构建项变换和单位换算，再将毫米坐标转为双精度浮点数。对于毫米模型，如果缩放或旋转后的大坐标与平移量相互抵消，导入器也会用原始十进制数重新计算受影响的坐标。镜像变换会反转三角面的顶点顺序，保持外法向。如果二进制 STL 的单精度坐标无法区分相邻顶点，请选择双精度 OBJ。

```json
{"filename":"housing.obj","format":"3mf"}
```

```json
{"filename":"converted-EXAMPLE.3mf","format":"stl"}
```

Run `.venv/bin/python -m pip install -r tools/requirements-mcp.txt` and restart MCP. Use basenames only. Choose `obj` or `stl` for 3MF imports. Both directions omit unreferenced vertices. On import, each coordinate must be within ±10¹⁵ mm after the build transform and unit conversion.

The importer ignores ASCII case when locating the root relationships and model files inside a 3MF package. If either path matches multiple files, remove duplicate entries or correct the paths before retrying.

For models in other units, Sculta applies the build item transform and converts to millimeters using the original XML decimals before rounding to float64. For millimeter models, it recomputes affected coordinates from the original decimals when large terms cancel. A reflection reverses triangle winding to keep normals pointing outward. Choose OBJ (float64) if binary STL (float32) cannot distinguish adjacent vertices.

One Core mesh object and one build item, up to 100,000 triangles, 16 MiB input and 16 MiB model XML. Geometry only. Components, required extensions, colors and slicer settings are outside this workflow. Check scale and orientation in your slicer. The offline viewer can open the converted OBJ or STL.

#### 参数化机械零件 · Mechanical parts

> 生成模数 1、齿宽 6 的行星齿轮组。太阳轮 24 齿，行星轮 18 齿，共 3 个。把返回的 parts 交给 sculta_assemble，检查静态干涉并输出爆炸图和零件清单。

Each tool accepts `format` (OBJ by default, or STL). Use one length unit throughout. All bores are diameters. These are reference meshes for layout and fit studies. No manufacturing tolerances, strength ratings or standards compliance are implied.

| Tool | Example inputs |
| --- | --- |
| `sculta_gear` | `{"teeth":24,"module":2,"width":8,"bore":10}` |
| `sculta_planetary` | `{"module":1,"width":6,"sun_teeth":24,"planet_teeth":18,"planets":3}` |
| `sculta_fastener` | `{"kind":"bolt","diameter":8,"length":30,"outer":13}` |
| `sculta_flange` | `{"outer":80,"bore":20,"thickness":8,"bolt_circle":60,"hole_diameter":6,"holes":6}` |
| `sculta_coupling` | `{"outer":24,"length":35,"bore_a":10,"bore_b":12}` |
| `sculta_spring` | `{"mean_diameter":20,"wire":2,"pitch":5,"turns":6}` |
| `sculta_bearing` | `{"outer":32,"bore":12,"width":10,"balls":8}` |

- The 20° spur gear uses sampled involute flanks and simplified roots. Planetary output includes sun, planet and ring files. Pass the returned `parts` directly to `sculta_assemble`. The example gives a 60-tooth ring and a nominal 3.5:1 ratio with fixed ring, sun input and carrier output. The static meshes omit the carrier and shafts. Use `sculta_planetary_motion` for a motion preview.
- Keep each spur, sun or planet bore below the root diameter `(teeth - 2.5) × module`. Sculta adds samples along the tooth roots when the bore approaches this limit. If the cut splits the gear or fails to produce a through hole, export stops.
- Fastener kinds are `bolt`, `nut` and `washer`. Specify shank diameter and length for bolts or through-hole diameter and thickness for nuts and washers. Outer is hex width across flats or washer diameter. Bolt head height is 0.65 times shank diameter. Threads are omitted.
- The 96-sided bolt shank runs from `Z = -length` to the underside of the hex head at `Z = 0`. The hex nut has a 96-sided through hole. If STL rounding would make the shank or bore touch a flat, use OBJ or increase the width across flats.
- Washers use two concentric 96-sided rings on each face at `Z = ±length/2`. The radial wall is `(outer - diameter)/2`. At each corner, rounding may change the wall by at most the natural narrowing at a facet midpoint, about 0.054% of the wall. If STL exceeds this limit, use OBJ or widen the wall.
- Couplings span `-length/2` to `+length/2` along Z. The 96-sided bore has diameter `bore_a` on the negative side and `bore_b` on the positive side. Different diameters form a flat shoulder at Z = 0. Equal diameters give one straight through hole. Use OBJ if STL rounding merges a thin wall or shoulder.
- Flanges return bolt hole centers for placing fasteners. Sculta checks that the holes stay separate and that each corner of the 48-sided bolt holes and optional 96-sided bore survives on both faces. The maximum corner displacement is the gap between the circle and the midpoint of one facet. Use OBJ if STL rounding exceeds this limit. If the cut itself loses detail, increase the hole diameter or clearance.
- The bearing uses separate balls and straight rings without a cage or grooves. Both rings normally have 96 sides. For narrow gaps Sculta increases the outer ring to 192 sides so its inner facets clear the balls, allowing for STL rounding. If clearance is still insufficient, increase the outer diameter or reduce the bore.
- The open-coil spring sweeps a 16-sided wire section in the radial and axial plane, with 64 steps per turn and flat end caps. At fixed mean diameter, wire diameter and turn count, pitch changes the axial span while preserving the swept volume.

螺栓、垫圈与轴承导出测试 · After building the CLI and installing the MCP dependencies, run `python3 tests/bench_fastener.py` for bolts and washers or `python3 tests/bench_bearing.py` for bearings with 8 and 48 balls. Add `--baseline /path/to/previous/tools/mechanical.py` to compare versions. Both benchmarks time nine in-process MCP calls per case and format after warm-up, including file writes. They check the exported models outside the timed interval.

弹簧建模与导出测试 · Run `python3 tests/bench_spring.py` for 6 and 40 turns. Add `--baseline /path/to/previous/tools/mechanical.py` to compare vertex coordinates, triangle indices and exported OBJ and STL files byte for byte. Each median covers nine runs after warm-up, measuring mesh construction alone or with validation and file writes. A separate run measures peak allocations visible to Python’s `tracemalloc`, which excludes untracked native memory.

圆柱建模复测 · For composite and mechanical parts, the MCP server reuses up to eight unit cylinder meshes from the CLI by segment count. Each build scales a fresh copy to the requested radius and height. After building the CLI and installing MCP dependencies, run `python3 tests/bench_cylinder.py` to measure repeated builds of a four-step part, a flange and a bored gear. Add `--baseline /path/to/previous/tools/sculta_mcp.py` to compare both versions with the same CLI. Add `--cold` to empty the cylinder cache before each request. The benchmark reports the median of nine calls after warm-up, including OBJ or STL writes, and compares file bytes and model metadata outside the timed interval.

#### 曲柄滑块 · Slider crank

> 用半径 10 mm 的曲柄和长 40 mm 的连杆驱动活塞，每分钟 30 转。导出一整圈动画和逐帧运动数据。

Call `sculta_slider_crank` after restarting the MCP server.

```json
{"crank_radius":10,"rod_length":40,"rpm":30,"start_deg":0,"seconds":2,"fps":24}
```

示例输出 48 帧 MP4 和 48 行数据。行程 20 mm，周期 2 秒。位移从滑块最左端算起，向右为正。设 `video` 为 false 可仅输出 CSV。再关闭 `export_csv` 可只返回摘要。

The crank starts on +X and positive rpm rotates counterclockwise. The inline slider runs to the right of the pivot. Rod length must exceed crank radius. The CSV records time, unwrapped angle, crank pin coordinates, slider X, displacement from the left limit, velocity and acceleration in your length unit and seconds. Row i samples time i/fps, starting at zero. Stroke and period describe the full cycle. Peak magnitudes cover only sampled times. The schematic illustrates ideal kinematics without loads or collision checks.

##### 多级齿轮驱动 · Compound gear drive

> 用两级外啮合齿轮驱动活塞，输入 120 rpm。第一级 20 齿带 40 齿，第二级 24 齿带 48 齿。输出一整圈的动画和各轴转角。

Pass the stages to `sculta_slider_crank` in power flow order.

```json
{"crank_radius":10,"rod_length":40,"rpm":120,"seconds":2,"fps":24,
 "gear_stages":[{"driver":20,"driven":40},{"driver":24,"driven":48}]}
```

各轴转速依次为 +120、−60、+30 rpm，曲柄周期为 2 秒。视频中的 S0 是输入轴，最后一轴带动曲柄。CSV 新增各轴相对起始位置的累计转角。省略齿轮参数即可沿用直接驱动和原有 CSV 格式。

Each external pair reverses rotation. The driven gear shares a shaft with the next driver. Use up to four pairs with 18–120 teeth per gear. Input and crank speeds are limited to ±120 rpm, excluding zero. `shaft_rpm` preserves direction and `reduction_ratio` is the absolute input speed divided by crank speed. `start_deg` sets the crank position independently of shaft travel. Indicators show angular travel at frame times and may alias at high intermediate speeds. This ideal speed model omits tooth geometry, backlash and torque.

#### 盘形凸轮 · Radial cam

> 设计基圆半径 20、升程 10、厚度 6 的凸轮。推程 120°，远休止 60°，回程 120°，其余 60° 近休止。输出 STL、运动曲线动画和逐帧数据。

Call `sculta_cam` with the following settings for one revolution in two seconds.

```json
{"base_radius":20,"lift":10,"width":6,"rise_deg":120,"high_dwell_deg":60,"return_deg":120,"rpm":30,"seconds":2,"fps":24,"mesh":"stl"}
```

采用摆线运动规律和沿 +Y 移动的对心尖顶从动件。CSV 按秒记录转角、升程、速度、加速度及压力角绝对值。峰值只覆盖采样时刻。可使用 `gear_stages` 驱动，负转速沿同一轮廓反向运行。

Use one length unit throughout. Positive angles rotate counterclockwise. The remaining angle is low dwell. Set `video` and `export_csv` to false to skip those files. Optional `mesh` accepts `obj` or `stl` and returns a solid disk in `model.path` at zero rotation with a 0.5° profile step and no bore. The video and CSV start at `start_deg`. The ideal point follower model excludes roller compensation, forces and manufacturing tolerances.

#### 四连杆轨迹 · Four-bar linkage

> 机架长 80，曲柄长 20，连杆长 75，输出杆长 55。追踪连杆中点一整圈，输出动画、逐帧坐标和采样中最小的传动角。

Call `sculta_four_bar` with lengths in one unit. This example records one turn at 30 rpm.

```json
{"ground":80,"crank":20,"coupler":75,"output":55,"branch":"left","trace_fraction":0.5,"rpm":30,"seconds":2,"fps":24}
```

固定铰点位于 (0, 0) 和 (80, 0)。从曲柄销朝输出杆固定铰点看，`left` 和 `right` 选择活动铰点所在的一侧。`trace_fraction` 从曲柄销 (0) 到活动铰点 (1)。视频用红线标出轨迹。可复用上方的 `gear_stages`，或将 `video` 和 `export_csv` 都设为 false，仅获取摘要。

The CSV records time, crank angle, both moving joints, the tracked point, output angle from +X (−180° to 180°) and the smaller angle between coupler and output lines. The reported minimum covers sampled times only. Full rotation requires the crank pin distance to the fixed output pivot to stay strictly between the difference and sum of the other two moving link lengths. Tangent and unreachable layouts are rejected before export. The planar model omits link collisions and loads.

#### 行星齿轮动画 · Planetary motion

> 让太阳轮以每分钟 21 转驱动三个行星轮，固定内齿圈，导出 4 秒 MP4，并列出发生齿形干涉的帧。

Update MCP dependencies with `.venv/bin/python -m pip install -r tools/requirements-mcp.txt` and restart the server. Call `sculta_planetary_motion` with

```json
{"module":1,"width":6,"sun_teeth":24,"planet_teeth":18,"planets":3,"rpm":21,"seconds":4,"fps":24}
```

The 960 × 540 MP4 shows the carrier orbit at 6 rpm and each planet spinning at −14 rpm in the fixed frame. Negative input reverses motion. Try `phase_error_deg: 10` to offset all planets by half a tooth in this example.

每帧检查各行星轮与太阳轮、内齿圈的重叠。返回视频路径、从 0 开始的干涉帧编号和单对齿轮最大重叠体积。帧间干涉可能漏检。提高帧率或降低转速可增加每转采样数。

`interference_frames` flags sampled overlap areas above 10⁻⁶ × module². `peak_pair_volume` is the largest sampled pair area times face width, in cubic model units. This is a kinematic preview with simplified roots. It excludes loads, deformation and between-frame checks.

##### 干涉报告 · Pair diagnostics

只检查齿轮时，向 `sculta_planetary_motion` 发送以下参数。关闭视频可跳过绘图和编码。这里故意将行星轮偏转 10°，方便复现错齿。

```json
{"module":1,"width":6,"rpm":21,"seconds":4,"fps":24,"phase_error_deg":10,"export_csv":true,"video":false}
```

`worst_interference` identifies the largest overlap above the threshold by frame, time in seconds, planet name and mating gear. It is null when no sample crosses the threshold. The CSV at `csv_path` lists every sampled pair, including zero overlap. This example produces 576 rows plus a header. Filter `interference` to 1 to locate affected pairs. Set `video` to true for a matching MP4. Both file paths are null when both exports are disabled.

同一帧内，啮合相位相同的行星轮共用一组重叠面积，避免在阈值附近出现相互矛盾的判断。CSV 仍逐轮列出结果。上例中三个行星轮的啮合相位相同，若最大重叠体积并列，报告选取 CSV 中最先出现的记录。

Planets at the same tooth phase share one overlap calculation per mate per frame. A stage with N equally spaced planets and S sun teeth has `N / gcd(S, N)` distinct phases. Ties for the largest overlap go to the first pair in CSV order.

Run `python3 tests/bench_planetary.py` with the MCP dependencies installed to time four 12-frame scans with CSV enabled and video disabled. Add `--baseline /path/to/previous/tools/sculta_mcp.py` to alternate between versions and compare pair order, flags and volumes. The benchmark reports the median of five calls after warm-up, including MCP communication and CSV output.

#### 装配、干涉检测与零件清单 · Static assemblies

> 将底座与两个端盖装配，端盖分别贴合上下表面。检查是否互相穿透，导出装配 OBJ、爆炸图和 BOM。

Call `sculta_assemble` with closed model basenames from the output folder. Replace the example names with your saved files.

```json
{
  "parts": [
    {"name":"base","filename":"housing.obj"},
    {"name":"top","filename":"cap.stl","mate_to":"base","placement":"+z"},
    {"name":"bottom","filename":"cap.stl","mate_to":"base","placement":"-z","rotate_deg":[180,0,0]}
  ],
  "explode_axis":"z",
  "explode_gap":5,
  "contact_tolerance":0.001
}
```

- Each instance needs a unique ASCII identifier. Rotate about the origin in XYZ degrees. With `mate_to`, align bounding-box centers or place outside an earlier part’s ±X, ±Y or ±Z bounding face. Apply `offset` in world coordinates last. These are static placements, not joint constraints.
- Parts modeled far from the origin use local coordinates during rotation and mating to preserve small offsets. The reported `translation` is relative to the original mesh and equals `offset` when `mate_to` is absent. If a mate’s translation is too large to represent a small offset, use the assembled OBJ and `bounds` to check the final position. Keep the assembly near the origin for fine clearances.
- Pair checks use the assembled positions. Positive intersection volume reports `interference`. Touching or a gap within tolerance reports `contact`. Other pairs report `separate`. Always choose a tolerance appropriate for the mesh resolution and model units.
- The OBJ keeps named objects in place. The CSV groups identical source filenames. Only the four-view PNG moves parts apart, ordered by center along the explosion axis. The response includes per-instance translations, preview shifts, pair classifications, overlap volumes and all three paths.
- Limits: 2–16 instances, 100,000 triangles including repeats. Inputs stay unchanged. Interference volumes are mesh estimates, not manufacturing clearance guarantees.

#### 装配运动干涉 · Assembly motion

用 `sculta_assembly_motion` 检查一个运动零件与所有固定件的干涉。下面让边长 2、以原点为中心的立方体沿 X 轴穿过另一个相同的立方体。把文件名换成输出目录中自己的模型名。

```json
{
  "parts": [
    {"name":"slide","filename":"cube.obj","offset":[-4,0,0]},
    {"name":"stop","filename":"cube.obj"}
  ],
  "moving":"slide",
  "travel":[8,0,0],
  "samples":9
}
```

两个端点都分离。按 0 起算，第 2、6 个采样位置接触，编号 3–5 干涉，编号 4 的重叠体积最大，为 8 立方单位。CSV 记录每对零件每次采样的状态和体积。若有干涉，PNG 在 XY、XZ、YZ 三个平面用红色标出最大干涉对应的实际交集。采样之间的短暂碰撞可能漏检，请按最小特征尺寸和运动速度增加采样数。

采样时，程序用采样编号计算转角和行程，在局部坐标中旋转零件，以保留远处支点造成的微小位移。输入网格和最终世界坐标仍受双精度限制。检查精细间隙时，尽量让接触区域靠近原点。

After static placement, only `moving` moves. At fraction t, rotate it by
t × `rotation_deg` in XYZ order around world point `pivot`, then translate by
t × `travel`. All three vectors default to zero. Mates do not follow the moving part.
The CSV includes both endpoints and distinguishes contact from positive volume.
`first_interference` and `worst_interference` refer to sampled poses, with ties
resolved in input order. The latter includes world-space intersection bounds.
Both are null and no PNG is written when no sampled pair overlaps. This is
discrete sampling and cannot certify a collision-free path.

The sampler derives angles and travel from the sample index and rotates the
mesh in local coordinates to preserve small displacements around distant
pivots. Input vertices and final world coordinates still use double precision.
Keep the contact region near the origin when checking fine clearances.

Use 2–301 samples (default 31). Static assembly limits apply. The sum of both
triangle counts over tested pairs times the sample count may not exceed 5 million.

#### 截面测量与矢量导出 · Cross sections

> 用 sculta_section 在管件 Z=0 处切片，测量扣除内孔后的净面积和内外轮廓总长，导出 DXF。

```json
{"filename":"pipe-example.stl","axis":"z","offset":0,"format":"dxf"}
```

Choose a closed OBJ or binary STL in the output folder. The plane uses an **absolute coordinate** strictly inside the object's range. X, Y and Z cuts return YZ, ZX and XY coordinates respectively. For a centered 40 × 24 × 12 box, Z=0 yields a 40 × 24 rectangle, area 960 and perimeter 128.

若首次切片可能漏掉远处零件的轮廓，工具会沿截面内的空隙分组，在各组附近重新切片，再将轮廓还原到模型坐标。内腔与外壳一起计算。例如，平行于底面切过两个分开的、轴对齐的立方体中心，边长分别为 8 和 2 时，净面积为 68，轮廓总长为 40，整体尺寸包含两者之间的间隔。

- If a slice may be missing contours, Sculta retries in local groups separated by gaps along either drawing axis. Cavities stay with their enclosing shells. SVG and DXF retain the original model coordinates.
- SVG (default) uses even-odd fill to display cavities. DXF writes closed R12 polylines in model coordinates. Set the matching units when importing into CAD.
- `area` excludes holes. `perimeter` adds every boundary. `dimensions_uv` spans all contours. Curved surfaces follow the mesh facets. No kerf compensation is applied.
- Export stops if rounding to model coordinates merges adjacent corners, folds a corner significantly, reverses a contour or changes its area by more than 0.1%. Each hole is checked separately. Move the model closer to the origin and adjust the slice offset accordingly.
- The tool saves a new file without changing the solid. Pick another offset if the plane falls in a gap or coincides with a face.

#### 修复、减面与四视图 · Repair, simplification and previews

> 检查输出目录中的 part.obj。修正重复面和法线，保留设计开口。对闭合模型尝试减到 1500 个三角面，体积变化控制在 2% 内。对结果重新检查尺寸，返回正视、右视、俯视和轴测图。

Update dependencies with `.venv/bin/python -m pip install -r tools/requirements-mcp.txt` and restart the MCP client. Use only basenames in the configured output directory. OBJ inputs and repair inputs are limited to 16 MiB. Rendering, inspection and simplification also accept binary STL up to 500,000 triangles (25,000,084 bytes). Each successful operation saves a new file.

| Tool | Example arguments | Behavior |
| --- | --- | --- |
| `sculta_repair` | `{"filename":"part.obj","fill_small_holes":false}` | Weld identical coordinates, remove duplicate and zero-area triangles and fix winding on a single shell. Up to 100k triangles. Open meshes fail unless explicitly patched. |
| `sculta_simplify` | `{"filename":"part.obj","target_triangles":1500,"max_volume_change":0.02}` | Quadric reduction for closed solids up to 500k triangles. Returns actual count and relative volume change. Rejects changes in the list of shell genera. |
| `sculta_render` | `{"filename":"part.obj","view_size":384}` | Full-resolution CPU depth-buffer preview for up to 500k triangles. Each view is 128–768 pixels. Returns a PNG image and its local path. |

Repair and reduction accept `"format":"stl"` or default to OBJ. Enable `fill_small_holes` only for unintended triangular or quadrilateral openings. Simplification normalizes the scale of the referenced geometry internally and restores the original units and position before checking and saving the result. The triangle target is approximate. Recheck dimensions with `sculta_inspect` since a volume tolerance does not bound local surface error. The image helps a vision-capable client review geometry. It contains no textures.

#### 一次返回四视图和检测结果 · Preview and inspect together

> 用 sculta_render 检查 part.stl，预期尺寸为 40 × 24 × 12，公差 0.01。展示四视图，分别说明尺寸是否达标、网格是否闭合。

```json
{"filename":"part.stl","view_size":384,"expected_xyz":[40,24,12],"tolerance":0.01}
```

Providing `expected_xyz` or setting `inspect` to true adds a structured inspection report and a text copy after the PNG. The original mesh is read once and rendered without decimation. An open surface can still be previewed with a null volume.

Each view skips faces that project to a line or point. For long, thin diagonal faces the renderer follows the slope row by row to skip empty space. If the scan still exceeds 80 million candidate pixels in one view, reduce `view_size` or simplify a copy.

Run `python3 tests/preview_bench.py` to measure median render time and peak traced allocations for grids of 45,000 and 500,000 triangles and two rotated boxes with vertical and slanted walls. Add `--baseline ../previous/tools/mesh_ops.py` to compare against another checkout and verify byte-for-byte identical PNGs. The benchmark excludes model loading and MCP overhead.

#### 模型检测与尺寸验收 · Mesh inspection

> 请生成 40 × 24 × 12 的盒体，导出 STL。取返回路径中的文件名，用 sculta_inspect 按 0.01 的绝对公差检查尺寸，报告面积、体积和是否有开口。

Call `sculta_inspect` with a basename in the configured output directory. For example, replace the filename below with the one returned by a generation tool.

```json
{"filename":"box-example.stl","expected_xyz":[40,24,12],"tolerance":0.01}
```

The box has surface area **3456** square units and volume **11520** cubic units. Check `solid_check_passed` and `dimensions_match` separately. Bounds use referenced vertices and deviations are measured minus expected. Omit `expected_xyz` to skip the dimension comparison. Measurements describe the tessellated mesh.

The inspector reports open edges, edges shared by more than two triangles, inconsistent winding and zero-area triangles. A failed solid check returns null volume. OBJ connectivity uses vertex indices and binary STL uses exact coordinate matches. These checks do not certify printability or rule out self-intersections. Read-only, up to 500,000 triangles. OBJ up to 16 MiB or binary STL up to 25,000,084 bytes.

重复检查 · 在同一个 MCP 服务中调整尺寸或公差时，`sculta_inspect` 复用之前的几何检查结果。服务每次按文件格式和内容摘要匹配，文件内容变化后会重新检查。进程只保留最近使用的 64 份报告，不保存模型数据。

Repeat inspections · Each call validates the file and hashes the bytes it reads. A 64-entry LRU stores geometry reports by format and SHA-256 digest. Filenames, expected dimensions and tolerances are applied per request. After building the CLI and installing MCP dependencies, run `python3 tests/bench_reinspect.py` to time one initial call and six tolerance changes over MCP stdio. Add `--baseline /path/to/previous/tools/sculta_mcp.py` to compare both servers on the same 262,144-triangle OBJ and check that all seven reports agree.

大模型检查压测（Linux） · After building the CLI and installing MCP dependencies, run `python3 tests/bench_inspect.py --parallel`. Each worker checks a 262,144-triangle torus. The script reports three fresh-process runs per format (inspection milliseconds excluding imports, peak process RSS in MiB, volume), then checks four concurrent processes. Omit `--parallel` on memory-limited hosts. Existing per-file limits still apply.

**网格修复基准 · Mesh repair benchmark**

安装 MCP 依赖后，运行 `python3 tests/bench_repair.py` 测量网格修复开销。每组输入共 10 万个三角面，包含重复面和退化面。脚本分别测试共享顶点、各面独立使用顶点和大量顶点未被引用的情况，还会在共享顶点的球体上翻转一个面或三分之一的面，测量朝向修复耗时。加上 `--baseline /path/to/previous/tools/mesh_ops.py` 可对比两版，并逐字节核对修复后的顶点和三角形索引。

With the MCP dependencies installed, run `python3 tests/bench_repair.py` to measure repair of the same 100,000 triangles with shared vertices, split corners and unused vertices. Two additional cases reverse one face or a third of the sphere's faces to exercise winding repair. The script reports the median of five warm runs without file I/O and measures peak allocations separately with `tracemalloc`. Add `--baseline /path/to/previous/tools/mesh_ops.py` to compare versions. Each result must match the clean sphere's sorted vertices and remapped faces byte for byte.

**OBJ 读写基准 · OBJ import and export benchmarks**

运行 `make` 并安装 MCP 依赖后，用 `python3 tests/bench_obj_import.py` 测量四种 OBJ 的读取耗时，包括三角面球体、分组四边面圆环、带纹理和法线索引的球体，以及使用负数相对索引的球体。加上 `--baseline /path/to/previous/tools/sculta_mcp.py` 可让两版读取相同的文件，逐字节核对顶点坐标和三角形索引。

After building the CLI and installing the MCP dependencies, run `python3 tests/bench_obj_import.py` to time OBJ parsing for a triangle sphere, a torus with grouped quads and two more spheres using texture and normal indices or negative relative indices. It reports the median of five warm runs without disk I/O and measures peak allocations separately with `tracemalloc`. Add `--baseline /path/to/previous/tools/sculta_mcp.py` to compare both readers on the same files and check the resulting vertex and triangle arrays byte for byte.

安装 MCP 依赖后，运行 `python3 tests/bench_obj.py` 测量单件网格和双零件装配的 OBJ 编码。加上 `--baseline /path/to/previous/tools/sculta_mcp.py`，即可与旧版对比耗时和峰值分配，并逐字节核对两份 OBJ。装配计时包含爆炸图所需数组的准备，均不含绘图和写盘。

Run `python3 tests/bench_obj.py` with the MCP dependencies installed. Each fixture runs once to warm up, then reports the median of five timings. A separate run measures peak allocations with `tracemalloc`. Assembly export includes preparing the exploded view arrays. Timings exclude rendering and file I/O. Add `--baseline /path/to/previous/tools/sculta_mcp.py` to compare checkouts and verify byte-identical OBJ output for both fixtures.

**STL 读写基准 · STL import and export benchmark**

二进制 STL 导入按文件中的首次出现顺序编号顶点。三个坐标必须完全相同才会合并，正零和负零视为相同。使用 `--shuffle-faces` 可按固定种子打乱三角面顺序，测试相邻面分散在文件各处的情况。

安装 MCP 依赖后，运行 `python3 tests/bench_stl.py` 测量 12.5 万个三角面的二进制 STL 导出和导入。加上 `--grid-size 500` 可测 50 万个三角面。导出总耗时已包含单独列出的 float32 顶点精度检查。各阶段预热后取 5 次耗时的中位数，另用 `tracemalloc` 测量峰值分配。加上 `--baseline /path/to/previous/tools/sculta_mcp.py` 可逐字节核对两版的 STL 文件、读回的顶点和三角形索引。

Binary STL import numbers vertices in order of first appearance. It merges only exact coordinate triples, treating positive and negative zero as equal. Add `--shuffle-faces` to scatter neighboring triangles throughout the file using a fixed seed.

With the MCP dependencies installed, run `python3 tests/bench_stl.py` for a 125,000-triangle grid or add `--grid-size 500` for 500,000 triangles. The script measures binary STL export, the float32 vertex check included in that export, and import with vertex welding. Each timing is the median of five warm runs, excluding module loading and disk I/O. Separate runs measure peak allocations with `tracemalloc`. Add `--baseline /path/to/previous/tools/sculta_mcp.py` to compare the STL bytes and the decoded vertex and triangle arrays with a previous checkout.

**3MF 读写基准 · 3MF import and export benchmark**

安装 MCP 依赖后，运行 `python3 tests/bench_3mf.py`，分别测量 98,568 个三角面的球体导出和导入 3MF 的耗时及峰值分配。加上 `--baseline /path/to/previous/tools/three_mf.py` 可对比旧版，两版读取同一个压缩包。脚本核对单位、包内文件名，逐字节比较解压后的内容、读回的顶点和三角形索引。计时不含网格生成、结果校验和磁盘读写。

Run `python3 tests/bench_3mf.py` with the MCP dependencies installed to measure 3MF export and import for a 98,568-triangle sphere. Each direction reports the median of five runs after warm-up and measures peak allocations separately with `tracemalloc`. Add `--baseline /path/to/previous/tools/three_mf.py` to compare versions. Both read the same archive. The script checks part names and units and compares uncompressed contents, vertices and triangle indices byte for byte. Timings exclude mesh generation, validation and disk I/O.

#### 组合建模与编辑 · AI solid editing

更新依赖后重启 MCP 服务。示例提示词「制作外径 80、厚 8 的法兰，凸台直径 36、高出 11，中心通孔直径 16，在直径 60 的分度圆上均布六个直径 6 的通孔，保存 STL。」

Call `sculta_compose` with these arguments. Sculta generates the primitives and Manifold performs mesh Booleans in Python.

```json
{
  "format": "stl",
  "steps": [
    {"op":"base","shape":"cylinder","dimensions":[40,8]},
    {"op":"union","shape":"cylinder","dimensions":[18,12],"translate":[0,0,9]},
    {"op":"difference","shape":"cylinder","dimensions":[8,24],"translate":[0,0,5]},
    {"op":"difference","shape":"cylinder","dimensions":[3,12],"translate":[30,0,0],"copies":6}
  ]
}
```

编辑已有模型时，把封闭、朝外、无自交的 OBJ（三角面或凸四边形）或二进制 STL 放在专用输出目录，首步使用文件名。新结果另存，材质和参数历史不会保留。以下示例截取 Z 在 −3 到 3 之间的部分（XY 限于 100 × 100）。

```json
{"steps":[
  {"op":"base","shape":"model","filename":"flange.stl"},
  {"op":"intersection","shape":"box","dimensions":[100,100,6]}
]}
```

Use a dedicated output directory containing only models the client may read. Replace flange.stl with the actual basename. Inputs must be closed, consistently outward, non-self-intersecting solids (OBJ triangles/convex quads or binary STL, ≤16 MiB). No repair or self-intersection check. Each operand is scaled, rotated in degrees around XYZ, translated, then optionally repeated around world Z. Copies form a union before the step. Up to 64 steps, 128 instances and 500,000 triangles per operand/result.

For imported models far from the origin, Sculta scales and rotates the local shape separately from its world position. This preserves small features when a translation brings the model back near the origin. Detail already lost in the source file cannot be recovered.

Output is a new mesh without materials or feature history. The reported volume uses the saved coordinates, including float32 rounding for STL. MCP rejects STL exports if rounding merges vertices, collapses a triangle or turns a face normal by 90° or more. Move the model closer to the origin or export OBJ.

STL 体积按单精度舍入后的坐标计算。如果舍入导致顶点重合、三角形退化或法向偏转至少 90°，MCP 会拒绝导出 STL。请将模型移近原点，或使用 OBJ 保留坐标精度。

#### 雕刻与机械加工 · Engraving and machining

更新依赖并重启 MCP。让 AI 调用 `sculta_compose`，在 80 × 40 × 6 的铭牌上刻字、刻折线并加工四个沉孔。以下尺寸使用同一单位。

```json
{
  "format":"stl",
  "steps":[
    {"op":"base","shape":"box","dimensions":[80,40,6]},
    {"op":"difference","shape":"text","text":"SCULTA 08","dimensions":[7,0.8],"translate":[0,6,3]},
    {"op":"difference","shape":"stroke","dimensions":[0.8],"path":[[-24,0,3],[0,-3,3],[24,0,3]],"segments":32},
    {"op":"difference","shape":"counterbore","dimensions":[2,8,4,2],"translate":[-30,-11,3],"copies":4,"pitch":[20,0,0]}
  ]
}
```

For imported models use a model base and place the tool on the actual surface. Local −Z cuts inward with `difference`. Use `union` on text or outlines for +Z relief. Rotate the tool to work on a side face. Text and outlines are planar by default. Use wrap_radius for cylindrical stock. Paths specify ball centers, so a center on the surface cuts one radius deep. Use multiples of four for slot and stroke segments.

| shape | dimensions | 说明 · Placement |
|---|---|---|
| text | height, depth | `text` 居中单行，最多 64 字符 · centered by ink bounds |
| outline | depth | `contours` 多个 XY 点环，奇偶填充 · closed XY rings with holes |
| stroke | radius | `path` 球心 XYZ 折线，最多 128 点 · subtract grooves or add beads |
| hole | radius, depth | 直孔 · blind or through |
| counterbore | radius, total depth, outer radius, recess depth | 圆柱沉孔 · flat recess |
| countersink | radius, total depth, outer radius, recess depth | 锥形沉头孔 · tapered recess |
| slot | overall length, width, depth | X 向圆端槽 · centered along X |

`pitch` 指定每次复制的世界坐标增量，省略时使用环形阵列。中文字体推荐 Noto Sans CJK。缺字会报错。文字外形取决于本机字体。设置 `pitch` 时至少使用两个副本。
Use an installed font covering the whole line. Linear copies advance in world XYZ by `pitch`. The server checks the combined feature for a volume change and rejects fully detached relief. Check individual copies and letter placement before fabrication.

#### 参数化重建 · Parametric designs

升级依赖并重启服务。把下列参数传给 `sculta_parametric`，生成圆角铭牌。修改厚度时，孔深、孔口和字面位置一起更新。每次返回新的模型路径和 `recipe` 文件名。

```json
{
  "design": {
    "steps": [
      {"op":"base","shape":"round_box","dimensions":[60,40,6,1]},
      {"op":"difference","shape":"hole","dimensions":[2,7],"translate":[-20,0,3]},
      {"op":"difference","shape":"text","text":"A08","dimensions":[6,0.6],"translate":[0,0,3]}
    ],
    "values":{"thickness":6},
    "bindings":[
      {"step":0,"field":"dimensions","index":2,"parameter":"thickness"},
      {"step":1,"field":"dimensions","index":1,"parameter":"thickness","offset":1},
      {"step":1,"field":"translate","index":2,"parameter":"thickness","factor":0.5},
      {"step":2,"field":"translate","index":2,"parameter":"thickness","factor":0.5}
    ]
  }
}
```

Call again with `{"design":"design-EXAMPLE.json","changes":{"thickness":10},"format":"stl"}`, substituting the returned basename. Targets use zero-based step and component indices. Each value equals `factor × parameter + offset` (defaults 1 and 0). Bind dimensions, translate, rotate_deg, scale, pitch or wrap_radius. Recipes store references to inputs, so retain the source meshes, images and fonts. Bindings must be explicit. Imported meshes have no inferred feature history.

绑定公式按解析后各数值的十进制表示计算，在乘法和加法都完成后才将结果转回浮点数。例如，圆锥顶面半径设为 `0.1 × 3 − 0.3` 时得到零，生成尖顶。非零半径仍须大于 `1e-9`。

Bindings use the decimal representations of the parsed numbers and round to a float only after the addition. For example, a cone's top radius of `0.1 × 3 − 0.3` gives exactly zero and produces a point. Nonzero cone radii must still exceed `1e-9`.

| sculta_compose | 参数与限制 · Parameters and limits |
|---|---|
| `round_box`, `chamfer_box` | 全边圆角或倒角毛坯 · [width, depth, height, edge], edge below half the smallest side. Rounded stock uses multiples of four segments. |
| `heightmap` | 图片浮雕 · [width, height, backing, relief], plus filename in the output directory. PNG/JPEG ≤16 MiB and ≤16 MP. Black or fully transparent pixels give backing only, opaque white gives full relief. PNG palettes and transparent colors are resolved before resizing. For 16-bit grayscale PNGs, height above the backing is `relief × gray / 65535`. XY centered, bottom at Z=0. Long side sampled at up to segments pixels (default 64, max 256). |
| `wrap_radius` | 圆柱刻字或图案 · Set on text/outline to match a Z-axis cylinder centered at the origin. Local X follows the circumference from −Y, local Y becomes Z. Use matching segment counts. Rotate around Z to reposition. Designs must stay within the seam and mesh budget. |

Example cylinder engraving with `sculta_compose`:

```json
{"steps":[
  {"op":"base","shape":"cylinder","dimensions":[20,16]},
  {"op":"difference","shape":"text","text":"A8","dimensions":[5,1],"wrap_radius":20}
]}
```

### 动画导演台 · Sculta Director

[下载离线 Studio](https://github.com/ShuaixinHuang/sculta-rattle/raw/refs/heads/main/downloads/Sculta-Studio.zip)，解压后打开 `index.html`。选中 **Bastion**，点击 **进入导演台 → 播放**，即可预览六秒环绕镜头。也可以先导入自己的模型，再点击 **导演台**。

![Sculta Director with an orbit track on the Bastion model](showcase/director.png)

1. **构图**　选横屏 16:9、竖屏 9:16 或方形 1:1。拖动旋转，按住 Shift 拖动平移，滚轮缩放。
2. **排镜头**　拖动时间轴，调整构图，点击 **＋ 关键帧** 或 **更新关键帧**。点击菱形可跳转。选择匀速、缓入缓出或硬切。应用运镜会从当前视角重建整段轨道，可撤销。
3. **定格与回放**　调整构图后选择 1、2 或 3 秒，点击 **插入定格**。后续关键帧自动顺延，金色条纹标出定格区间。总时长不能超过 60 秒。选 **推近特写 → 应用运镜** 可在原时长内完成推近、停留和拉回。点击 **从头** 重新预览。按 Ctrl/⌘ + Z 撤销，按 Ctrl/⌘ + Shift + Z 重做。
4. **保存与载入**　返回工作台或更换模型前，先保存 `.camera.json`。文件只含相机轨道和画幅。打开模型后，拖入镜头文件或点击 **载入镜头**。载入失败会保留原模型和轨道，成功载入的镜头可撤销。成功更换模型会重置轨道和编辑历史。
5. **录制**　录制 WebM 时请保持页面可见，实际帧率取决于设备性能。

Open the extracted Studio, select a model and click **Open Director**. For an imported mesh use **导演台** in the viewer. Scrub the 30 fps timeline, adjust the view, then add or update a key. Choose a 1–60 second duration and linear, eased or hard-cut transitions. Presets include orbit, push, pull, rise and close-up. **插入定格** inserts a 1, 2 or 3 second hold at the current framing and shifts later keys. **推近特写** fits a push, hold and pullback within the existing duration. Restart with **从头**. Use Ctrl/Cmd + Z to undo or Ctrl/Cmd + Shift + Z to redo.

Save the camera JSON before changing models or returning to Studio. Drop a camera JSON onto the viewer with a model open to load the track. Failed imports leave the current mesh and camera edits intact. Replacing a mesh successfully resets the camera history.

WebM recording runs in real time in browsers with WebGL 2, canvas capture and WebM MediaRecorder support. Output is 1280×720, 720×1280 or 960×960. Camera tracks animate the orthographic view of a static mesh. Mesh exports retain the original coordinates.

### 大模型导入 · Large mesh viewer

下载下方 Studio 压缩包，解压并打开 `index.html`，点击「导入大模型」。拖入 OBJ、二进制 STL、ASCII 或二进制 PLY、OFF、GLB 或内嵌式 glTF，用双指缩放和平移，或按住 Shift 拖动平移。可切换正视、俯视、右视和轴测视角，保存透明背景 PNG，或从格式菜单选择上述六种格式之一，按原坐标导出。所有处理均在本机完成。

Open `index.html` from the extracted ZIP and choose **Open OBJ / STL / PLY / OFF / GLB / glTF**. Drag to orbit, pinch to zoom, and use two fingers or Shift-drag to pan. Choose a standard view, save a transparent PNG or choose OBJ, binary STL, ASCII or binary PLY, OFF, GLB or glTF from the export menu. All six formats support import and export in this viewer.

自动取景会将远离原点的模型居中，导出坐标不受取景影响。查看器用 float32 保存顶点。如果相邻顶点在导入时舍入到同一位置，请先在源文件中将模型移近原点。

The viewer centers distant models without shifting exported coordinates. It stores positions as float32. If nearby vertices round to the same position on import, move the model closer to the origin in the source file.

- **GLB / glTF 2.0** 支持静态三角形列表、三角带和三角扇，可带索引，支持节点变换和镜像。外部 BIN 请先打包为 GLB。大文件建议使用 GLB。导出时展开为独立三角形，仅保留几何，坐标数值不变，glTF 查看器按米解释。
- Use self-contained GLB or glTF with base64 buffers, float32 POSITION and optional unsigned indices. The viewer expands triangle lists, strips and fans into independent triangles in the default scene’s world coordinates. No external loading, compression, sparse accessors, skins, morphs or animation. Materials and textures are discarded. These imports read the whole file in memory. GLB avoids base64 overhead. Exports preserve numeric coordinates without converting units or axes (glTF uses meters and Y up).
- PLY 1.0 accepts ASCII, little-endian binary and big-endian binary with vertex records followed by faces. Scalar vertex fields may appear in any order. Faces need a single vertex index list. OFF accepts plain text XYZ vertices and count-prefixed faces. Use one record per line and convex faces. Point clouds are unsupported. PLY headers are limited to 1 MiB. Choose **PLY 二进制** for little-endian float32 vertices and int32 triangle indices or **PLY ASCII** for readable text. Both use independent vertices per triangle. 大模型可选二进制 PLY，导入自动识别字节序，导出采用小端格式。颜色和法线不会保留。
- Text exports write three vertices per triangle in source coordinates. Shared indices, colors, materials and original polygon boundaries are discarded. 文本格式导出保留三角形坐标，每个三角形独立写入三个顶点。需要共享顶点时请先焊接。

- STL export preserves triangle positions in float32 with recomputed normals. It does not repair topology or convert units. OBJ faces must reference existing vertices. Use triangles or convex polygons (fan triangulation). Materials, textures, vertex normals and ASCII STL are not loaded.
- For OBJ, STL, PLY and OFF a worker reads blocks, retains OBJ, PLY and OFF positions in typed pages and transfers batches of up to 32,768 triangles. The viewer keeps all triangles at full resolution. Allow roughly 36 MB of GPU position buffers per million triangles plus driver overhead, and 12 MB of temporary CPU positions per million OBJ vertices.
- Actual capacity depends on browser memory and GPU limits. Use the cancel button to release an unfinished import. Opening another file replaces the viewer's current mesh.

### [下载离线建模工具 · Download Sculta Studio ↓](https://github.com/ShuaixinHuang/sculta-rattle/raw/refs/heads/main/downloads/Sculta-Studio.zip)

**macOS**　Mac 用户可下载上方 ZIP，解压后用浏览器打开 `index.html`。Linux x86-64 的 Rattle 编译器包不能在 macOS 上直接运行。MCP 和 STEP 功能需另行安装，尚未在 macOS 验证。

On Mac, extract the Studio ZIP and open `index.html` in a browser. The packaged Rattle compiler targets Linux x86-64. MCP and STEP require separate installation and remain unverified on macOS.

解压后用电脑浏览器打开 **index.html**。修改长方体或棱台尺寸，拖动旋转，选择 OBJ 或 STL 下载。另有 9 个固定姿态可预览，配套材质在 `models/`。  
Extract and open **index.html** in a desktop browser. Edit a box or frustum, drag to orbit and export OBJ or binary STL. Explore nine fixed poses with companion materials in `models/`.

<a name="films"></a>

## 项目演示 · Films

<p align="center"><strong>中文</strong>　·　60 秒静音循环　·　<a href="https://raw.githubusercontent.com/ShuaixinHuang/sculta-rattle/main/showcase/promo/Sculta-Rattle-Promo-ZH.mp4">1080p 有声版 ↗</a></p>
<p align="center"><img src="showcase/promo/Sculta-Rattle-Promo-ZH.webp" alt="Sculta Rattle 中文宣传片，含模型演示与盒体性能对比" width="832"></p>

<p align="center"><strong>English</strong>　·　60 s silent loop　·　<a href="https://raw.githubusercontent.com/ShuaixinHuang/sculta-rattle/main/showcase/promo/Sculta-Rattle-Promo-EN.mp4">1080p with sound ↗</a></p>
<p align="center"><img src="showcase/promo/Sculta-Rattle-Promo-EN.webp" alt="Sculta Rattle trailer with model animations and box benchmarks" width="832"></p>

<a name="build-and-run"></a>

## 快速开始 · Quick start

**离线版 · Offline**　源码中的 `studio/index.html` 用 JavaScript 独立生成两种基础几何体。安装 Python 3 和 NumPy 后运行 `make studio`，生成含机械模型的 `build/Sculta-Studio.zip`。  
The standalone JavaScript page supports two primitives. Run `make studio` with GNU Make, Bash, Python 3 and NumPy to bundle the mechanical models. STL retains individual parts without merging overlaps. For browser tests run `python3 -m pip install playwright`, `python3 -m playwright install chromium`, then `make studio-test`.

**命令行 · CLI**

安装 GNU Make、Bash、rustc 和 Python 3 后，运行以下命令生成一个长方体和一个矩形棱台。  
With GNU Make, Bash, rustc and Python 3 installed, generate a box and a rectangular frustum.

```sh
git clone https://github.com/ShuaixinHuang/sculta-rattle.git
cd sculta-rattle
make test
build/sculta-rattle box 40 24 12 > box.obj
build/sculta-rattle frustum 40 30 16 10 20 > frustum.obj
```

| 示例 · Example | 参数顺序 · Arguments |
| --- | --- |
| [长方体 · Box](examples/box.obj) | 宽、深、高 · Width, depth, height |
| [矩形棱台 · Frustum](examples/frustum.obj) | 底宽、底深、顶宽、顶深、高 · Base width, base depth, top width, top depth, height |

<details>
<summary>坐标与输入规则 · Coordinates and dimensions</summary>

两个模型都以 Z 轴为上方，包含 8 个顶点和 6 个朝外的四边形面。导入 OBJ 时选择 Z-up。  
Both meshes contain eight vertices and six outward-facing quads. Import with Z up. Coordinates use the same units as the input.

The base lies at −height/2 and the top at +height/2. Each rectangle is centered on the Z axis. The groups are `top`, `bottom`, `front`, `back`, `left` and `right`. The CLI rejects non-finite dimensions and values at or below 1e-9 with exit code 2 and no mesh on stdout.

</details>

### 旋转体 · Solids of revolution

运行 `make`，选择下方命令并把输出重定向到 OBJ 文件。所有示例都绕 Z 轴旋转。  
Build with `make`. Save each command’s output as OBJ, for example:

```sh
build/sculta-rattle pipe 12 9 30 96 > sleeve.obj
build/sculta-rattle revolve 64 8 -12 10 0 6 12 > spool.obj
```

| CLI example | 参数 · Parameters |
| --- | --- |
| `cyl 5 10 64` | 圆柱 · radius, height, segments (3–4096). Alias: `cylinder` |
| `cone 5 0 10 64` | 圆锥或圆台 · bottom radius, top radius, height, segments (3–4096). Either end may be a point |
| `pipe 12 9 30 96` | 空心管 · outer radius, inner radius, height, segments (6–4096). Radii, wall and height must exceed 1e-6 |
| `sphere 5 64 32` | 球 · radius, longitude segments (4–4096), latitude segments (3–2048) |
| `torus 8 2 64 32` | 圆环 · major radius > minor radius, major segments (6–4096), minor segments (4–2048) |
| `revolve 64 8 -12 10 0 6 12` | 自定义轮廓 · segments (6–4096), then two or more positive radius and strictly increasing Z pairs |

### 精细建模 · Precision modeling

```sh
build/sculta-rattle cyl 10 20 @0.001 > shaft.obj
build/sculta-rattle sphere 5 @0.005 @0.005 > ball.obj
build/sculta-rattle extrude 4 0 0 3 0 3 2 0 2 > plate.obj
build/sculta-rattle sweep 0 0 3 0 3 2 0 2 -- 0 0 0 2 1 4 0 0 8 > rail.obj
```

用 `@误差` 代替分段数，按输入单位控制每个方向的圆弧弦高。超出分段上限时拒绝生成。两个方向的误差分别计算，不能当作整体曲面误差。使用 FP64 坐标，按索引分块写出 OBJ。每个模型最多允许 8,388,608 个截面采样位置（极点按整圈计）。

Use `@tolerance` in any segment slot for per-arc sagitta in model units. Each axis has its own tolerance, without a global surface error guarantee. Unattainable tolerances fail. The streaming OBJ writer budgets 8,388,608 ring samples including pole slots.

- `extrude H X Y ...` 从 Z=0 拉伸到 H。Supply a positive height and 3–4096 strictly convex XY vertices in either winding, without repeating the first point.
- `sweep X Y ... -- DX DY Z ...` 沿折线平移严格凸截面，至少两站，Z 严格递增。Use the same polygon and two or more absolute offsets at increasing Z. Sections stay parallel to XY, without rotation or path-normal alignment.

Segment counts are clamped to the listed ranges. The CLI closes both ends of an open profile and shares each pole across triangles. `make test` checks edges, Euler characteristic and signed volume. These commands run in the CLI. The offline Studio has its own JavaScript geometry.

<a name="migration"></a>

## 内置编译器 · Embedded compiler

可用 `make cli-musl` 构建并测试 Linux x86-64 静态兼容版，需要 rustup 安装 x86_64-unknown-linux-musl 目标。这个目标使用 rustc。

If Bazel cannot reach its registry, try `make compiler-pack RATTLE_LIBS=source`. This experimental mode packages the native compiler with seven standard library source trees. Each offline build recompiles those libraries. It still requires the initial Cargo bootstrap. The default pack uses precompiled Bazel libraries.

源码开发包自带 `vendor/rattle-source.pack`。解压后运行 `make compiler-source` 可离线还原固定版本的完整上游源码。首次自举仍需 Rust 工具链、Bazelisk 和依赖下载。普通 Git 检出不含大文件，默认从上游下载。

On a prepared x86-64 Linux AVX2 host, run `make compiler-pack` to build the compiler and seven libraries. The target copies library files out of Bazel, checks the standalone compiler against Sculta and runs geometry tests before creating `build/Sculta-Rattle-Compiler-linux-x86_64.tar.gz`. A failed build does not produce a new package.

将可信的编译器压缩包解压到项目根目录，运行 `make native-test`。存在 `vendor/rattle` 时优先使用内置工具链，无需 Bazel 或 rustup。显式指定 RATTLE_DIR 可改用外部工具链。

Extract a trusted binary pack into the project root. Run `make native` to compile locally, or `make native-test` with Python 3. The loader checks bundled files with sha256sum. Checksums detect corruption but do not authenticate a download. Use only trusted packages and source. Native compilation remains experimental and uses `--unproved`.

## 渐进迁移 · Migration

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

| 构建路径 · Build path | 命令 · Command | 源码 · Source |
| --- | --- | --- |
| 默认 · rustc | `make test` | 移除首行 · Strip the dialect line |
| 实验性 · Rattle | `make native-check` | 保留原文 · Read `src/main.rt` directly |
| 可选 · Rattle ARM64 | `make native-arm64` | 使用本地 SDK · Read `src/main.rt` with a local SDK |

<details>
<summary>在 ARM64 上构建命令行 · Optional ARM64 CLI</summary>

在 ARM64 Linux 或 Android 终端，把可信的 [Rattle ARM64 SDK](https://github.com/mengyun250-max/rattle-arm64#下载-0200) 解压到允许执行程序的目录。0.20.0 是独立移植的 SDK 版本。此目标直接编译当前检出的源码，保留现有 Rust 和 x86-64 构建流程。

On ARM64 Linux or Android, extract a trusted SDK for your host into an executable directory. This optional target uses the independent ARM64 port (tested with SDK 0.20.0), Bash, Make and GNU coreutils. It checks the local SDK manifest and runs offline. As with `make native`, `--unproved` requires trusted inputs. The resulting command is an AArch64 ELF executable.

```sh
export RATTLE_ARM64_SDK=/path/to/extracted-sdk
make native-arm64
./build/sculta-rattle-arm64 torus 8 2 64 32 > ring.obj
make native-arm64-check  # optional comparison with rustc, also needs Python 3
```

</details>

<details>
<summary>原生构建与输出对比 · Native build and output comparison</summary>

The source uses [Rattle's Rust dialect](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/tests/first_programs). The optional bootstrap follows the [upstream build](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/README.md#building-from-source).

首次运行需 x86-64 Linux、AVX2、网络、Git、GCC、rustup/Cargo、Bazelisk（命令名 bazel）、flock、Bash 4.4+、GNU coreutils 8.31+ 和 Python 3。上游估计 12 核、32 GiB 内存下首次自举约 4–6 小时，预留至少 10 GB 磁盘空间。默认 make test 不下载编译器。

On x86-64 Linux with AVX2, install Git, GCC, rustup/Cargo, Bazelisk as bazel, flock, Bash 4.4+, GNU coreutils 8.31+ and Python 3. Allow 32 GiB RAM, 10 GB of disk and network access. Bootstrap may take 4–6 hours on 12 cores.

```sh
make compiler-doctor  # host checks only
make native-check     # bootstrap if needed, build both CLIs, test and compare outputs
```

可单独执行 make compiler-source 下载固定版本，或 make compiler 构建编译器。已有编译器时可指定 RATTLE_DIR。仅使用可信源码和本地编译器。

### 断点续编 · Resumable bootstrap

```sh
make compiler RATTLE_RESUME=1 RATTLE_JOBS=2 RATTLE_JOB_GIB=4
make compiler-pack RATTLE_RESUME=1 RATTLE_LIBS=source
```

中断后用相同参数重试。续编模式在独立的本地缓存中自动备份阶段 0–4 的关键产物，恢复前校验 SHA-256。阶段 1 每 30 秒报告已完成的 MIR、依赖分析和代码生成批次。最后仍会逐字节比对阶段 4 和 5。

Repeat the same command after interruption. Keep `RATTLE_RESUME=1` for subsequent builds to select the same trusted local cache (`<revision>-resume-v1`). Stages 0–4 save checksummed outputs under `rattle/.sculta-checkpoints-v1`. Stage 1 reuses completed AnTT evaluations and reports counts every 30 seconds. Input or worker count changes invalidate backend batches. An interrupted later stage restarts from the previous checkpoint. Stages 4 and 5 must match before installation.

`RATTLE_JOBS` caps Cargo and AnTT concurrency (default CPU count). Available memory also limits concurrency, with at least one worker. `RATTLE_JOB_GIB` sets the initial AnTT worker budget (default 4 GiB). Retries can use more memory. These settings do not cap the entire build. If verification fails, use a fresh `RATTLE_CACHE` and retain the old directory for inspection.

The compiler cache defaults to `$XDG_CACHE_HOME/sculta-rattle` or `~/.cache/sculta-rattle`, outside make clean. Set RATTLE_CACHE to relocate it. RATTLE_SOURCE selects a trusted Git mirror or local repository containing the pinned revision. Cargo and Bazel may still need network access. To use a prebuilt upstream workspace without bootstrapping:

```sh
make native-test RATTLE_DIR=/absolute/path/to/rattle/rattle
build/sculta-rattle-native box 12 8 4 > part.obj
```

The native target uses `--unproved`. Version 0.1.0 was tested with rustc 1.88.0. Native Rattle compilation and formal proofs remain open.

Once both builds pass their suites, compare identical CLI workloads.

```sh
make test
make native-test RATTLE_DIR=/absolute/path/to/rattle/rattle
python3 tests/compare_cli.py build/sculta-rattle build/sculta-rattle-native --rounds 50
```

The [comparison script](tests/compare_cli.py) checks exact stdout equality, alternates execution order and reports
median wall time including startup and stdout capture. This measures two builds
of the port, not original Sculta, compiler speed or isolated geometry throughput.
Record CPU, OS, toolchain revisions and optimization flags alongside any results.

</details>

<details>
<summary>几何测试 · Geometry tests</summary>

测试覆盖反向边配对、面朝向和有向体积，并对 50 个随机棱台核对解析体积。

The suite compares OBJ examples, checks every directed edge against its reverse, tests outward winding and integrates signed volume over triangles. Fifty seeded frusta are compared with the analytic volume from the linearly interpolated cross sections.

</details>

---

[GPL-3.0-or-later](LICENSE)　·　[来源说明 · Attribution](NOTICE.md)　·　[几何源码 · Source](src/main.rt)　·　[全部视频 · Clips](showcase/films)
