# DL1 编译后模型容器格式：`.msh_obj`（RP6L 小包）

> 本文描述 `<REPO_ROOT>/tools/rp6/` 下工具所实现的容器格式。
> 全部结论来自 **工坊发布的 1684 个真实 `.msh_obj`** 的逐字节解析 + **官方 `RP6.dll` 反射** +
> **官方开源实现**（`https://github.com/12brendon34/Dying-Light-ResourcePack-Tools`，commit `963528a3`，
> 路径 `RP6/Format/ResourceDataPack/*.cs` 与 `RP6/IO/Rp6Processor.cs`）。

---

## 0. 一句话结论

DL1 的「编译后模型」不是 `.msh`，而是 **`<name>.msh_obj`**：一个 **RP6L 格式的 rpack 容器**，
里面装 **一个 `_MESH_` 逻辑资源（5 个 part）+ 一个 `_BUILDER_INFORMATION_` 边车**。

---

## 1. 文件布局

所有整数都是 **小端**；4 个结构体都是 `[StructLayout(LayoutKind.Sequential, Pack = 1)]`，
与官方 `RP6.dll` 反射出的尺寸完全一致：

| 结构体 | 官方 `Marshal.SizeOf` | 字段 |
|---|---|---|
| `MainHeader` | 36 | `Magic[4]` `Version` `Flags` `PhysResCount` `PhysResTypeCount` `ResourceNamesCount` `ResourceNamesBlockSize` `LogResCount` `SectorAlignment`（8 × u32） |
| `ResourceTypeHeader` | 20 | `Bitfields` `DataFileOffset` `DataByteSize` `CompressedByteSize` `ResourceCount`（5 × u32） |
| `ResourceEntryHeader` | 16 | `Bitfields` `DataOffset` `DataByteSize`（u32） `CompressedByteSize` `ReferencedResource`（i16 × 2） |
| `LogicalResourceEntryHeader` | 12 | `Bitfields` `FirstNameIndex` `FirstResource`（3 × u32） |

### 1.1 字节偏移表（以真实样本 `site_-2x0.msh_obj`（6517 B）为例）

| 偏移 | 长度 | 内容 |
|---|---|---|
| `0x0000` | 4 | Magic `"RP6L"` |
| `0x0004` | 4 | Version = 1 |
| `0x0008` | 4 | Flags |
| `0x000C` | 4 | PhysResCount = 6 |
| `0x0010` | 4 | PhysResTypeCount = 6 |
| `0x0014` | 4 | ResourceNamesCount = 2 |
| `0x0018` | 4 | ResourceNamesBlockSize = 17 |
| `0x001C` | 4 | LogResCount = 2 |
| `0x0020` | 4 | SectorAlignment = 1 |
| `0x0024` | 6 × 20 = 120 | ResourceTypeHeader[6] |
| `0x009C` | 6 × 16 = 96 | ResourceEntryHeader[6] |
| `0x00FC` | 2 × 12 = 24 | LogicalResourceEntryHeader[2] |
| `0x0114` | 2 × 4 = 8 | u32 namesIndices[2] |
| `0x011C` | 17 | namesBlock（ASCII，NUL 分隔） |
| `0x012D` | … | 类型段数据，按 type header 顺序**连续**排布 |

**头部区总长** = `36 + 20·PhysResTypeCount + 16·PhysResCount + 12·ResourceNamesCount
+ 4·ResourceNamesCount + ResourceNamesBlockSize`。
本例 = 36 + 120 + 96 + 24 + 8 + 17 = **301 = 0x12D** = 第一个段的 `DataFileOffset`。

> **易错点**：**逻辑资源头的个数是 `ResourceNamesCount`，不是 `LogResCount`**。
> 官方 `Rp6Processor.Process()` 用 `ResourceNamesCount` 同时决定「逻辑头数组」和「名字下标数组」的长度，
> `LogResCount` 只是被读出来没用。本容器里两者恒相等（都=2），所以看不出区别，但解析器必须按官方来。

---

## 2. 字段语义（实测）

### 2.1 MainHeader

