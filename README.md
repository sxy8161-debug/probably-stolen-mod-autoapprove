# 深空当铺 · 模组免审阅自动加载

> Probably Stolen（深空当铺）的模组默认加载补丁。
> 启动游戏就加载全部模组，不用再逐个点「审阅并启用」。

[English README](README.en.md)

---

## 这玩意解决什么

游戏对模组有两道人工关卡：

1. **批准记录**：每个模组要在这台电脑上被「审阅并启用」过一次才会加载。记录存在存档目录的 `SaveFile.es3` 里（`modTrustStore` / `modTrust` / `modTrustMac`），带一串跟**本机设备 ID** 绑定的校验串。Steam 云同步把这份存档在几台设备之间来回覆盖，校验串一对不上，游戏就把**全部**批准记录清空 —— 日志里那句：

   ```
   [ModLoader] audit: trust store signature did not match; approvals discarded
   ```

2. **启用列表**：模组还得在「启用列表」（存档字段 `modOrder`）里才不会掉。新订阅的模组从不自己进去。

这个脚本把这两道都拆了，结果就是：所有模组，包括刚订阅、从没点过的，启动即加载。

## 用起来

需要 **Python 3.8+**，不用装别的。Windows 上没 Python 的话脚本会告诉你去哪下。

### Windows（最省事）

双击 **`run-windows.bat`**，看它输出的结果，按任意键关窗。就这样。

### Linux / macOS / Steam Deck / DroidDeck

```bash
sh fix.sh
```

### 命令行（都一样）

```bash
python patch_mods.py                       # 打补丁（自动找 Steam 库里的游戏）
python patch_mods.py --check               # 只检查，不改任何文件
python patch_mods.py --revert              # 还原官方文件（有备份时）
python patch_mods.py --game "D:\SteamLibrary\steamapps\common\Probably Stolen"
```

**打之前把游戏完全退出**（不是最小化）。脚本会自己检测，跑着就拒绝执行。

### 每次游戏更新之后

Steam 会把 `Assembly-CSharp.dll` 换回官方版，补丁随之失效 —— 表现就是又要「审阅并启用」。**再跑一次脚本即可**。

脚本不是按固定文件偏移打的，它先解析 .NET 元数据、找到方法体、校验原始字节，再替换。所以小的版本更新通常能自己适配，不用等我改。如果真的打印「结构变了」，拿输出开个 issue。

## 它改了什么

只改 `Probably Stolen_Data/Managed/Assembly-CSharp.dll` 里三个方法的 IL 字节，不删文件、不动存档、不加新 DLL：

| 补丁 | 位置 | 原始 | 改后 | 效果 |
|---|---|---|---|---|
| A | `ModTrust.EnsureLoaded` | `brfalse.s`（签名不符 → 跳去清空记录） | `pop; nop` | 校验不符也不清空已有批准 |
| B | `ModLoader.EvaluateTrust` | `State = 1; Load = false; return`（无记录 → 未批准） | `br` 跳到「已批准」分支 | 没批准记录也按已批准处理 |
| C | `ModLoader.IsModEnabled` | `return EnabledMods.Contains(id)` | `return true` | 所有模组一律视为已启用 |

改的是 IL，跟 CPU 架构无关，所以同一套脚本在 Windows、Steam Deck（Proton）、DroidDeck（ARM64 + FEX）上都能用 —— 跑的都是同一个 Windows 构建。

原文件自动备份为同目录的 `Assembly-CSharp.dll.modfix.bak`。跨版本时脚本会把旧备份改名成 `.old-<大小>` 再存新的，不会出现「还原了个别的版本」把游戏搞崩。

## 它没改什么（请务必知道）

- **开发者远程黑名单照旧生效**：被标记的发行者 / 创意工坊物品 / 作者，依旧拒绝加载。
- **扫描器的「一律拒绝」照旧生效**：`reflection-external`、`native`、`dynamic-code`、`threads`（2026-12-10 起）、Steam 账户与云写入、对信任层本身打补丁…… 这些不是「批准与否」的问题，是直接拒绝。补丁绕不过去。
- 「需要开发者验证」的标记、全局 killswitch，也都还在。

## 风险（别跳过这段）

- 打了 B/C 之后，你等于**无条件信任所有模组**。模组 DLL 和游戏本体同权限，它能干的你都能干。别订阅来路不明的东西，尤其别订阅那种「刚注册的号传了一堆 mod」。
- 只在你**自己合法拥有**的单机副本上用。不附带任何游戏文件，不涉及 Steam 许可或完整性校验的绕过。
- 想恢复原样：`--revert`，或者 Steam → 属性 → 已安装文件 → 验证文件完整性。

## 常见问题

**找不到游戏**
装在非常规目录的话，用 `--game` 指到游戏根目录（里面有 `Probably Stolen.exe`）。

**提示游戏正在运行**
完全退出游戏再跑。Steam 云同步有时会在退出后还占一会儿文件，等几秒。

**打完了面板还是显示「未加载」**
先完全退出再重开（模组列表是启动时读的）。还不行，看存档目录的 `mod-audit.log`：`trust=Unknown` 是被扫描器拒绝或被黑名单拦了，不是补丁的问题。

**`--revert` 说备份是另一个版本**
说明游戏更新过，旧备份对不上了。走 Steam 验证文件完整性还原官方文件。

**我只是自己写 mod，需要这个吗**
不需要。本地 `Mods/` 里的模组，启用过一次后在详情面板有「开发者模式」按钮，打开它，之后每次重编译都直接加载。这个补丁是给「一堆创意工坊模组每台电脑都要重新批一遍」这种情况用的。

## 实测版本

| 游戏版本 | dll 大小 | 状态 |
|---|---|---|
| 1.0.1.2（VERSION 101-Rev2） | 5,381,896 | ✅ 通过 |
| 1.0.1.4（VERSION 101-Rev4） | 5,408,008 | ✅ 通过 |

其他版本脚本会自己判断，三处补丁点不是全部命中就中止、不写文件。

## License

MIT。跟游戏开发者没有任何关系，非官方工具。
模组系统的官方文档在 [dragonpan2/probably-stolen-modding](https://github.com/dragonpan2/probably-stolen-modding)，本文很多细节来自那里。
