# DL1 大型 `.rpack` 的压缩段格式（`common_meshes_PC.rpack` 等）

> 本文描述 `mods/dl1-mgrr-hf-blades/tools/rp6/rpack.py` 所实现的**带压缩**的 RP6L 容器。
> 小包（`.msh_obj`）的格式见 `FORMAT_MSH_OBJ.md`；两者头部结构完全相同，
> 差别只在于**大 rpack 的每个数据段都被压缩**。
>
> 全部结论来自：
> 1. 对 `<DYING_LIGHT_DIR>/DW/Data/common_meshes_PC.rpack`
>    （173,548,727 B，只读）的逐字节解析；
> 2. 官方开源实现 `https://github.com/12brendon34/Dying-Light-ResourcePack-Tools`
>    （commit `963528a3`，`RP6/IO/Rp6Processor.cs`）；
> 3. 官方程序集 `RP6.dll` 反射（`tools/rp6/rp6_reflect.ps1`）做交叉验收；
> 4. **整包无损往返实测**：解压 → 原样重压缩 → 写回后 SHA256 与原文件完全相同。

---

## 0. 一句话结论

**压缩段就是普通 zlib 流（RFC1950），用 `zlib.compress(data, 9)` 就能字节级复现原包的压缩块。**

---

## 1. 压缩层的实测结论

### 1.1 怎么判断一个段是不是压缩段

`ResourceTypeHeader.CompressedByteSize > 0` 即为压缩段；此时

| 字段 | 含义 |
|---|---|
| `DataFileOffset` | 压缩块在文件中的**绝对字节偏移** |
| `CompressedByteSize` | 压缩块的**字节长度** |
| `DataByteSize` | **解压后**的长度 |

### 1.2 压缩算法 = zlib

本包 5 个压缩段的**头两个字节都是 `78 DA`**：

* `CMF = 0x78`：低 4 位 `= 8`（CM = deflate），CINFO = 7（窗口 32 KB）；
* `FLG = 0xDA`：FLEVEL = 3（最高压缩档），FDICT = 0；
* `(CMF << 8) + FLG = 0x78DA = 30938`，`30938 % 31 == 0` ✔ 符合 zlib 头校验。

官方 `Rp6Processor` 正是用这个判据 sniff：先试 zlib，不匹配才退到 LZMA。
**本包 6 个段里没有任何一个走 LZMA 分支**（`Ecng.Lzma.dll` 存在于上游工具目录，
只是因为那份 C# 实现同时依赖 zlib 和 LZMA 两个库）。

### 1.3 压缩参数（**唯一解，已验证**）

| 参数 | 值 | 依据 |
|---|---|---|
| 算法 | zlib / deflate | `78 DA` 头 + 解压长度精确等于 `DataByteSize` |
| 压缩级别 | **9** | 见下方试压表 |
| windowBits | 15 | 级别 9 的默认窗口 |
| memLevel | 8 | 试压表里 memLevel=9 会改变输出 |
| strategy | 默认（`Z_DEFAULT_STRATEGY`） | 其它 strategy 得不到原字节 |

试压表（`_MESH_FIXUPS_` 段，压缩块 527,690 B / 解压后 3,021,084 B）：

| level | 输出长度 | 与原块 |
|---|---|---|
| 6 | 545,659 | ✘ |
| 7 | 537,925 | ✘ |
| 8 | 529,481 | ✘ |
| **9** | **527,690** | **✔ 完全相同** |
| 9 + memLevel 9 | 529,571 | ✘ |

Python `zlib.compress(payload, 9)` 在本机 zlib 1.2.11 下与原块**逐字节相同**，
5 个压缩段全部如此。

### 1.4 段内 part 的排布规则

解压后的段内容 = 各 part 首尾相接 + 对齐填充：

* 第 i 个 part 的起始偏移 = `align_up(上一 part 末尾, A)`；
* `A`（段对齐）**逐段不同**，实测：

