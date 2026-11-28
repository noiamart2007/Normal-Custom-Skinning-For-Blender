bl_info = {
    "name": "Normal Custom Skinning v3",
    "description": "Zero-_target real-time custom normal skinning for Blender 5.3+ (Bone Info RELATIVE + Get Attribute Names + Repeat Zone + 8-bit/32-bit normals)",
    "author": "noiamart2007",
    "version": (3, 1, 0),
    "blender": (5, 3, 0),
    "location": "View3D > Sidebar > Normal Custom",
    "category": "Rigging",
}

import bpy

NODE_SKINNING_V3 = "Normal Custom Skinning v3"
NODE_BAKE_V3 = "Bake Normal Custom v3"
DEFAULT_ATTR_NAME = "normal_custom_attribute"
LAYOUT_VERSION = 3  # Bump when node graph or sockets change to auto-refresh in-place

# Modifiers below Normal Custom Skinning that may interfere with skinned normals
NORMAL_OVERWRITE_MODS = {'WEIGHTED_NORMAL', 'NORMAL_EDIT', 'DATA_TRANSFER'}
TOPOLOGY_CHANGE_MODS = {'SUBSURF', 'DECIMATE', 'REMESH', 'MULTIRES'}


# ---------------------------------------------------------------------------
# Blender 5.3+ Geometry Nodes Modifier Input Helper
# ---------------------------------------------------------------------------

def set_gn_input(mod, socket_name, value):
    """Set a Geometry Nodes modifier input by socket name (Blender 5.3+ API with fallback).

    Calls mod.id_data.update_tag() because mutating nested IDPropertyGroup entries in
    Blender 5.3+ does not automatically notify the depsgraph to re-evaluate the modifier.
    """
    ng = mod.node_group
    if ng is None:
        return False
    for item in ng.interface.items_tree:
        if getattr(item, "in_out", None) == 'INPUT' and item.name == socket_name:
            ident = item.identifier
            if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
                if ident in mod.properties.inputs:
                    mod.properties.inputs[ident]["value"] = value
                    mod.id_data.update_tag()
                    return True
            try:
                mod[ident] = value
                mod.id_data.update_tag()
                return True
            except TypeError:
                return False
    return False


# ---------------------------------------------------------------------------
# Procedural Node Group Builders (Zero .blend dependency, Clean Framed Layout)
# ---------------------------------------------------------------------------

def _make_frame(nodes, label, color, label_size=18):
    frame = nodes.new("NodeFrame")
    frame.label = label
    frame.label_size = label_size
    frame.use_custom_color = True
    frame.color = color
    frame.shrink = True
    frame.location = (0, 0)
    return frame


def _make_group_input(nodes, loc, visible_sockets, frame=None, label=""):
    """Create a local Group Input node showing only the sockets needed in this section."""
    gi = nodes.new("NodeGroupInput")
    gi.location = loc
    if label:
        gi.label = label
    for s in gi.outputs:
        if s.name and s.name not in visible_sockets:
            s.hide = True
    if frame is not None:
        gi.parent = frame
    return gi


def _ensure_socket(ng, name, in_out, socket_type, default_value=None):
    for item in ng.interface.items_tree:
        if getattr(item, "in_out", None) == in_out and item.name == name:
            return item
    sock = ng.interface.new_socket(name, in_out=in_out, socket_type=socket_type)
    if default_value is not None:
        sock.default_value = default_value
    return sock


def _add_decode_01_nodes(nodes, links, color_socket, unsigned_socket, base_x, base_y, frame=None):
    """Optionally decode [0, 1] unsigned normal color back to [-1, 1] via C * 2 - 1."""
    mul = nodes.new("ShaderNodeVectorMath")
    mul.location = (base_x, base_y - 110)
    mul.label = "C × 2"
    mul.operation = 'SCALE'
    mul.inputs["Scale"].default_value = 2.0

    sub = nodes.new("ShaderNodeVectorMath")
    sub.location = (base_x + 210, base_y - 110)
    sub.label = "(C × 2) - 1"
    sub.operation = 'SUBTRACT'
    sub.inputs[1].default_value = (1.0, 1.0, 1.0)

    sw = nodes.new("GeometryNodeSwitch")
    sw.location = (base_x + 420, base_y)
    sw.label = "Decode 0..1?"
    sw.input_type = 'VECTOR'

    if frame is not None:
        mul.parent = frame
        sub.parent = frame
        sw.parent = frame

    links.new(color_socket, mul.inputs[0])
    links.new(mul.outputs["Vector"], sub.inputs[0])
    links.new(unsigned_socket, sw.inputs["Switch"])
    links.new(color_socket, sw.inputs["False"])
    links.new(sub.outputs["Vector"], sw.inputs["True"])
    return sw.outputs["Output"]