| 字段 | 含义 | 实测取值 |
|---|---|---|
| `Magic` | 固定 `"RP6L"` | `RP6L` |
| `Version` | 容器版本 | 恒为 `1` |
| `Flags` | **平台标志** | `assets_pc` → `0x00000000`；`assets_linux` → `0x60000000`（1684/1684 完全相关，无例外） |
| `PhysResCount` | 物理资源条目数 | 正常网格 = 6；编译失败的空壳 = 1 |
| `PhysResTypeCount` | 类型段数 | 正常网格 = 6；空壳 = 1 |
| `ResourceNamesCount` | 逻辑资源数 **且** 名字条数 | 正常 = 2；空壳 = 1 |
| `ResourceNamesBlockSize` | 名字区字节数 | 变长 |
| `LogResCount` | 官方读取但不使用的字段 | = `ResourceNamesCount` |
| `SectorAlignment` | 恒为 `1` | 1 |

> 大游戏 rpack（`weapons_PC.rpack` 等）里 `Flags = 0x00000001`，与 `.msh_obj` 的平台标志**不是同一个语义**，
> 不要混用。

### 2.2 ResourceTypeHeader（每个「类型段」一条）

| 字段 | 含义 |
|---|---|
| `Bitfields & 0xFF` | **RP6 资源类型 id**（`_MESH_`=0x10、`_MESH_FIXUPS_`=0x11、`_SKIN_`=0x12、`_VERTEX_DATA_`=0xF0、`_INDEX_DATA_`=0xF1、`_BUILDER_INFORMATION_`=0xFF） |
| `Bitfields >> 8` | 类型标志。实测：`0x02000000` = 该段被压缩（大 rpack 里置位，`.msh_obj` 里恒为 0）；`0x10000000` 仅 `_SKIN_` 有 |
| `DataFileOffset` | 该段数据在文件中的**绝对**起始偏移（DL1 = 字节，不是条目下标） |
| `DataByteSize` | 该类型在文件里占用的总字节数 |
| `CompressedByteSize` | >0 表示该段被压缩（zlib 或 LZMA）；此时 `DataFileOffset` 指向压缩块，`DataByteSize` 是解压后大小 |
| `ResourceCount` | `(版本号 << 16) | 该类型的物理条目数` |

**`ResourceCount` 的高 16 位 = 资源格式版本号**，与 `.dep` 里的 `ResVersion()` 完全一致：

| 类型 | 版本 | 条目数（单网格包） |
|---|---|---|
| `_SKIN_` (0x12) | 8 | 1 |
| `_MESH_` (0x10) | 15 | 1 |
| `_MESH_FIXUPS_` (0x11) | 15 | 1 |
| `_VERTEX_DATA_` (0xF0) | 1 | 1 |
| `_INDEX_DATA_` (0xF1) | 1 | 1 |
| `_BUILDER_INFORMATION_` (0xFF) | 1 | 1 |

### 2.3 ResourceEntryHeader（每个 part 一条）

| 字段 | 含义 |
|---|---|
| `Bitfields & 0xFF` | 所属**类型段下标**（指向 ResourceTypeHeader 数组的下标） |
| `Bitfields >> 16` | 物理条目标志。实测：网格 part 恒为 `0x0001`，builder 边车恒为 `0x0000` |
| `DataOffset` | 在所属段内的相对偏移（DL1 = 字节）。实测全部为 0 |
| `DataByteSize` | 本 part 的真实字节数 |
| `CompressedByteSize` | 恒为 0 |
| `ReferencedResource` | 恒为 0 |

**part 的绝对位置** = `types[section].DataFileOffset + entry.DataOffset`。

### 2.4 LogicalResourceEntryHeader（每个逻辑资源一条）

| 字段 | 含义 |
|---|---|
| `Bitfields >> 16 & 0xFF` | 逻辑资源类型 id（0x10 = `_MESH_`，0xFF = `_BUILDER_INFORMATION_`） |
| `Bitfields & 0xFF` | 本逻辑资源包含的 part 数 |
| `FirstNameIndex` | 名字区里的偏移 |
| `FirstResource` | 第一个 part 的**物理条目下标**；后续 part 依次 +1 |

### 2.5 names 区

* 一串 **NUL 结尾的 ASCII** 字符串，紧挨着排。
* `namesIndices[i]` = 第 i 个逻辑资源的名字在名字区里的字节偏移。
* 实测排列顺序：**与逻辑资源数组相反**（逻辑[0]=builder 名字 `_MESH_`，逻辑[1]=网格名，
  名字区里却是「网格名 NUL _MESH_ NUL」）。
* builder 逻辑资源的名字恒为 `_MESH_`（即类型名本身，不是文件名）。

---

## 3. 固定顺序（1684/1684 无例外）

**类型段数组（ResourceTypeHeader）的顺序**：

    [0] 0x12 _SKIN_
    [1] 0x10 _MESH_
    [2] 0x11 _MESH_FIXUPS_
    [3] 0xF0 _VERTEX_DATA_
    [4] 0xF1 _INDEX_DATA_
    [5] 0xFF _BUILDER_INFORMATION_

