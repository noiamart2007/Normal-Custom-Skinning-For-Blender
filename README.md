# Normal Custom Skinning v3

![Blender](https://img.shields.io/badge/Blender-5.3%2B-orange?logo=blender)
![Version](https://img.shields.io/badge/Version-3.1.0-blue)
![License](https://img.shields.io/badge/License-GPL--3.0-green)

Real-time **custom normal skinning** for **game-ready characters** in Blender 5.3+ — using a single shared procedural Geometry Nodes group with **zero `_target` rigs**, **zero external `.blend` files**, and **unsigned 8-bit (`[0..1]`)** or **32-bit (`[-1..1]`)** normal attributes.

---

## Why Does This Exist?

In Blender, **custom normals don't deform properly with bone skinning** (especially across split seams and stylized/anime face normals). Game engines like **Unity, Unreal Engine, and Godot** transform custom normals automatically with bone weights — Blender does not.

**Normal Custom Skinning v3** brings game-engine **Linear Blend Skinning** for custom normals directly into Blender's viewport using Blender 5.3's Geometry Nodes (`Bone Info` in `RELATIVE` space + `Get Attribute Names` + `List` nodes + `Repeat Zone`).

---

## Intended Use & Limitations

> [!IMPORTANT]
> **Designed for game-ready polygon characters only.**  
> This add-on is **not** intended for film / feature-animation production rigs (such as Blender Studio's **Rain** rig).

| | ✅ Suitable: Game Characters | ❌ Not Suitable: Film / Production Rigs (e.g. Blender Studio's *Rain*) |
|---|---|---|
| **Mesh** | Game-ready polygon meshes (low-to-mid poly, fixed topology, authored custom normals) | SubD / high-poly meshes relying on Subdivision Surface, Multires, or heavy deform stacks |
| **Rig** | Standard game skeletons (rigid bone transforms / Linear Blend Skinning) | Complex production rigs with **Bendy Bones (B-Bones)**, Lattice, or Mesh Deform |
| **Bone Count** | Game-budget deform bones | Hundreds of deform/facial bones (heavy per-bone GN loop slowdown) |
| **Shading Goal** | Match real-time game engine custom normal skinning (anime/NPR, stylized shading, seam fixes) | Smooth SubD geometry + texture/displacement maps |

---

## Key Features (v3.1.0 — Final Blender 5.3 Release)

- **Zero `_target` Rig:** Reads the original Armature directly via `Bone Info (RELATIVE)` — no duplicate bones, no Copy Transforms constraints, no Axis/Roll guessing, and works out-of-the-box with FBX `X = 90°` rigs.
- **Single Shared Dynamic Node Group:** Uses `Get Attribute Names (Float, Point)` + `List` nodes + `Repeat Zone` to automatically loop over each mesh's Vertex Groups. Edit or add Vertex Groups later and it updates automatically.
- **8-bit Unsigned (`[0..1]`) & 32-bit Signed (`[-1..1]`) Normal Attributes:**
  - **8-bit (`BYTE_COLOR`, `[0..1]`)** *(Default)*: Encodes normals as $C = N \times 0.5 + 0.5$ (**no negative values** — 4× smaller memory/file size, safe for Vertex Color inspection & exporters), decoded back via $N = C \times 2 - 1$ inside Geometry Nodes.
  - **32-bit (`FLOAT_COLOR`, `[-1..1]`)**: Stores raw float32 normals for exact mathematical precision inside Blender.
- **Exact Normal Matrix:** Uses Inverse-Transpose $M_{\text{normal}} = (M_{\text{Rest}} \cdot M_{\text{Pose}}^{-1})^T = (M_{\text{Pose}} \cdot M_{\text{Rest}}^{-1})^{-T}$ — accurate for rotation, translation, uniform scale, AND non-uniform scale, with safety guard against singular (zero-scale) bones.
- **Safe Baking Without `modifier_apply`:** Works with **Shape Keys**, **Multi-User (linked duplicate)** meshes, empty meshes, and stacks with outline/user modifiers below Armature.
- **Clean Modifier Stack Order:** Places `Normal Custom Skinning v3` **directly after `Armature`**, keeping user modifiers (such as Outline GN / Solidify) in place below it.
- **Standalone Single `.py` File:** Zero `.blend` data dependency — all node trees are built procedurally with a clean left-to-right color-framed layout.

---

## How It Works

### Modifier Stack

```text
┌──────────────────────────────┐
│ Bake Normal Custom v3        │  ← Only present when Bake Normal = OFF (Live mode)
├──────────────────────────────┤
│ Armature                     │  ← Original Armature (untouched — NO _target bones!)
├──────────────────────────────┤
│ Normal Custom Skinning v3    │  ← Directly after Armature (single shared dynamic GN)
├──────────────────────────────┤
│ Other Modifiers / GN (user)  │  ← Your own modifiers (e.g. Outline GN) keep their place
└──────────────────────────────┘
```

> [!WARNING]
> Modifiers placed **below** `Normal Custom Skinning v3` can affect the result:
> - **Deform only** (Corrective Smooth, Lattice, Shrinkwrap) — try switching **Normal Mode** to `Tangent Space`.
> - **Topology changes** (Subdivision, Decimate, Remesh) — custom normals are interpolated or lost.
> - **Normal recalculation** (Weighted Normal, Normal Edit, Data Transfer) — **overwrites** skinned normals (the panel displays a warning automatically).

### Normal Attribute Format: 8-bit vs 32-bit

| Format | Blender Type | Stored Range | Memory / Corner | Best For |
|---|---|---|---|---|
| **8-bit (0..1)** *(Default)* | `BYTE_COLOR` | `[0.0, 1.0]` (**no negatives**) | 4 bytes (4× smaller) | Game workflows, smaller `.blend` files, Vertex Paint / exporter compatibility (`< 0.5°` quantization) |
| **32-bit (-1..1)** | `FLOAT_COLOR` | `[-1.0, 1.0]` (signed) | 16 bytes | Maximum float32 precision (`0.000°` error) strictly inside Blender |

### Geometry Nodes Formula

Inside the shared `Normal Custom Skinning v3` node group:
1. **`Get Attribute Names`** (`Float`, `Point`) lists all Vertex Group names on the mesh.
2. **`Repeat Zone`** iterates through the list using **`Get List Item`**:
   - Reads `normal_custom_attribute` (decoding $N = C \times 2 - 1$ when `Unsigned 0..1 (8-bit)` is enabled).
   - Reads `Pose`, `Rest Pose`, and `Exists` directly from the original Armature via **`Bone Info (RELATIVE)`**.
   - Computes the exact normal transform matrix $M_{\text{normal}} = (M_{\text{Rest}} \cdot M_{\text{Pose}}^{-1})^T$, guarded by `Exists AND Invertible`.
   - Transforms the normal, normalizes per bone, multiplies by vertex weight, and accumulates `AccumNormal` and `WeightSum`.
3. **Unweighted Fallback:** Corners with `WeightSum <= 0` fall back to their decoded rest normal.
4. **`Set Mesh Normal`** (`Corner` domain) writes the final normal in `Free` (default) or `Tangent Space` mode.

---

## Installation

1. Download **`normal_custom_skinning_v3.py`** (or `normal_custom_skinning_v3.1.0.zip` from Releases).
2. Open **Blender 5.3+** → **Edit** → **Preferences** → **Add-ons** → **Install from Disk...**
3. Select the downloaded file and enable **Rigging: Normal Custom Skinning v3**.

---

## Usage

1. Select either your **Armature** (Object or Pose Mode) OR one or more **rigged Mesh** objects.
2. Open the 3D Viewport sidebar (`N`) → **Normal Custom** tab → **Normal Custom Skinning v3**.
3. Choose options:
   - **Bake Normal** *(default: ON)* — bakes rest-pose corner normals directly (safe for Shape Keys & Multi-User data). Turn OFF for live rest-normal capture.
   - **Normal Attribute Format** *(default: `8-bit (0..1)`)* — choose `8-bit (0..1)` (unsigned, no negatives) or `32-bit (-1..1)` (signed float).
   - **Normal Output Mode** *(default: `Free`)* — `Free` (fastest, exact object-space normals) or `Tangent Space` (only needed if deform-only modifiers sit below Skinning).
   - **Join Meshes (with VG)** *(default: OFF)* — optionally join visible meshes sharing the same Armature.
4. Click **Setup Normal Skinning**.
5. Utility buttons:
   - **Re-Bake** — re-capture rest-pose custom normals anytime (even while posed!) and sync the selected 8-bit/32-bit format.
   - **Tidy Nodes** — rebuild the node tree layout in-place without losing any modifier inputs.
   - **Remove** — cleanly remove v3 modifiers and the normal attribute.

---

## FAQ

### Q: Why does `Normal Mode` have `Free` and `Tangent Space`? Is it for Normal Maps?
**A:** No — it is unrelated to Normal Map textures (normal maps in shaders work normally in both modes). It controls how `Set Mesh Normal` stores the output normal:
- **`Free`** *(recommended)*: stores the rotated 3D normal vector directly (fastest and most accurate).
- **`Tangent Space`**: encodes the rotated normal relative to each polygon's tangent frame — only helpful if you place deform-only modifiers (e.g. Corrective Smooth, Lattice) *below* `Normal Custom Skinning v3`.

### Q: Why not use `Merge by Distance` to fix split seams?
**A:** Merging boundary vertices averages normals (destroying authored split normals), changes vertex indexing dynamically (breaking UVs, weights, and Shape Keys), and is unnecessary — baking matching rest-pose normals across a seam and skinning them per bone produces a `0.000°` seam gap without altering geometry.

### Q: Why use a Geometry Nodes Repeat Zone instead of a native skinning node?
**A:** Blender 5.3 does not yet include a native C++/GPU "Armature Normal Skinning" Geometry Node. Looping over Vertex Groups via `Get Attribute Names` + `Repeat Zone` + `Bone Info (RELATIVE)` is currently the cleanest and most general architecture possible with Blender 5.3's built-in nodes.

---

## Requirements

- **Blender 5.3+**

## Changelog

### v3.1.0 (Final Blender 5.3 Release)
- **New Feature — 8-bit Unsigned Normal Attribute (`BYTE_COLOR`, `[0..1]`)**: Encodes normals as `N * 0.5 + 0.5` (zero negative values, 4× smaller memory, Vertex Color & exporter friendly) and decodes `C * 2 - 1` automatically in Geometry Nodes (including unweighted fallback and Live Bake mode). `32-bit (-1..1)` remains selectable as a 1-click option.
- **Bug Fixes & Hardening**:
  - Restores Pose Mode & selection safely (skips hidden / excluded-collection objects instead of raising `RuntimeError`).
  - `Join Meshes` safely filters to visible objects and converts multi-user mesh data to single-user before joining.
  - Matches the exact `Armature` modifier on multi-armature meshes when positioning `Normal Custom Skinning v3`.
  - Checks `mesh.attributes` (not only `color_attributes`) during bake/remove to prevent `.001` attribute name collisions.
  - Guards bone skinning with `Bone Info.Exists AND Invert Matrix.Invertible` to protect against collapsed zero-scale bones.
  - Scans modifier stack warnings across *all* rigged meshes (not just the first 6) and displays `[8b]` / `[32b]` badges in the UI.
  - `Re-Bake` automatically syncs the modifier's `Unsigned 0..1 (8-bit)` socket with the baked format.

### v3.0.1
- Overhauled Geometry Nodes layout: 4 color-coded Frames, descriptive labels, focused local Group Inputs (0 reroutes, 0 overlaps, strictly left-to-right flow), and in-place **Tidy Nodes** button.

### v3.0.0
- Complete Blender 5.3+ rewrite: zero `_target` rigs/bones, single shared dynamic Geometry Nodes group (`Get Attribute Names` + `Repeat Zone` + `Bone Info RELATIVE`), Inverse-Transpose normal matrix, zero `.blend` file dependency.

## License

SPDX-License-Identifier: `GPL-3.0-or-later` (add the standard GNU GPL v3.0 `LICENSE` template when creating the GitHub repository).