def get_or_create_bake_group(name=NODE_BAKE_V3, rebuild=False):
    """Create or in-place refresh Bake Normal Custom v3 node group (for Live mode).

    Supports both:
      - 8-bit Byte Color (Unsigned 0..1 = True): encodes N * 0.5 + 0.5 (no negatives) -> BYTE_COLOR
      - 32-bit Float Color (Unsigned 0..1 = False): stores raw N in [-1, 1] -> FLOAT_COLOR
    """
    ng = bpy.data.node_groups.get(name)
    if ng is not None and not rebuild and ng.get("ncs_v3_layout", 0) >= LAYOUT_VERSION:
        return ng

    if ng is None:
        ng = bpy.data.node_groups.new(name, "GeometryNodeTree")

    _ensure_socket(ng, "Geometry", 'INPUT', 'NodeSocketGeometry')
    _ensure_socket(ng, "Normal Attribute", 'INPUT', 'NodeSocketString', DEFAULT_ATTR_NAME)
    _ensure_socket(ng, "Unsigned 0..1 (8-bit)", 'INPUT', 'NodeSocketBool', True)
    _ensure_socket(ng, "Geometry", 'OUTPUT', 'NodeSocketGeometry')

    nodes = ng.nodes
    links = ng.links
    nodes.clear()

    frame = _make_frame(nodes, "Live Rest-Normal Capture (8-bit 0..1 / 32-bit Float)", (0.16, 0.24, 0.34))

    gi = _make_group_input(
        nodes, (-560, 80), {"Geometry", "Normal Attribute", "Unsigned 0..1 (8-bit)"},
        frame=frame, label="Bake Inputs",
    )

    nrm = nodes.new("GeometryNodeInputNormal")
    nrm.location = (-340, -140)
    nrm.label = "Rest Normal"
    nrm.parent = frame

    # Encode [-1, 1] -> [0, 1] for 8-bit BYTE_COLOR (no negative values!)
    enc_mul = nodes.new("ShaderNodeVectorMath")
    enc_mul.location = (-120, -240)
    enc_mul.label = "N × 0.5"
    enc_mul.operation = 'SCALE'
    enc_mul.inputs["Scale"].default_value = 0.5
    enc_mul.parent = frame

    enc_add = nodes.new("ShaderNodeVectorMath")
    enc_add.location = (100, -240)
    enc_add.label = "N × 0.5 + 0.5"
    enc_add.operation = 'ADD'
    enc_add.inputs[1].default_value = (0.5, 0.5, 0.5)
    enc_add.parent = frame

    # Branch A: 32-bit FLOAT_COLOR (-1..1)
    store_32 = nodes.new("GeometryNodeStoreNamedAttribute")
    store_32.location = (340, 140)
    store_32.label = "Store 32-bit Float"
    store_32.data_type = 'FLOAT_COLOR'
    store_32.domain = 'CORNER'
    store_32.parent = frame

    # Branch B: 8-bit BYTE_COLOR (0..1, no negatives)
    store_8 = nodes.new("GeometryNodeStoreNamedAttribute")
    store_8.location = (340, -140)
    store_8.label = "Store 8-bit Byte (0..1)"
    store_8.data_type = 'BYTE_COLOR'
    store_8.domain = 'CORNER'
    store_8.parent = frame

    sw = nodes.new("GeometryNodeSwitch")
    sw.location = (580, 40)
    sw.label = "Select 8-bit / 32-bit"
    sw.input_type = 'GEOMETRY'
    sw.parent = frame

    go = nodes.new("NodeGroupOutput")
    go.location = (800, 40)
    go.parent = frame

    links.new(nrm.outputs["Normal"], enc_mul.inputs[0])
    links.new(enc_mul.outputs["Vector"], enc_add.inputs[0])

    links.new(gi.outputs["Geometry"], store_32.inputs["Geometry"])
    links.new(gi.outputs["Normal Attribute"], store_32.inputs["Name"])
    links.new(nrm.outputs["Normal"], store_32.inputs["Value"])

    links.new(gi.outputs["Geometry"], store_8.inputs["Geometry"])
    links.new(gi.outputs["Normal Attribute"], store_8.inputs["Name"])
    links.new(enc_add.outputs["Vector"], store_8.inputs["Value"])

    links.new(gi.outputs["Unsigned 0..1 (8-bit)"], sw.inputs["Switch"])
    links.new(store_32.outputs["Geometry"], sw.inputs["False"])
    links.new(store_8.outputs["Geometry"], sw.inputs["True"])
    links.new(sw.outputs["Output"], go.inputs["Geometry"])

    ng["ncs_v3_layout"] = LAYOUT_VERSION
    ng.use_fake_user = True
    return ng