**物理条目数组（ResourceEntryHeader）的顺序**：

    [0] builder 边车   -> section 5
    [1] _MESH_         -> section 1
    [2] _SKIN_         -> section 0
    [3] _MESH_FIXUPS_  -> section 2
    [4] _VERTEX_DATA_  -> section 3
    [5] _INDEX_DATA_   -> section 4

**逻辑资源数组的顺序**：`[0] _BUILDER_INFORMATION_(1 part)`、`[1] _MESH_(5 parts)`。

即：**`_MESH_` 逻辑资源的 5 个 part 顺序恒为
`_MESH_ → _SKIN_ → _MESH_FIXUPS_ → _VERTEX_DATA_ → _INDEX_DATA_`**。

> 这与游戏本体 `common_meshes_PC.rpack` 里的 `wn_short_sword_c` 完全一致（实测）：
> part[0]=0x10/11560、part[1]=0x12/2084、part[2]=0x11/652、part[3]=0xF0/20800、part[4]=0xF1/3738。

---

## 4. `_BUILDER_INFORMATION_` 边车

段内容 = `"+" + 网格名 + "\n" + NUL` + **零填充到 16 字节倍数**；
物理条目声明的 `DataByteSize` = `len("+" + 网格名 + "\n")`（**含换行、不含结尾 NUL**）。

实测样本（SHA256 逐一核对通过）：

| 文件 | 边车内容 | 声明长度 | 段长度 |
|---|---|---|---|
| `particles_128` | `+particles_128 NUL` | 15 | 16 |
| `site_-2x0` | `+site_-2x0 NUL` + 4×00 | 11 | 16 |
| `newterrain_-5x7` | `+newterrain_-5x7 LF` + 15×00 | 17 | 32 |
| `terrain_buildterrain_11` | `+terrain_buildterrain_11 LF` + 7×00 | 25 | 32 |

---

## 5. 配套的 `*.msh_obj_dep`

纯文本，ASCII，官方编译器写在与 `.msh_obj` 同名 + `_dep` 的文件里。
真实样本（`site_-2x0`）：

    Version(106)
    ResPackVersion(1)
    Source("data/maps/site/terrain/patches/site_-2x0.msh", "1DD12DA6B4E5890")  // 2026-07-13, 15:15:20:345
    Dependency("site_-2x0.ascr", "0")  // 1601-01-01, 0:0:00:000
    ...
    UsedFile("site_t2_0040aaa&0008.dmt", "1DD12DA63251CD0")  // 2026-07-13, 15:15:06:653
    ResVersion("_SKIN_", 8, 84)
    ResVersion("_MESH_", 15, 5248)
    ResVersion("_MESH_FIXUPS_", 15, 380)
    ResVersion("_VERTEX_DATA_", 1, 320)
    ResVersion("_INDEX_DATA_", 1, 168)
    ResVersion("_BUILDER_INFORMATION_", 1, 16)
    Meta("nodes","1")
    Meta("lods","2")
    Meta("vertices_bytes","320")
    Meta("indices_bytes","168")
    Meta("colltree_bytes","4416")
    Meta("mesh_bytes","5248")
    Meta("skins_bytes","84")
    Meta("surface_params","1")
    Meta("hull_faces","2178")
    ...

**关键对应关系（已用 1684/1684 个样本验证，0 不一致）**：

* `ResVersion("<TYPE>", <版本>, <大小>)` 的 `<版本>` **等于** `ResourceTypeHeader.ResourceCount` 的高 16 位；
  `<大小>` **等于** `ResourceTypeHeader.DataByteSize`。