| 段 | 类型 | 对齐 A |
|---|---|---|
| 0 | `_SKIN_` (0x12) | 4 |
| 1 | `_MESH_` (0x10) | 16 |
| 2 | `_MESH_FIXUPS_` (0x11) | 4 |
| 3 | `_VERTEX_DATA_` (0xF0) | 16 |
| 4 | `_INDEX_DATA_` (0xF1) | 4 |
| 5 | `_BUILDER_INFORMATION_` (0xFF) | 16 |

* 段总长度 = `align_up(最后一个 part 末尾, A)`，尾部余量字节**全为 0**；
* part 之间的对齐空隙字节**全为 0**（实测 6 段、26,083 个 part，无一例外）。

`rpack.py` 不把这些对齐值写死，而是**从文件本身推导**（在 16/8/4 里选唯一自洽的那个）。

### 1.5 共享块（alias）

* 只有 `_SKIN_` 段存在**多个物理条目指向同一块数据**：2,498 个不同块被 5,217 个条目引用，
  最多的一块被 344 个逻辑资源共用（典型是"只有一个骨骼、几个零件"的简单物体）。
* 其余各段 1:1 对应。
* 因此**替换一个 part 前必须检查它是否被共享**。
  本次目标 `wn_short_sword_c`(#5081) 的 5 个 part **全部独占**，替换不影响任何其它资源。
  `rpack.py` 对被共享的 part 采用 **copy-on-write**：在段尾新开一块给被替换的条目，
  原块留给其它使用者。

---

## 2. 头部结构（与 `.msh_obj` 完全一致）

所有整数小端；结构体 `[StructLayout(Sequential, Pack = 1)]`，与官方 `RP6.dll` 的 `Marshal.SizeOf` 一致。

| 结构体 | 官方 SizeOf | 字段 |
|---|---|---|
| `MainHeader` | 36 | `Magic[4]` `Version` `Flags` `PhysResCount` `PhysResTypeCount` `ResourceNamesCount` `ResourceNamesBlockSize` `LogResCount` `SectorAlignment` |
| `ResourceTypeHeader` | 20 | `Bitfields` `DataFileOffset` `DataByteSize` `CompressedByteSize` `ResourceCount` |
| `ResourceEntryHeader` | 16 | `Bitfields` `DataOffset` `DataByteSize` `CompressedByteSize(i16)` `ReferencedResource(i16)` |
| `LogicalResourceEntryHeader` | 12 | `Bitfields` `FirstNameIndex` `FirstResource` |

### 2.1 `ResourceEntryHeader.Bitfields` 的两个字段（大 rpack 实测）

| 位 | 含义 |
|---|---|
| 低 8 位 | **所属类型段的下标**（不是类型 id！`_MESH_` 是段 1，`_SKIN_` 是段 0，…） |
| 高 16 位 | **所属逻辑资源的下标**（#5081 的 5 个 part 都是 `0x13D9` = 5081） |

> `.msh_obj` 里这个字段高 16 位是 0x0000（builder 边车）/ 0x0001（网格 part），
> 恰好等于逻辑资源下标，是同一条规律。

### 2.2 `ResourceTypeHeader.ResourceCount`

`高 16 位 = 资源格式版本`，`低 16 位 = 该段里**不同数据块**的个数`（不是条目个数）。
例：`_SKIN_` 段版本 8、块数 2,498（条目 5,217，因为有共享）；`_MESH_` 段版本 15、块数 5,217。

---

## 3. `common_meshes_PC.rpack` 的实测头部

```
magic RP6L  ver=1  flags=0x00000001  physRes=26083  physTypes=6  names=5219  namesBlock=99233  logRes=5219  align=1
头部区总长 = 36 + 20*6 + 16*26083 + 12*5219 + 4*5219 + 99233 = 600221  (= 第 0 段的 DataFileOffset)

段0 0x12 _SKIN_             off=600221     data=2927524   comp=611328    count=2498 ver=8
段1 0x10 _MESH_             off=1211549    data=103522032 comp=44668639  count=5217 ver=15
段2 0x11 _MESH_FIXUPS_      off=45880188   data=3021084   comp=527690    count=5217 ver=15
段3 0xF0 _VERTEX_DATA_      off=46407878   data=232627200 comp=95322019  count=5215 ver=1
段4 0xF1 _INDEX_DATA_       off=141729897  data=58758512  comp=31712734  count=5215 ver=1
段5 0xFF _BUILDER_INFORMATION_ off=173442631 data=106096   comp=0         count=2    ver=1
文件大小 = 173548727
```

段在文件里**按类型头顺序连续排布**（段 i 的末尾 = 段 i+1 的开头），头部区结束后紧接第 0 段。

---

## 4. 写入一个新 rpack 时必须同步更新的字段

| 字段 | 何时变 |
|---|---|
| `ResourceEntryHeader.DataByteSize` | part 长度变了就变 |
| `ResourceEntryHeader.DataOffset` | 同一段里排在它后面的 part 全部要顺移 |
| `ResourceTypeHeader.DataByteSize` | 该段解压后总长 |
| `ResourceTypeHeader.CompressedByteSize` | 重新压缩后的长度 |
| `ResourceTypeHeader.DataFileOffset` | 后面段的压缩长度变了，后面所有段都要顺移 |
| `ResourceTypeHeader.ResourceCount` 低 16 位 | 段里数据块个数变了（copy-on-write 时 +1） |
| `MainHeader` | **不需要改**（资源数量、名字数都没变） |
| `LogicalResourceEntryHeader` | **不需要改**（类型/part 数/首条目下标都没变） |

---

## 5. 工具

| 文件 | 作用 |
|---|---|
| `rpack.py` | 大 rpack 的解析 / 解压 / 重压缩 / 写入（纯标准库） |
| `repack_common_meshes.py` | CLI：`info` / `extract` / `roundtrip` / `replace` |
| `rp6_reflect.ps1` | **官方 `RP6.dll` 反射验收基准**（`-Json` 可输出每个 part 的 SHA256） |

```bash
# 看结构
python repack_common_meshes.py info --pack common_meshes_PC.rpack --name wn_short_sword_c
# 无损往返自检（必须 SHA256 相同）
python repack_common_meshes.py roundtrip --pack common_meshes_PC.rpack --out rt.rpack
# 替换一个逻辑资源的 5 个 part
python repack_common_meshes.py replace --pack common_meshes_PC.rpack --out new.rpack \\
    --name wn_short_sword_c --part00 p0.bin --part01 p1.bin --part02 p2.bin \\
    --part03 p3.bin --part04 p4.bin
```

---

## 6. 已知 / 未定项（诚实清单）

1. **压缩参数是否唯一解**：在本机 zlib 1.2.11 下 **level 9 / wbits 15 / memLevel 8 / 默认 strategy**
   是唯一能字节级复现的组合（level 1–8 全部得到不同字节，memLevel 9 也不同）。
   但换一台 zlib 版本不同的机器（例如 zlib-ng）**不一定**还能复现同样字节 ——
   deflate 的输出既依赖参数也依赖实现。本包的往返测试是在 zlib 1.2.11 上通过的。
2. **未验证游戏内加载**：新包结构自洽、官方 `RP6.dll` 能完整解出 26,083 个 part，
   但**没有在游戏里实测过**（沙箱里不启动游戏）。
3. **`_MESH_` part 内部的计数**：`part00` 里存着该网格自己的顶点/surface 计数
   （`wn_short_sword_c` 原值 647 / 2 / 1575 / 294）。换了新的顶点/索引数据后，
   这些计数应当同步改成 1886 / 2 / 4662 / 0；本次交付了「照抄原 part00」和「改过计数」两版，
   由使用者按游戏表现选择。
4. **段对齐值 A 的来源**：实测是 4/8/16 三档里的某一档，逐段不同，但**没有找到**
   官方对它的定义；本实现按文件自身推导，不写死。
5. **`ResourceEntryHeader.ReferencedResource`**：本包里恒为 0，语义未解。
6. **`_BUILDER_INFORMATION_` 段**（0xFF）：本包里 2 个条目、106,096 B，
   是整包级边车（不是每个网格一个），本次未改动。
7. **LZMA 分支未实现**：官方 reader 支持，但本包没用到；`rpack.py` 只实现 zlib，
   遇到非 zlib 的压缩段会直接报错而不是猜。