def get_or_create_skinning_group(name=NODE_SKINNING_V3, rebuild=False):
    """Create or in-place refresh ONE shared dynamic Geometry Nodes group.

    Clean left-to-right framed layout with focused local Group Inputs (zero spaghetti,
    zero overlapping nodes). Rebuilds in-place so existing modifiers keep all inputs.

    Pipeline (Blender 5.3+):
      1. Get Attribute Names (Float, Point) -> list of Vertex Group names on this mesh.
      2. Repeat Zone over each name:
         - Read baked corner normal (optionally decode [0, 1] 8-bit -> [-1, 1]).
         - Bone Info (transform_space='RELATIVE') reads original Armature bone directly
           (NO _target rig / _target bones required!).
         - Normal Matrix = Transpose(Rest Pose * Invert(Pose)) = (Pose * Rest^-1)^-T
           -> exact for rotation, translation, uniform scale, AND non-uniform scale,
              any bone roll, any hierarchy, and FBX X=90° object rotations.
         - Guarded by (Bone Info.Exists AND Invert Matrix.Invertible) so non-bone
           attributes and collapsed zero-scale bones are skipped safely.
         - Transform -> Normalize -> Scale by Vertex Weight -> Accumulate.
      3. If WeightSum <= 0 (unweighted vertices), fall back to decoded rest normal.
      4. Set Mesh Normal (CORNER domain, Free or Tangent Space mode).
    """
    ng = bpy.data.node_groups.get(name)
    if ng is not None and not rebuild and ng.get("ncs_v3_layout", 0) >= LAYOUT_VERSION:
        return ng

    if ng is None:
        ng = bpy.data.node_groups.new(name, "GeometryNodeTree")

    # Preserve existing interface sockets when rebuilding in-place
    _ensure_socket(ng, "Geometry", 'INPUT', 'NodeSocketGeometry')
    _ensure_socket(ng, "Armature", 'INPUT', 'NodeSocketObject')
    _ensure_socket(ng, "Normal Attribute", 'INPUT', 'NodeSocketString', DEFAULT_ATTR_NAME)
    _ensure_socket(ng, "Tangent Space", 'INPUT', 'NodeSocketBool', False)
    _ensure_socket(ng, "Unsigned 0..1 (8-bit)", 'INPUT', 'NodeSocketBool', True)
    _ensure_socket(ng, "Geometry", 'OUTPUT', 'NodeSocketGeometry')

    nodes = ng.nodes
    links = ng.links
    nodes.clear()

    # Color-coded organizational frames
    f_list = _make_frame(nodes, "1. Vertex Group List (Auto-Scan)", (0.14, 0.23, 0.34))
    f_dec = _make_frame(nodes, "2A. Read & Decode Baked Normal", (0.16, 0.28, 0.32))
    f_mat = _make_frame(nodes, "2B. Normal Matrix: (Pose × Rest⁻¹)⁻ᵀ", (0.24, 0.16, 0.34))
    f_blend = _make_frame(nodes, "2C. Weight Blend & Valid-Bone Guard", (0.32, 0.22, 0.14))
    f_out = _make_frame(nodes, "3. Unweighted Fallback & Set Mesh Normal", (0.14, 0.29, 0.20))

    # ------------------------------------------------------------------
    # Section 1: Collect Float Point attribute names (= Vertex Groups)
    # ------------------------------------------------------------------
    gi_start = _make_group_input(nodes, (-1140, 80), {"Geometry"}, frame=f_list, label="Mesh Input")

    gan = nodes.new("GeometryNodeGetAttributeNames")
    gan.location = (-900, -100)
    gan.width = 180
    gan.label = "List Vertex Groups"
    gan.inputs["Filter Data Type"].default_value = True
    gan.inputs["Data Type"].default_value = 'Float'
    gan.inputs["Filter Domain"].default_value = True
    gan.inputs["Domain"].default_value = 'Point'
    gan.parent = f_list

    llen = nodes.new("GeometryNodeListLength")
    llen.location = (-660, 40)
    llen.label = "VG Count"
    llen.data_type = 'STRING'
    llen.parent = f_list

    # ------------------------------------------------------------------
    # Section 2: Repeat Zone (Per-Bone Normal Skinning)
    # ------------------------------------------------------------------
    rin = nodes.new("GeometryNodeRepeatInput")
    rin.location = (-400, 180)
    rout = nodes.new("GeometryNodeRepeatOutput")
    rout.location = (2280, 180)
    rin.pair_with_output(rout)
    rout.repeat_items.new('INT', "Index")
    rout.repeat_items.new('VECTOR', "AccumNormal")
    rout.repeat_items.new('FLOAT', "WeightSum")

    # Top lane inside Repeat Zone: Index + 1
    inc = nodes.new("ShaderNodeMath")
    inc.location = (-140, 420)
    inc.label = "Index + 1"
    inc.operation = 'ADD'
    inc.inputs[1].default_value = 1.0

    # Column A: Current VG name + local Group Input
    lget = nodes.new("GeometryNodeListGetItem")
    lget.location = (-140, -180)
    lget.label = "Current VG Name"
    lget.socket_type = 'STRING'

    gi_loop = _make_group_input(
        nodes, (-140, -400), {"Armature", "Normal Attribute", "Unsigned 0..1 (8-bit)"},
        label="Loop Inputs",
    )

    # Section 2A (top lane): Read Baked Normal + optional 8-bit [0, 1] -> [-1, 1] decode
    na_n = nodes.new("GeometryNodeInputNamedAttribute")
    na_n.location = (120, 220)
    na_n.label = "Baked Normal"
    na_n.data_type = 'FLOAT_COLOR'
    na_n.parent = f_dec

    decoded_normal_out = _add_decode_01_nodes(
        nodes, links,
        na_n.outputs["Attribute"],
        gi_loop.outputs["Unsigned 0..1 (8-bit)"],
        base_x=360, base_y=220, frame=f_dec,
    )

    # Section 2B (middle lane): Bone Info (RELATIVE) + Inverse-Transpose Matrix
    bi = nodes.new("GeometryNodeBoneInfo")
    bi.location = (120, -200)
    bi.width = 170
    bi.label = "Bone Info (RELATIVE)"
    bi.transform_space = 'RELATIVE'
    bi.parent = f_mat
    for s_name in ("Local Pose", "Transform Pose", "Rest Length", "Envelope Distance", "Radius Head", "Radius Tail"):
        if s_name in bi.outputs:
            bi.outputs[s_name].hide = True

    inv_pose = nodes.new("FunctionNodeInvertMatrix")
    inv_pose.location = (370, -200)
    inv_pose.label = "Invert Pose"
    inv_pose.parent = f_mat

    mat_mul = nodes.new("FunctionNodeMatrixMultiply")
    mat_mul.location = (590, -200)
    mat_mul.label = "Rest × Inv(Pose)"
    mat_mul.parent = f_mat

    mat_tr = nodes.new("FunctionNodeTransposeMatrix")
    mat_tr.location = (810, -200)
    mat_tr.label = "Inverse-Transpose"
    mat_tr.parent = f_mat

    # Valid bone = BoneInfo.Exists AND InvertMatrix.Invertible (protects against zero-scale bones!)
    valid_bone = nodes.new("FunctionNodeBooleanMath")
    valid_bone.location = (810, -410)
    valid_bone.label = "Exists & Invertible"
    valid_bone.operation = 'AND'
    valid_bone.parent = f_mat

    # Bottom lane: Vertex Weight lookup
    na_w = nodes.new("GeometryNodeInputNamedAttribute")
    na_w.location = (120, -560)
    na_w.label = "Vertex Weight"
    na_w.data_type = 'FLOAT'

    # Section 2C: Transform, Normalize, Weight Blend & Guard
    td = nodes.new("FunctionNodeTransformDirection")
    td.location = (1080, 20)
    td.label = "Transform Normal"
    td.parent = f_blend

    norm_bone = nodes.new("ShaderNodeVectorMath")
    norm_bone.location = (1300, 20)
    norm_bone.label = "Unit Normal"
    norm_bone.operation = 'NORMALIZE'
    norm_bone.parent = f_blend

    scale_n = nodes.new("ShaderNodeVectorMath")
    scale_n.location = (1520, 20)
    scale_n.label = "Weight × Normal"
    scale_n.operation = 'SCALE'
    scale_n.parent = f_blend

    add_n = nodes.new("ShaderNodeVectorMath")
    add_n.location = (1740, 100)
    add_n.label = "Accum Normal"
    add_n.operation = 'ADD'
    add_n.parent = f_blend

    add_w = nodes.new("ShaderNodeMath")
    add_w.location = (1740, -260)
    add_w.label = "Accum WeightSum"
    add_w.operation = 'ADD'
    add_w.parent = f_blend

    sw_n = nodes.new("GeometryNodeSwitch")
    sw_n.location = (1980, 100)
    sw_n.label = "Guard Normal (Valid)"
    sw_n.input_type = 'VECTOR'
    sw_n.parent = f_blend

    sw_w = nodes.new("GeometryNodeSwitch")
    sw_w.location = (1980, -240)
    sw_w.label = "Guard Weight (Valid)"
    sw_w.input_type = 'FLOAT'
    sw_w.parent = f_blend

    # ------------------------------------------------------------------
    # Section 3: Unweighted Fallback (also decodes 8-bit!) & Output
    # ------------------------------------------------------------------
    gt_zero = nodes.new("ShaderNodeMath")
    gt_zero.location = (2540, 120)
    gt_zero.label = "WeightSum > 0?"
    gt_zero.operation = 'GREATER_THAN'
    gt_zero.inputs[1].default_value = 0.0
    gt_zero.parent = f_out

    gi_out = _make_group_input(
        nodes, (2540, -140), {"Normal Attribute", "Tangent Space", "Unsigned 0..1 (8-bit)"},
        frame=f_out, label="Output Options",
    )

    na_fallback = nodes.new("GeometryNodeInputNamedAttribute")
    na_fallback.location = (2760, -140)
    na_fallback.label = "Rest Normal Fallback"
    na_fallback.data_type = 'FLOAT_COLOR'
    na_fallback.parent = f_out

    decoded_fallback_out = _add_decode_01_nodes(
        nodes, links,
        na_fallback.outputs["Attribute"],
        gi_out.outputs["Unsigned 0..1 (8-bit)"],
        base_x=2980, base_y=-140, frame=f_out,
    )

    sw_fallback = nodes.new("GeometryNodeSwitch")
    sw_fallback.location = (3620, 40)
    sw_fallback.label = "Fallback if Unweighted"
    sw_fallback.input_type = 'VECTOR'
    sw_fallback.parent = f_out

    sn_free = nodes.new("GeometryNodeSetMeshNormal")
    sn_free.location = (3860, 180)
    sn_free.label = "Set Normal (Free)"
    sn_free.mode = 'FREE'
    sn_free.domain = 'CORNER'
    sn_free.parent = f_out

    sn_tan = nodes.new("GeometryNodeSetMeshNormal")
    sn_tan.location = (3860, -60)
    sn_tan.label = "Set Normal (Tangent Space)"
    sn_tan.mode = 'TANGENT_SPACE'
    sn_tan.domain = 'CORNER'
    sn_tan.parent = f_out

    sw_mode = nodes.new("GeometryNodeSwitch")
    sw_mode.location = (4100, 80)
    sw_mode.label = "Select Normal Mode"
    sw_mode.input_type = 'GEOMETRY'
    sw_mode.parent = f_out

    go = nodes.new("NodeGroupOutput")
    go.location = (4340, 80)
    go.parent = f_out

    # ------------------------------------------------------------------
    # Links (strictly left-to-right!)
    # ------------------------------------------------------------------
    # Section 1
    links.new(gi_start.outputs["Geometry"], gan.inputs["Geometry"])
    links.new(gan.outputs["Names"], llen.inputs["List"])
    links.new(llen.outputs["Length"], rin.inputs["Iterations"])
    links.new(gi_start.outputs["Geometry"], rin.inputs["Geometry"])

    # Section 2 — Lookup
    links.new(gan.outputs["Names"], lget.inputs["List"])
    links.new(rin.outputs["Index"], lget.inputs["Index"])
    links.new(gi_loop.outputs["Armature"], bi.inputs["Armature"])
    links.new(lget.outputs["Value"], bi.inputs["Bone Name"])
    links.new(lget.outputs["Value"], na_w.inputs["Name"])
    links.new(gi_loop.outputs["Normal Attribute"], na_n.inputs["Name"])

    # Section 2B — Inverse-Transpose Normal Matrix + Validity Check
    links.new(bi.outputs["Pose"], inv_pose.inputs["Matrix"])
    links.new(bi.outputs["Rest Pose"], mat_mul.inputs[0])
    links.new(inv_pose.outputs["Matrix"], mat_mul.inputs[1])
    links.new(mat_mul.outputs["Matrix"], mat_tr.inputs["Matrix"])
    links.new(bi.outputs["Exists"], valid_bone.inputs[0])
    links.new(inv_pose.outputs["Invertible"], valid_bone.inputs[1])

    # Section 2C — Transform, Normalize, Blend & Guard
    links.new(decoded_normal_out, td.inputs["Direction"])
    links.new(mat_tr.outputs["Matrix"], td.inputs["Transform"])
    links.new(td.outputs["Direction"], norm_bone.inputs[0])

    links.new(norm_bone.outputs["Vector"], scale_n.inputs[0])
    links.new(na_w.outputs["Attribute"], scale_n.inputs["Scale"])

    links.new(rin.outputs["AccumNormal"], add_n.inputs[0])
    links.new(scale_n.outputs["Vector"], add_n.inputs[1])

    links.new(rin.outputs["WeightSum"], add_w.inputs[0])
    links.new(na_w.outputs["Attribute"], add_w.inputs[1])

    links.new(valid_bone.outputs["Boolean"], sw_n.inputs["Switch"])
    links.new(rin.outputs["AccumNormal"], sw_n.inputs["False"])
    links.new(add_n.outputs["Vector"], sw_n.inputs["True"])

    links.new(valid_bone.outputs["Boolean"], sw_w.inputs["Switch"])
    links.new(rin.outputs["WeightSum"], sw_w.inputs["False"])
    links.new(add_w.outputs["Value"], sw_w.inputs["True"])

    # Repeat Output
    links.new(rin.outputs["Index"], inc.inputs[0])
    links.new(rin.outputs["Geometry"], rout.inputs["Geometry"])
    links.new(inc.outputs["Value"], rout.inputs["Index"])
    links.new(sw_n.outputs["Output"], rout.inputs["AccumNormal"])
    links.new(sw_w.outputs["Output"], rout.inputs["WeightSum"])

    # Section 3 — Fallback & Output
    links.new(rout.outputs["WeightSum"], gt_zero.inputs[0])
    links.new(gi_out.outputs["Normal Attribute"], na_fallback.inputs["Name"])
    links.new(gt_zero.outputs["Value"], sw_fallback.inputs["Switch"])
    links.new(decoded_fallback_out, sw_fallback.inputs["False"])
    links.new(rout.outputs["AccumNormal"], sw_fallback.inputs["True"])

    links.new(rout.outputs["Geometry"], sn_free.inputs["Mesh"])
    links.new(sw_fallback.outputs["Output"], sn_free.inputs["Custom Normal"])

    links.new(rout.outputs["Geometry"], sn_tan.inputs["Mesh"])
    links.new(sw_fallback.outputs["Output"], sn_tan.inputs["Custom Normal"])

    links.new(gi_out.outputs["Tangent Space"], sw_mode.inputs["Switch"])
    links.new(sn_free.outputs["Mesh"], sw_mode.inputs["False"])
    links.new(sn_tan.outputs["Mesh"], sw_mode.inputs["True"])
    links.new(sw_mode.outputs["Output"], go.inputs["Geometry"])

    ng["ncs_v3_layout"] = LAYOUT_VERSION
    ng.use_fake_user = True
    return ng