* `Meta("mesh_bytes")` / `Meta("skins_bytes")` / `Meta("vertices_bytes")` / `Meta("indices_bytes")`
  取的是**物理条目**的 `DataByteSize`（个别样本里比段大小少几个字节，见 `7）。

---

## 6. 官方 DLL 字段对照

本仓库 `tools/rp6/msh_obj.py`（纯 Python）与官方 `RP6.dll` 的字段一一对应：

| 官方 `RP6.dll` | 本仓库 `msh_obj.py` |
|---|---|
| `RP6.Format.ResourceDataPack.MainHeader` | `MainHeader` |
| `RP6.Format.ResourceDataPack.ResourceTypeHeader` | `ResourceTypeHeader` |
| `RP6.Format.ResourceDataPack.ResourceEntryHeader` | `ResourceEntryHeader` |
| `RP6.Format.ResourceDataPack.LogicalResourceEntryHeader` | `LogicalResourceEntryHeader` |
| `RP6.Format.ResourceDataPack.EResType.Type` | `msh_obj.T_MESH` 等常量 |
| `RP6.IO.Rp6Processor.Process()` | `Rp6lFile.parse()` + `Rp6lFile.logical_resources()` |
| `RP6.Format.CompactMesh.MeshFileInFile` | `tools/msh/msh_io.py` 的 `MeshHeader` |
| `RP6.Format.CompactMesh.MeshFixups` | `tools/msh/msh_io.py` 的 `MeshFixups` |

`tools/rp6/rp6_reflect.ps1` 用 `[System.Reflection.Assembly]::LoadFrom()` 加载官方 `RP6.dll`
并把上述结构体逐字段读出来（可 `-Json` 输出），是本项目的**验收基准**。

**逐字段比对结果**：7 个文件（5 个真实样本 + 本仓库生成的 2 个），
Python 解析器与官方 `RP6.dll` 的 **每一个字段、每一个 part 的长度与 SHA256** 完全一致，0 差异。

---

## 7. 已知 / 未定项（诚实清单）

1. **压缩**：官方 `RP6.dll` 支持「整段 zlib 或 LZMA 压缩」（`CompressedByteSize > 0`）。
   **1684 个 `.msh_obj` 样本无一使用压缩**，全部 `CompressedByteSize = 0`。
   本仓库的写入器**只写不压缩**，并且写入时把类型头 `Bitfields` 的 `0x02000000` 位置 0
   （与真实样本一致）。**游戏是否接受不压缩的段，未在游戏内实测**。
2. **段尾多余字节**：个别样本的段比物理条目大几个字节（例：`newterrain_-5x7` 的
   `_MESH_` 段 5280 B vs part 5272 B、`_INDEX_DATA_` 段 5212 B vs part 5210 B），
   多出来的全是 0 字节。本仓库写入时**段长严格等于 part 长度**（真实样本中也是绝大多数如此）。
   原因未查明，疑为原始包里切出来的余量。
3. `_BUILDER_INFORMATION_` **是否必需**：官方 `Rp6Processor` 用它来判定「这是 DL1 而不是 DL2」
   （`DetermineChromeVersionAlt`：只要逻辑资源里有 type 0xFF 就认为是 DL1）。
   反过来说，没有它官方读出来 `isDyingLight1 = false`。**因此本仓库一律写入它。**
4. **大小上限**：未查到硬上限；最大真实样本 180,758 B；官方读取器对偏移与长度都做越界检查。
   `CompressedByteSize` 是 `i16`，所以单个压缩段最大 32767 字节（未压缩段用 u32）。
5. **物理条目 `Bitfields` 高 16 位**：`.msh_obj` 里恒为 0x0001（网格 part）/ 0x0000（builder），
   而大 rpack 里是 0x13D9。这两组值的含义**未完全解出**，写入器照抄 `.msh_obj` 的实测值。
6. `Meta` 里的 `colltree_bytes` / `hull_*` / `geom_*` / `surface_params` 与
   `Dependency()` / `UsedFile()` 行：地形网格有，武器网格没有；
   本仓库生成的 `.dep` 只写 `ResVersion` 与 6 条 `Meta`，`<mesh>.scr` 之类的依赖没写。
7. **网格名与材质名仍指向原版武器**：本仓库只做**容器层**，不碰 part00 里的对象堆。
   目标包 `MGR_HF_Blade.msh_obj` 的 part00/part01/part02 与原版 `wn_short_sword_c` **逐字节相同**
   （见验收报告），因此 part00 里的网格名仍是 `wn_short_sword_c.msh`、材质仍是
   `wn_short_sword_c*.mat`。要让游戏按新名字绑定材质，还需要改 part00 的字符串堆
   （那是 `tools/msh/transplant.py` 的活，不在本次任务范围内）。

---

## 8. 工具

| 文件 | 作用 |
|---|---|
| `msh_obj.py` | RP6L 容器的解析 + 写入（纯标准库） |
| `build_msh_obj.py` | CLI：5 个 part → `.msh_obj` + `.msh_obj_dep` |
| `verify_msh_obj.py` | 验收：打印容器字段 + 解出节点/骨骼/材质/顶点数/索引数/三角面数 |
| `rp6_reflect.ps1` | 用**官方 `RP6.dll`** 反射读同一批文件（验收基准） |
