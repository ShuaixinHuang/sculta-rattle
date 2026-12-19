# Sculta Rattle

Generate closed, Z-up meshes from dimensions on the command line. Version 0.1.0 includes a box and a rectangular frustum. Both export Wavefront OBJ with eight vertices, six outward-facing quads and named face groups.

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