# ---------------------------------------------------------------------------
# Baking & Mesh Utilities
# ---------------------------------------------------------------------------

def bake_corner_normals(mesh, attr_name=DEFAULT_ATTR_NAME, color_format='BYTE_COLOR'):
    """Write rest-pose corner normals (custom normals included) directly into a
    Face Corner Color Attribute without modifier_apply.

    color_format:
      - 'BYTE_COLOR'  (8-bit, [0, 1] unsigned: N * 0.5 + 0.5 — no negative values, 4x smaller)
      - 'FLOAT_COLOR' (32-bit float, [-1, 1] signed — full float32 precision)

    Works on meshes with Shape Keys, multi-user data (linked duplicates),
    0-loop meshes, and arbitrary modifier stacks, even while the armature is posed.
    """
    n = len(mesh.loops)
    normals = [0.0] * (n * 3)
    if n > 0:
        mesh.corner_normals.foreach_get("vector", normals)

    colors = [1.0] * (n * 4)
    if n > 0:
        if color_format == 'BYTE_COLOR':
            # Map [-1, 1] -> [0, 1] (clamped so values are strictly non-negative)
            colors[0::4] = [min(1.0, max(0.0, v * 0.5 + 0.5)) for v in normals[0::3]]
            colors[1::4] = [min(1.0, max(0.0, v * 0.5 + 0.5)) for v in normals[1::3]]
            colors[2::4] = [min(1.0, max(0.0, v * 0.5 + 0.5)) for v in normals[2::3]]
        else:
            colors[0::4] = normals[0::3]
            colors[1::4] = normals[1::3]
            colors[2::4] = normals[2::3]

    # Check mesh.attributes (not only color_attributes) to avoid .001 name collisions
    existing = mesh.attributes.get(attr_name)
    if existing is not None and (existing.domain != 'CORNER' or existing.data_type != color_format):
        mesh.attributes.remove(existing)
        existing = None

    if existing is None:
        attr = mesh.color_attributes.new(name=attr_name, type=color_format, domain='CORNER')
    else:
        attr = mesh.color_attributes.get(attr_name)
        if attr is None:
            mesh.attributes.remove(existing)
            attr = mesh.color_attributes.new(name=attr_name, type=color_format, domain='CORNER')

    if n > 0:
        # Always use .color (Linear) so BYTE_COLOR sRGB<->Linear round-trips identically with GN!
        attr.data.foreach_set("color", colors)
    mesh.update()
    return attr


