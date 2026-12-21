# SPDX-License-Identifier: GPL-3.0-or-later
# Test the portable file through Godot's runtime importer without creating an editor cache.
extends SceneTree

func _initialize() -> void:
    var args := OS.get_cmdline_user_args()
    if args.size() != 3:
        quit(2)
        return
    var doc := GLTFDocument.new()
    var state := GLTFState.new()
    var code := doc.append_from_file(args[0], state)
    if code != OK:
        push_error(error_string(code))
        quit(3)
        return
    var model := doc.generate_scene(state)
    if not model:
        quit(4)
        return
    var roots := model.find_children("*", "MeshInstance3D", true, false)
    var total := 0
    var empty := 0
    for instance in roots:
        var m: ArrayMesh = instance.mesh
        if not m:
            empty += 1
            continue
        for surface in m.get_surface_count():
            if m.surface_get_primitive_type(surface) != Mesh.PRIMITIVE_TRIANGLES:
                empty += 1
                continue
            var count: int = m.surface_get_array_index_len(surface)
            if count == 0:
                count = m.surface_get_array_len(surface)
            if count == 0 or count % 3 != 0:
                empty += 1
            total += int(count / 3.0)
    var ok := (roots.size() == int(args[1]) and total == int(args[2]) and not empty)
    print(JSON.stringify({"model": args[0].get_file(), "instances": roots.size(), "triangles": total,
        "empty": empty, "ok":ok, "godot":Engine.get_version_info().string}))
    model.free()
    quit(0 if ok else 5)
