# Sculta Rattle

Generate closed, Z-up meshes from dimensions on the command line. Version 0.1.0 includes a box and a rectangular frustum. Both export Wavefront OBJ with eight vertices, six outward-facing quads and named face groups.

![Sculta Rattle in action — six articulated designs. Full 24-second silent loop.](showcase/demo.webp)

<details>
<summary>中文演示 · 24 秒</summary>

![六款机械装备中文演示](showcase/demo-zh.webp)

</details>

## Build and run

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

### Measuring the migration

[Rattle's 10x debug build and sub-100 ms incremental targets](https://github.com/anthropics/rattle)
are language goals. No speedup is claimed here. Contracts and proofs remain future work.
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