def get_armature_modifier(mesh_obj, arm_obj=None):
    """Find the Armature modifier on mesh_obj (preferring the one matching arm_obj)."""
    fallback = None
    for mod in mesh_obj.modifiers:
        if mod.type == 'ARMATURE' and mod.object is not None:
            if arm_obj is None or mod.object == arm_obj:
                return mod
            if fallback is None:
                fallback = mod
    return fallback


def find_target_meshes(context):
    """Find (mesh_obj, arm_obj) pairs in the current View Layer from active Armature or selected Mesh(es)."""
    active = context.active_object
    pairs = []

    if active and active.type == 'ARMATURE':
        for obj in context.view_layer.objects:
            if obj.type != 'MESH':
                continue
            for mod in obj.modifiers:
                if mod.type == 'ARMATURE' and mod.object == active:
                    pairs.append((obj, active))
                    break
        pairs.sort(key=lambda pair: pair[0].name)
        return active, pairs

    selected_meshes = [o for o in context.selected_objects if o.type == 'MESH']
    if active and active.type == 'MESH' and active not in selected_meshes:
        selected_meshes.insert(0, active)

    for obj in selected_meshes:
        arm_mod = get_armature_modifier(obj)
        if arm_mod:
            pairs.append((obj, arm_mod.object))

    return None, pairs


def find_stack_warnings(mesh_obj, arm_obj=None):
    """Return list of warning strings for modifiers placed below Armature."""
    arm_mod = get_armature_modifier(mesh_obj, arm_obj)
    if arm_mod is None:
        return []
    arm_idx = mesh_obj.modifiers.find(arm_mod.name)
    if arm_idx < 0:
        return []

    warnings = []
    for mod in mesh_obj.modifiers[arm_idx + 1:]:
        if mod.type == 'NODES' and mod.node_group and mod.node_group.name in (NODE_SKINNING_V3, NODE_BAKE_V3):
            continue
        if mod.type in NORMAL_OVERWRITE_MODS:
            warnings.append(f"{mod.name} ({mod.type}) may overwrite normals")
        elif mod.type in TOPOLOGY_CHANGE_MODS:
            warnings.append(f"{mod.name} ({mod.type}) changes topology")
    return warnings


def join_meshes(context, meshes_to_join):
    """Safely join visible meshes into one (making multi-user data single-user first)."""
    visible = [m for m in meshes_to_join if m.name in context.view_layer.objects and m.visible_get()]
    if not visible:
        return meshes_to_join[0] if meshes_to_join else None
    if len(visible) == 1:
        return visible[0]

    # bpy.ops.object.join() rejects multi-user mesh data on the active object
    for m in visible:
        if m.data.users > 1:
            m.data = m.data.copy()

    bpy.ops.object.select_all(action='DESELECT')
    for m in visible:
        m.select_set(True)
    context.view_layer.objects.active = visible[0]
    if context.object and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.join()
    return context.active_object


