# DL1 (Dying Light 1) RP6 打包网格 —— 格式说明

对象：`<WORK_DIR>/temp/20261110-E-rpack/rp6out_cm/Mesh/` 与 `rp6out_weapons/Mesh/` 下的
`<序号>_<网格名>_part0N.bin`。这些文件由官方 RP6 工具
（[Dying-Light-ResourcePack-Tools](https://github.com/12brendon34/Dying-Light-ResourcePack-Tools)，
PDB 内记录的 commit `963528a3`）从 `<DYING_LIGHT_DIR>/DW/Data/*.rpack` 解出。

权威结构定义来自工具自带的 .NET 程序集（PowerShell 反射读取）：

| 文件 | 类型 | 提供的东西 |
|---|---|---|
| `rp6tool/RP6.dll` | `RP6.Format.CompactMesh.*` | `MeshFileInFile` / `MeshEntityInFile` / `NodeFormat` / `MeshMaterial` / `MaterialSlot` / `MeshFixups` / `CWObjectResolve` / `DlVertex32` 的字段布局 |
| `rp6tool/RP6.dll` | `RP6.Format.ResourceDataPack.EResType` | 资源类型号：Mesh=16、MeshFixups=17、Skin=18、VertexData=240、IndexData=241 |
| `rp6tool/Mesh.dll` | `Mesh.Format.*` | 另一种（松散 `.msh`）chunk 格式，与包内格式不同 |
| `rp6tool/RP6_UnpackCLI.dll` | `ResourceWriter.WriteMesh` | 官方如何按 part00/02/03/04 读镜像、fixups、顶点、索引 |

---

## 1. part00..part04 到底是什么关系？（结论：5 个独立的带类型子资源，不是同一 .msh 的 5 段）

**结论：part00..part04 是同一个 mesh 资源在 RP6 容器里的 5 个独立 part，各有自己的类型号，
彼此之间不是字节切片关系。把它们拼接起来不能还原成一个 `.msh` 文件。**

证据（全部可复现）：

1. **part02 自己知道 part00 的长度**。`5081_wn_short_sword_c_part02.bin` 的头 4 字节是
   `28 2d 00 00` = 11560，恰好等于 part00 的字节长度 11560。这个字段在官方代码里就是
   `RP6.Format.CompactMesh.MeshFixups.memorySize`（`MeshFixups.FromBytes` 读出来的第一项）。
   如果 part 是同一文件的字节切片，part02 不可能携带 part00 的长度。
   用官方 DLL 现场验证：

   ```
   $asm=[System.Reflection.Assembly]::LoadFrom('.../rp6tool/RP6.dll')
   $fx=[RP6.Format.CompactMesh.MeshFixups]::FromBytes([IO.File]::ReadAllBytes('...part02.bin'))
   $fx.memorySize      # -> 11560
   $fx.numResolves     # -> 40
   $fx.numPointerResolves # -> 39
   ```

2. **part00 完全自洽**。part00 头部 12 个 u64 指针的值是 129 / 161 / 10617 / 10625 / 0 / 0 / 0 / 0 / 0 /
   11483 / 11505 / 11545；按「指针 = 目标偏移 + 1」解码后落在 128 / 160 / 10616 / 10624 / 11482 /
   11504 / 11544，**全部 < 11560（part00 长度）**。part02 里 39 个 `pointerResolveOffsets` 也全部 < 11560。
   即：part00 内部没有一个指针指向 part01 及其之后。

3. **各 part 的内容类型互不相同**：part00 是对象堆（指针/矩阵/名字），part01 是变体名与表，
   part02 是重定位表，part03 是顶点流，part04 是 uint16 索引流。
4. **官方工具就是这么读的**：`RP6_UnpackCLI/ResourceWriter.cs` 的 `WriteMesh` 里
   `info.Parts[0]`=镜像、`info.Parts[2]`=fixups、`info.Parts[3]`=顶点、`info.Parts[4]`=索引，
   `info.Parts[1]` 官方自己也没用（DL1 路径直接 `WriteBinary` 原样落盘）。
5. **拼接不成 .msh**：把 5 个 part 直接拼成 38834 字节喂给官方 `Mesh.IO.MshReader.MshLoad()`，
   抛 `Not a valid .MSH file.`。松散 `.msh` 是另一种 chunk 格式（chunk id `MSH` = 0x48534D，
   `FChunk{Id,Version,ChunkSize,DataSize}` 16 字节头，chunk 类型 `MSH_NODE=3`/`MSH_MESH=256`/
   `MSH_VERTICES=257`/... ），在 5 个 part 里搜不到 `MSH` magic。
6. **容器层证据**：RP6 的逻辑资源由若干 physical entry 组成，每个 entry 有自己的 type；
   `EResType` 里 Mesh=16 / MeshFixups=17 / Skin=18 / VertexData=240 / IndexData=241。
   `common_mesh_inventory.csv` 里每个 mesh 恰好 5 个 part。

> 结论对下游的意义：改网格 = 分别改 part00 / part03 / part04 三个 part，
> **不能**把它们当成一个文件去做「整体字节偏移编辑」。

---

## 2. 结构图

### 2.1 part00 —— type 0x10 Mesh（Chrome "compact mesh" 镜像）

`5081_wn_short_sword_c_part00.bin`（11560 B）实测偏移：

| 偏移 | 长度 | 含义 |
|---|---|---|
| 0x00 | 96 | 12 × u64 指针槽（对象堆内的 64 位指针，**存的是目标偏移 + 1**；0 = null） |
| 0x00 | 8 | `m_UniqueName` → 网格名对象（本例 129 → 名字串在 0x80） |
| 0x08 | 8 | `m_Nodes` → 节点（骨骼）数组（本例 161 → 数组在 0xA0） |
| 0x10 | 8 | `m_SurfaceParams` → surface id 数组（本例 10617 → 数组在 0x2970） |
| 0x18 | 8 | `m_MaterialsDatabase` → `MeshMaterial`（本例 10625 → 0x2980） |
| 0x20–0x40 | 40 | `m_MorphNames` / `m_CollTree0..2` / `m_AnimScriptName`（本例全 0） |
| 0x48 | 8 | `m_MorphPresets` → 字符串（本例 11483 → 0x2CDA `weapon_stick.scr`） |
| 0x50 | 8 | `m_MeshEntity`（本例 11505 → 0x2CF0） |
| 0x58 | 8 | 未知指针（本例 11545 → 0x2D18） |
| 0x60 | 4 | 未知，本例 0xFFFFFFFF |
| 0x64 | 4 | `m_NodesCount` = 7 |
| 0x68 | 4 | `m_RootsCount` = 1 |
| 0x6C | 4 | `m_SurfacesCount` = 2 |
| 0x70 | 4 | `m_EntityCount` = 0 |
| 0x74–0x7F | 12 | 未知（本例 0,0,1） |
| 0x80 | 变长 | 网格名，**NUL 结尾 + 补零到 16 字节对齐**（不是定长！见 §2.5） |
| 0xA0 | 7 × 208 = 1456 | 节点数组 `MeshEntityInFile`（骨骼） |
| 0x650 | 变长 | 骨骼名等字符串堆（`holder` 0x650、`dtrailend1` 0x657、`dtrailstart1` 0x662、`oh_box01` 0x66F、`oh_box02` 0x678、`body` 0x681、`pierce` 0x2977） |
| 0x2970 | 8 | surface id 数组：u32 ×2 = `[18, 17]`（Canvas / Metal） |
| 0x2980 | 16 | `MeshMaterial{u64 m_MaterialSlot; u16 m_SurfaceCount=2; u16 m_MaterialCount=16; u32 unk=0}` |
| 0x2988 | 16 × 24 = 384 | 材质槽数组 `MaterialSlot`（每个：`u64 材质名指针` + 4 × u32） |
| 0x2B08 | 变长 | **材质名表**：16 条 NUL 结尾字符串，连续排列（`wn_short_sword_c.mat`、`shadow_caster.mat`、…） |
| 0x2CF0 | — | `m_MeshEntity` 指向的对象（class 0xa0000012） |
| 0x2D18 | — | 未知指针目标（class 0xa0000014） |

**节点记录 `MeshEntityInFile`（208 字节）**：

| 偏移 | 长度 | 字段 |
|---|---|---|
| +0x00 | 48 | `m_LocalTM`（3×4 float 矩阵） |
| +0x30 | 48 | `m_BoneInitTM`（3×4 float 矩阵，骨骼绑定逆矩阵） |
| +0x60 | 24 | `m_Bounds`（Aabb：origin 3×f32 + span 3×f32） |
| +0x78 | 8 | `m_Name` → **骨骼名**（NUL 结尾字符串指针） |
| +0x80 | 8 | `m_Unknown1` |
| +0x88 | 8 | `m_NodeFormat` → LOD/顶点格式描述对象 |
| +0x90..+0xB7 | 40 | 5 个 u64 指针（未知/碰撞树等） |
| +0xC0 | 4 | `m_Flags` |
| +0xC4 | 2 | `m_NodeIdx` |
| +0xC6 | 2 | `m_Parent`（父节点索引） |
| +0xC8 | 1 | `m_Type`（1=Mesh / 2=MeshVBlend / 4=Helper / 8=Bone / 16=Hull / 32=Light / 64=Camera） |
| +0xC9 | 1 | `m_LodsCount` |
| +0xCA | 2 | `m_ChildrenCount` |
| +0xCC | 4 | `m_Unknown7` |

### 2.2 part02 —— type 0x11 MeshFixups（part00 的重定位表）

| 偏移 | 长度 | 含义 |
|---|---|---|
| 0x00 | 4 | `memorySize` = 被重定位镜像（part00）的字节长度 = 11560 |
| 0x04 | 4 | `numResolves` = 40 |
| 0x08 | 4 | `numVisibleResolves` = 1 |
| 0x0C | 40 × 12 | `CWObjectResolve{int32 offset; uint32 class_id; uint32 num_elements;}` 数组 |
| 0x1EC | 4 | `numPointerResolves` = 39 |
| 0x1F0 | 39 × 4 | 需要重定位的 u64 指针槽在 part00 中的偏移（0,8,16,24,72,80,88,280,488,…,11504） |

`class_id` 是 Chrome 对象类号（0xA0000000 起）：0xA0000000=字符串、0xA0000001=mesh 根对象、
0xA0000002=节点数组、0xA0000003=空名、0xA0000004=LOD/顶点格式对象、0xA0000005/0xA0000006=
surface 相关、0xA0000011=surface id 数组、0xA0000014=材质数据库、0xA0000015=材质槽数组。
`num_elements` 是对象内元素个数（例如 0xA0000002/7 = 7 个节点，0xA0000015/16 = 16 个材质槽）。

### 2.3 part03 —— type 0xF0 VertexData（顶点流）

纯字节流，**stride 随网格的顶点布局变化**。全语料（5759 个网格）实测到的 stride 分布：

| stride | 出现次数(共 5759) | 说明 |
|---|---|---|
| 20 | 3676 | 位置为 3 × float16 |
| 32 | 1172 | `DlVertex32`：pos 3×f32 + quat 4×i16 + uv0 2×f16 + uv1 2×f16 + weights 4×u8 |
| 40 | 674 | 另一种带法线/UV 的布局 |
| 64 | 113 | 角色/场景网格用 |
| 48 | 58 | |
| 24 | 49 | |
| 28 | 12 | |
| 36 | 3 | |
| 0 | 2 | 该网格没有顶点 part（只有骨骼） |

本例：`5081_wn_short_sword_c` part03 = 20800 B，stride 32 → **650 个顶点**；
`0426_wn_short_sword_c_hq` part03 = 403680 B，stride 48 → 8410 个顶点。

### 2.4 part04 —— type 0xF1 IndexData（索引流）

uint16 数组，每 3 个一个三角形。`5081_wn_short_sword_c`：3738 B = 1869 个 u16 → **623 个三角面**；
`0426_wn_short_sword_c_hq`：97258 B = 48629 个 u16（= 16209 三角形 + 2 个余数，说明该 part 里还
混有非索引数据或尾块，需要进一步确认）。

### 2.5 对齐与字符串规则（重要）

- **对象按 16 字节对齐**。名字串不是定长字段：`wn_short_sword_c.msh`（19 字符 + NUL = 20 B）从 0x80
  排到 0x94，后面的对象从 0xA0 开始；`0x2_lod2.msh`（11 字符 + NUL = 12 B）从 0x80 到 0x8C，
  下一个对象从 0x90 开始。**所以不能按固定长度跳过名字**。
- 所有字符串都是 **NUL 结尾的 ASCII**（本样本里没有 UTF-16）。
- 指针值 = 目标对象偏移 **+1**（0 表示 null）。官方工具把 raw 指针减 1 转成偏移：
  `var targetOffset = raw is 0 or 0xFFFFUL ? -1L : (long)(raw - 1);`

---

## 3. 哪些区块绝对不能动

| 区块 | 位置 | 原因 |
|---|---|---|
| **骨骼/蒙皮数据** | part00 节点数组（208 B/节点）里的 `m_Name`、`m_LocalTM`、`m_BoneInitTM`、`m_Parent`、`m_NodeIdx`、`m_Type`、`m_LodsCount`、`m_ChildrenCount` | 引擎按父/子层级和绑定矩阵做蒙皮；改名字＝换骨骼，改矩阵＝错位，改 parent＝断链 |
| **part00 里的 64 位指针** | 0x00–0x5F 以及节点/材质/表面结构内的指针槽 | 它们是对象堆的重定位目标；一个指错就会把整个对象图解析坏 |
| **part02 整段（fixups）** | part02 全部 | 它是 part00 的重定位表（memorySize + 39 个指针槽 + 40 条 resolve）。part00 长度或对象数量一变，fixups 必须同步改，否则引擎加载即崩 |
| **材质名表** | part00 的 `MeshMaterial` + 材质槽数组 + 材质名字符串 | 材质是 **按名字** 绑定的（游戏里 materialsData 按名匹配）；改名＝换材质，改数量要同步 `m_MaterialCount` 与数组长度 |
| **顶点属性段** | part03 整段 | 含位置/法线/UV/四元数/骨骼权重；stride 由顶点布局决定，改一个字节就会错位 |
| **part01 整段** | part01 | 变体（材质变体 / 皮肤）表，语义未定，**不要动** |

## 4. 哪些是「几何数据」（相对安全可改）

| 区块 | 位置 | 备注 |
|---|---|---|
| 三角形拓扑 | part04（uint16 索引） | 改这里＝改面数/连边；索引值必须 < 顶点数 |
| 顶点坐标 | part03 的位置字段（每 stride 的头 3 个 f32 或 f16） | 保持 stride 与顶点总数不变即可；NaN payload / half 精度位型必须原样保留，否则逐字节校验会失败 |
| AABB | 节点记录 +0x60 | 改了要保证包围盒仍然包住几何，否则会被视锥剔除 |

---

## 5. 本阶段结论（生死实验）

**DL1 的 RP6 打包网格可以被无损解析并重新序列化。**

- `tools/msh/msh_io.py`：纯标准库解析 + 序列化（结构化字段 + 未理解区域按原始字节保留）。
- `tools/msh/roundtrip.py`：`python roundtrip.py <part_dir> <name_prefix>` 打印每个 part 的原/新 SHA256。
- 全语料实测：**5759 个网格 × 5 个 part = 28795 个 part，全部逐字节相同**
  （`rp6out_cm/Mesh` 5217 个 + `rp6out_weapons/Mesh` 542 个）。

### 尚未解决的问题（不影响无损往返，但影响「改几何」）

1. **part01 的确切语义**未解出（已确认是变体/皮肤表：里面是 `craft_a`…`craft_h`、`Default`、
   `golden`、`Nighthunter`、`<mesh>_blood_1` 这类材质变体名 + 一张定长表）。
2. **part00 里 LOD/顶点格式对象（class 0xA0000004）的字段语义**未完全解出：
   已知 `+0x20` 处的 u16 等于 surface 数量，`+0x08/+0x10/+0x18` 是三个指针；
   **顶点数没有以整数形式出现在 part00 里**（在 part00 里搜 650/623/1869 等均无命中），
   顶点数是由 part03 长度 ÷ 顶点 stride 得到（stride 由索引上界与坐标合理性联合推断）。
3. **顶点布局表**未完整建立：目前只有 stride 20/32 可完全解释；
   24/28/36/40/48/64 字节布局的字段组成仍待解。

---

## 附：松散 `.msh`（另一种格式，本阶段不涉及）

`rp6tool/Mesh.dll` 读的是 **松散 .msh**：chunk 流，`FChunk{Id(u32), Version(u32), ChunkSize(u32),
DataSize(u32)}` 16 字节头，根 chunk id = `MSH` = 0x48534D；chunk 类型 `MSH_NODE=3`、
`MSH_MESH=256`、`MSH_VERTICES=257`、`MSH_NORMALS=258`、`MSH_UV0=288`、`MSH_INDICES=320`、
`MSH_SURFACES=336`、`MSH_MATERIALS=1280`、`MSH_METAINFO=2304` 等。
**包里的网格不是这个格式**（5 个 part 里搜不到 `MSH` magic，官方 reader 也拒绝读拼接结果）。