def _restore_selection_and_mode(context, prev_active, prev_selected, prev_mode):
    """Safely restore object selection, active object, and mode (e.g. Pose Mode)."""
    if context.object and context.object.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except RuntimeError:
            pass

    view_objs = context.view_layer.objects
    bpy.ops.object.select_all(action='DESELECT')
    for o in prev_selected:
        if o and o.name in view_objs and o.visible_get():
            o.select_set(True)
    if prev_active and prev_active.name in view_objs:
        context.view_layer.objects.active = prev_active
        if prev_mode and prev_mode != 'OBJECT' and prev_active.visible_get():
            try:
                bpy.ops.object.mode_set(mode=prev_mode)
            except RuntimeError:
                pass


# ---------------------------------------------------------------------------
# Core Setup / Re-Bake / Remove
# ---------------------------------------------------------------------------

def setup_normal_skinning_v3(
    context,
    bake_normal=True,
    color_format='BYTE_COLOR',
    tangent_space=False,
    join_mesh=False,
    attr_name=DEFAULT_ATTR_NAME,
):
    """Setup Normal Custom Skinning v3 on target meshes without touching the Armature."""
    prev_active = context.active_object
    prev_selected = list(context.selected_objects)
    prev_mode = prev_active.mode if prev_active else 'OBJECT'
    if prev_active and prev_active.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    _, pairs = find_target_meshes(context)
    with_vg = [(m, a) for (m, a) in pairs if len(m.vertex_groups) > 0]
    skipped_no_vg = [m.name for (m, _) in pairs if len(m.vertex_groups) == 0]

    if not with_vg:
        _restore_selection_and_mode(context, prev_active, prev_selected, prev_mode)
        return {"setup": [], "baked": 0, "skipped_no_vg": skipped_no_vg, "joined": False}

    # Optional Join (only when all meshes share one armature)
    joined = False
    if join_mesh and len(with_vg) > 1:
        unique_arms = {a for (_, a) in with_vg}
        if len(unique_arms) == 1:
            the_arm = next(iter(unique_arms))
            joined_obj = join_meshes(context, [m for (m, _) in with_vg])
            if joined_obj is not None:
                with_vg = [(joined_obj, the_arm)]
                joined = True

    use_unsigned_01 = (color_format == 'BYTE_COLOR')
    skin_ng = get_or_create_skinning_group(NODE_SKINNING_V3)
    bake_ng = None if bake_normal else get_or_create_bake_group(NODE_BAKE_V3)

    baked_mesh_datas = set()
    setup_names = []

    for mesh_obj, arm_obj in with_vg:
        # 1. Bake or add live Bake modifier
        existing_bake = None
        for mod in list(mesh_obj.modifiers):
            if mod.type == 'NODES' and mod.node_group and mod.node_group.name in (NODE_BAKE_V3, "Bake Normal Custom "):
                existing_bake = mod
                break

        if bake_normal:
            if mesh_obj.data not in baked_mesh_datas:
                bake_corner_normals(mesh_obj.data, attr_name, color_format=color_format)
                baked_mesh_datas.add(mesh_obj.data)
            if existing_bake is not None:
                mesh_obj.modifiers.remove(existing_bake)
        else:
            if existing_bake is None or existing_bake.node_group.name != NODE_BAKE_V3:
                if existing_bake is not None:
                    mesh_obj.modifiers.remove(existing_bake)
                bake_mod = mesh_obj.modifiers.new(name=NODE_BAKE_V3, type='NODES')
                bake_mod.node_group = bake_ng
            else:
                bake_mod = existing_bake
            set_gn_input(bake_mod, "Normal Attribute", attr_name)
            set_gn_input(bake_mod, "Unsigned 0..1 (8-bit)", use_unsigned_01)
            idx = mesh_obj.modifiers.find(bake_mod.name)
            if idx > 0:
                with bpy.context.temp_override(object=mesh_obj):
                    bpy.ops.object.modifier_move_to_index(modifier=bake_mod.name, index=0)

        # 2. Add or update shared Normal Custom Skinning v3 modifier
        skin_mod = None
        for mod in mesh_obj.modifiers:
            if mod.type == 'NODES' and mod.node_group and mod.node_group.name == NODE_SKINNING_V3:
                skin_mod = mod
                break
        if skin_mod is None:
            skin_mod = mesh_obj.modifiers.new(name=NODE_SKINNING_V3, type='NODES')
            skin_mod.node_group = skin_ng

        set_gn_input(skin_mod, "Armature", arm_obj)
        set_gn_input(skin_mod, "Normal Attribute", attr_name)
        set_gn_input(skin_mod, "Tangent Space", tangent_space)
        set_gn_input(skin_mod, "Unsigned 0..1 (8-bit)", use_unsigned_01)

        # 3. Position directly after the matching Armature modifier (user modifiers below keep their place!)
        arm_mod = get_armature_modifier(mesh_obj, arm_obj)
        skin_idx = mesh_obj.modifiers.find(skin_mod.name)
        arm_idx = mesh_obj.modifiers.find(arm_mod.name) if arm_mod else -1
        if arm_idx >= 0:
            target_idx = arm_idx + 1 if skin_idx > arm_idx else arm_idx
            if skin_idx != target_idx:
                with bpy.context.temp_override(object=mesh_obj):
                    bpy.ops.object.modifier_move_to_index(modifier=skin_mod.name, index=target_idx)

        setup_names.append(mesh_obj.name)

    _restore_selection_and_mode(context, prev_active, prev_selected, prev_mode)
    context.view_layer.update()

    return {
        "setup": setup_names,
        "baked": len(baked_mesh_datas),
        "skipped_no_vg": skipped_no_vg,
        "joined": joined,
    }


def rebake_normals_v3(context, color_format='BYTE_COLOR', attr_name=DEFAULT_ATTR_NAME):
    """Re-bake rest-pose corner normals on target meshes (even while posed!)
    and sync the Unsigned 0..1 (8-bit) input on any v3 modifiers.
    """
    prev_active = context.active_object
    prev_selected = list(context.selected_objects)
    prev_mode = prev_active.mode if prev_active else 'OBJECT'
    if prev_active and prev_active.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')

    # Ensure node group has the v3.1 Unsigned 0..1 socket before syncing
    if NODE_SKINNING_V3 in bpy.data.node_groups:
        get_or_create_skinning_group(NODE_SKINNING_V3)

    use_unsigned_01 = (color_format == 'BYTE_COLOR')
    _, pairs = find_target_meshes(context)
    baked_datas = set()
    names = []
    for mesh_obj, _ in pairs:
        if len(mesh_obj.vertex_groups) == 0:
            continue
        if mesh_obj.data not in baked_datas:
            bake_corner_normals(mesh_obj.data, attr_name, color_format=color_format)
            baked_datas.add(mesh_obj.data)
        for mod in mesh_obj.modifiers:
            if mod.type == 'NODES' and mod.node_group and mod.node_group.name in (NODE_SKINNING_V3, NODE_BAKE_V3):
                set_gn_input(mod, "Unsigned 0..1 (8-bit)", use_unsigned_01)
        names.append(mesh_obj.name)

    _restore_selection_and_mode(context, prev_active, prev_selected, prev_mode)
    context.view_layer.update()
    return names, len(baked_datas)


def remove_normal_skinning_v3(context, remove_attribute=True, attr_name=DEFAULT_ATTR_NAME):
    """Remove Normal Custom Skinning v3 & Bake v3 modifiers (and optionally the attribute)."""
    _, pairs = find_target_meshes(context)
    removed_count = 0
    cleaned_datas = set()

    for mesh_obj, _ in pairs:
        hit = False
        for mod in list(mesh_obj.modifiers):
            if mod.type == 'NODES' and mod.node_group and mod.node_group.name in (NODE_SKINNING_V3, NODE_BAKE_V3):
                mesh_obj.modifiers.remove(mod)
                hit = True
        if remove_attribute and mesh_obj.data not in cleaned_datas:
            attr = mesh_obj.data.attributes.get(attr_name)
            if attr is not None:
                mesh_obj.data.attributes.remove(attr)
                cleaned_datas.add(mesh_obj.data)
                hit = True
        if hit:
            removed_count += 1

    context.view_layer.update()
    return removed_count


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class OBJECT_OT_ncs_v3_setup(bpy.types.Operator):
    bl_idname = "object.ncs_v3_setup"
    bl_label = "Setup Normal Skinning (v3)"
    bl_description = "Add shared dynamic Normal Custom Skinning v3 modifier (no _target rig needed)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        _, pairs = find_target_meshes(context)
        return any(len(m.vertex_groups) > 0 for m, _ in pairs)

    def execute(self, context):
        scene = context.scene
        fmt = scene.ncsv3_color_format
        res = setup_normal_skinning_v3(
            context,
            bake_normal=scene.ncsv3_bake_normal,
            color_format=fmt,
            tangent_space=(scene.ncsv3_normal_mode == 'TANGENT_SPACE'),
            join_mesh=scene.ncsv3_join_mesh,
        )
        fmt_label = "8-bit (0..1)" if fmt == 'BYTE_COLOR' else "32-bit (-1..1)"
        mode_str = f"Baked {res['baked']} mesh data [{fmt_label}]" if scene.ncsv3_bake_normal else f"Live Bake GN [{fmt_label}]"
        msg = f"v3 Ready: {len(res['setup'])} object(s) | {mode_str}"
        if res["skipped_no_vg"]:
            msg += f" | Skipped {len(res['skipped_no_vg'])} no-VG"
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class OBJECT_OT_ncs_v3_rebake(bpy.types.Operator):
    bl_idname = "object.ncs_v3_rebake"
    bl_label = "Re-Bake Normals"
    bl_description = "Re-capture rest-pose custom normals using the selected Color Format (safe with Shape Keys & Multi-User)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        _, pairs = find_target_meshes(context)
        return any(len(m.vertex_groups) > 0 for m, _ in pairs)

    def execute(self, context):
        fmt = context.scene.ncsv3_color_format
        fmt_label = "8-bit (0..1)" if fmt == 'BYTE_COLOR' else "32-bit (-1..1)"
        names, data_cnt = rebake_normals_v3(context, color_format=fmt)
        self.report({'INFO'}, f"Re-baked [{fmt_label}] on {len(names)} object(s) ({data_cnt} unique mesh data)")
        return {'FINISHED'}


class OBJECT_OT_ncs_v3_remove(bpy.types.Operator):
    bl_idname = "object.ncs_v3_remove"
    bl_label = "Remove Normal Skinning"
    bl_description = "Remove Normal Custom Skinning v3 modifiers and baked normal attribute"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        _, pairs = find_target_meshes(context)
        return len(pairs) > 0

    def execute(self, context):
        cnt = remove_normal_skinning_v3(context, remove_attribute=True)
        self.report({'INFO'}, f"Removed Normal Custom Skinning v3 from {cnt} object(s)")
        return {'FINISHED'}


class OBJECT_OT_ncs_v3_rebuild_nodes(bpy.types.Operator):
    bl_idname = "object.ncs_v3_rebuild_nodes"
    bl_label = "Tidy / Rebuild Nodes"
    bl_description = "Rebuild Normal Custom Skinning v3 node tree in-place with clean framed layout (keeps all modifier inputs)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        rebuilt = []
        if NODE_SKINNING_V3 in bpy.data.node_groups:
            get_or_create_skinning_group(NODE_SKINNING_V3, rebuild=True)
            rebuilt.append(NODE_SKINNING_V3)
        if NODE_BAKE_V3 in bpy.data.node_groups:
            get_or_create_bake_group(NODE_BAKE_V3, rebuild=True)
            rebuilt.append(NODE_BAKE_V3)
        if not rebuilt:
            get_or_create_skinning_group(NODE_SKINNING_V3, rebuild=True)
            rebuilt.append(NODE_SKINNING_V3)
        context.view_layer.update()
        self.report({'INFO'}, f"Rebuilt clean layout: {', '.join(rebuilt)}")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# UI Panel
# ---------------------------------------------------------------------------

class VIEW3D_PT_ncs_v3_panel(bpy.types.Panel):
    bl_label = "Normal Custom Skinning v3"
    bl_idname = "VIEW3D_PT_ncs_v3_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Normal Custom"

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        arm_active, pairs = find_target_meshes(context)
        with_vg = [(m, a) for (m, a) in pairs if len(m.vertex_groups) > 0]
        no_vg = [m for (m, _) in pairs if len(m.vertex_groups) == 0]

        # Header / Selection info
        box = layout.box()
        if arm_active:
            box.label(text=f"Armature: {arm_active.name}", icon='ARMATURE_DATA')
        elif with_vg:
            box.label(text=f"Selected Mesh(es): {len(with_vg)}", icon='MESH_DATA')
        else:
            box.label(text="Select an Armature or rigged Mesh", icon='INFO')
            return

        if with_vg:
            box.label(text=f"Rigged Meshes ({len(with_vg)}):", icon='CHECKMARK')
            all_warnings = []
            for idx, (m, a) in enumerate(with_vg):
                for w in find_stack_warnings(m, a):
                    all_warnings.append(f"{m.name}: {w}")
                if idx >= 6:
                    continue
                tags = []
                if any(mod.type == 'NODES' and mod.node_group and mod.node_group.name == NODE_SKINNING_V3 for mod in m.modifiers):
                    tags.append("v3")
                attr = m.data.attributes.get(DEFAULT_ATTR_NAME)
                if attr is not None:
                    tags.append("8b" if attr.data_type == 'BYTE_COLOR' else "32b")
                if m.data.shape_keys and len(m.data.shape_keys.key_blocks) > 0:
                    tags.append("SK")
                if m.data.users > 1:
                    tags.append(f"x{m.data.users}")
                tag_str = f" [{' '.join(tags)}]" if tags else ""
                box.label(text=f"  {m.name} ({len(m.vertex_groups)} VG){tag_str}", icon='MESH_DATA')
            if len(with_vg) > 6:
                box.label(text=f"  ...+{len(with_vg) - 6} more")

            if all_warnings:
                wbox = layout.box()
                wbox.alert = True
                wbox.label(text="Modifier Stack Warning:", icon='ERROR')
                for w in all_warnings[:4]:
                    wbox.label(text=f"  {w}")
                if len(all_warnings) > 4:
                    wbox.label(text=f"  ...+{len(all_warnings) - 4} more")

        if no_vg:
            box.label(text=f"Skipped (no VG): {len(no_vg)}", icon='GHOST_DISABLED')

        # Options
        obox = layout.box()
        obox.label(text="Options", icon='MODIFIER')
        obox.prop(scene, "ncsv3_bake_normal")
        obox.prop(scene, "ncsv3_join_mesh")

        obox.label(text="Normal Attribute Format:")
        row = obox.row()
        row.prop(scene, "ncsv3_color_format", expand=True)

        obox.label(text="Normal Output Mode:")
        row = obox.row()
        row.prop(scene, "ncsv3_normal_mode", expand=True)

        if scene.ncsv3_color_format == 'BYTE_COLOR':
            obox.label(text="8-bit [0..1] unsigned (no negatives, 4x smaller)", icon='INFO')
        else:
            obox.label(text="32-bit [-1..1] float (full precision, signed)", icon='INFO')
        obox.label(text="Zero _target rig — uses Armature directly!", icon='BONE_DATA')

        # Primary Action
        layout.separator()
        row = layout.row()
        row.scale_y = 1.5
        row.operator(OBJECT_OT_ncs_v3_setup.bl_idname, text="Setup Normal Skinning", icon='PLAY')

        # Utility Actions
        row = layout.row(align=True)
        row.operator(OBJECT_OT_ncs_v3_rebake.bl_idname, text="Re-Bake", icon='FILE_REFRESH')
        row.operator(OBJECT_OT_ncs_v3_rebuild_nodes.bl_idname, text="Tidy Nodes", icon='NODETREE')
        row.operator(OBJECT_OT_ncs_v3_remove.bl_idname, text="Remove", icon='TRASH')


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

classes = (
    OBJECT_OT_ncs_v3_setup,
    OBJECT_OT_ncs_v3_rebake,
    OBJECT_OT_ncs_v3_rebuild_nodes,
    OBJECT_OT_ncs_v3_remove,
    VIEW3D_PT_ncs_v3_panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.ncsv3_bake_normal = bpy.props.BoolProperty(
        name="Bake Normal",
        description="Write rest-pose corner normals into normal_custom_attribute (recommended; works with Shape Keys & Multi-User data)",
        default=True,
    )
    bpy.types.Scene.ncsv3_color_format = bpy.props.EnumProperty(
        name="Attribute Format",
        description="Color attribute bit depth and range for normal_custom_attribute",
        items=[
            ('BYTE_COLOR', "8-bit (0..1)", "Unsigned 8-bit BYTE_COLOR encoded as N*0.5+0.5 (no negative values, 4x smaller)"),
            ('FLOAT_COLOR', "32-bit (-1..1)", "Signed 32-bit FLOAT_COLOR storing raw normals in [-1, 1] (full precision)"),
        ],
        default='BYTE_COLOR',
    )
    bpy.types.Scene.ncsv3_join_mesh = bpy.props.BoolProperty(
        name="Join Meshes (with VG)",
        description="Join visible meshes sharing the same Armature into one mesh before setup",
        default=False,
    )
    bpy.types.Scene.ncsv3_normal_mode = bpy.props.EnumProperty(
        name="Normal Mode",
        description="Set Mesh Normal output mode",
        items=[
            ('FREE', "Free", "Exact object-space custom normals (recommended, fastest)"),
            ('TANGENT_SPACE', "Tangent Space", "Encode normals in tangent space (useful if deform-only modifiers sit below Skinning)"),
        ],
        default='FREE',
    )


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    for prop in ("ncsv3_bake_normal", "ncsv3_color_format", "ncsv3_join_mesh", "ncsv3_normal_mode"):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)


if __name__ == "__main__":
    register()
