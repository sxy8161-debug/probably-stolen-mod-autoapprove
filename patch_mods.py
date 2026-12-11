#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""深空当铺（Probably Stolen）模组免审阅自动加载

用法：
    python patch_mods.py            打补丁（A+B+C，全部模组一律加载）
    python patch_mods.py --selective 只打 A+B：不再拦「审阅」，但游戏内的模组开关仍然有效
    python patch_mods.py --check    只检查，不改文件
    python patch_mods.py --revert   还原官方文件
    python patch_mods.py --game "D://SteamLibrary//steamapps//common//Probably Stolen"

原理：先解析 .NET 元数据找到三个方法体，校验原始字节后再做三处 IL 替换。
不依赖固定 offsets 或方法 token，因此游戏小版本更新后通常仍可直接使用。
"""
import os
import sys
import shutil
import struct


def u16(b, o):
    return struct.unpack_from("<H", b, o)[0]


def u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


class PE:
    def __init__(self, data):
        self.d = data
        if data[:2] != b"MZ":
            raise ValueError("not PE")
        pe = u32(data, 0x3C)
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("no PE sig")
        nsec = u16(data, pe + 6)
        optsz = u16(data, pe + 20)
        opt = pe + 24
        magic = u16(data, opt)
        ddoff = opt + (96 if magic == 0x10B else 112)
        self.sections = []
        s = opt + optsz
        for i in range(nsec):
            base = s + i * 40
            name = data[base:base + 8].rstrip(b"\0").decode("ascii", "replace")
            vsize = u32(data, base + 8)
            vaddr = u32(data, base + 12)
            rawsize = u32(data, base + 16)
            rawptr = u32(data, base + 20)
            self.sections.append((name, vaddr, vsize, rawptr, rawsize))
        # data directory 14 = CLI header
        cor_rva = u32(data, ddoff + 14 * 8)
        self.cor = self.rva2off(cor_rva)
        self.md_rva = u32(data, self.cor + 8)
        self.md = self.rva2off(self.md_rva)
        self._parse_metadata()

    def rva2off(self, rva):
        for name, vaddr, vsize, rawptr, rawsize in self.sections:
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                return rawptr + (rva - vaddr)
        raise ValueError("rva 0x%X not in any section" % rva)

    def _parse_metadata(self):
        d = self.d
        base = self.md
        assert u32(d, base) == 0x424A5342, "no BSJB"
        verlen = u32(d, base + 12)
        o = base + 16 + verlen
        o += 2  # flags
        nstreams = u16(d, o)
        o += 2
        self.streams = {}
        for _ in range(nstreams):
            off = u32(d, o)
            size = u32(d, o + 4)
            o += 8
            end = d.index(b"\0", o)
            name = d[o:end].decode("ascii")
            o = end + 1
            o = (o + 3) & ~3
            self.streams[name] = (base + off, size)
        self.strings = self.streams.get("#Strings") or self.streams.get("#Strings" and "#Strings")
        self.blob = self.streams.get("#Blob")
        tref = "#~" if "#~" in self.streams else "#-"
        self.tables_base = self.streams[tref][0]
        self._parse_tables(self.tables_base)

    # ---------------- 表结构 ----------------
    def _str(self, idx):
        if idx == 0:
            return ""
        base, size = self.strings
        d = self.d
        end = d.index(b"\0", base + idx)
        return d[base + idx:end].decode("utf-8", "replace")

    def _parse_tables(self, t):
        d = self.d
        heapsizes = d[t + 6]
        valid = struct.unpack_from("<Q", d, t + 8)[0]
        p = t + 24
        self.rows = {}
        for i in range(64):
            if valid >> i & 1:
                self.rows[i] = u32(d, p)
                p += 4
        self.strsz = 4 if heapsizes & 1 else 2
        self.guidsz = 4 if heapsizes & 2 else 2
        self.blobsz = 4 if heapsizes & 4 else 2
        self.tabledata = p
        # 计算每张表的行宽，按顺序排布
        self.sizes = {}
        offsets = {}
        cur = p
        for i in sorted(self.rows):
            sz = self._rowsize(i)
            self.sizes[i] = sz
            offsets[i] = cur
            cur += sz * self.rows[i]
        self.offsets = offsets

    CODED = {
        "ResolutionScope": (2, [0, 26, 35, 1]),
        "TypeDefOrRef": (2, [2, 1, 27]),
        "MemberRefParent": (3, [2, 1, 26, 6, 27]),
        "HasConstant": (2, [4, 8, 23]),
        "HasCustomAttribute": (5, [6, 4, 1, 2, 8, 9, 10, 0, 14, 23, 20, 17, 26, 27, 32, 35, 38, 39, 40, 42, 44, 43]),
        "HasFieldMarshal": (1, [4, 8]),
        "HasDeclSecurity": (2, [2, 6, 32]),
        "MemberForwarded": (1, [4, 6]),
        "Implementation": (2, [38, 35, 39]),
        "CustomAttributeType": (3, [6, 10]),
        "TypeOrMethodDef": (1, [2, 6]),
        "MethodDefOrRef": (1, [6, 10]),
    }

    SCHEMA = {
        0: [("u2",), ("str",), ("guid",), ("guid",), ("guid",)],
        1: [("ResolutionScope",), ("str",), ("str",)],
        2: [("u4",), ("str",), ("str",), ("TypeDefOrRef",), ("idx", 4), ("idx", 6)],
        3: [("idx", 4)],
        4: [("u2",), ("str",), ("blob",)],
        5: [("idx", 6)],
        6: [("u4",), ("u2",), ("u2",), ("str",), ("blob",), ("idx", 8)],
        7: [("idx", 8)],
        8: [("u2",), ("u2",), ("str",)],
        9: [("idx", 2), ("TypeDefOrRef",)],
        10: [("MemberRefParent",), ("str",), ("blob",)],
        11: [("u2",), ("HasConstant",), ("blob",)],
        12: [("HasCustomAttribute",), ("CustomAttributeType",), ("blob",)],
        13: [("idx", 4), ("blob",)],
        14: [("u2",), ("HasDeclSecurity",), ("blob",)],
        15: [("u2",), ("u4",), ("idx", 2)],
        16: [("u4",), ("idx", 4)],
        17: [("blob",)],
        18: [("idx", 2), ("TypeDefOrRef",)],
        19: [("idx", 20)],
        20: [("u2",), ("str",), ("TypeDefOrRef",)],
        21: [("idx", 2), ("TypeDefOrRef",)],
        22: [("idx", 23)],
        23: [("u2",), ("str",), ("blob",)],
        24: [("u2",), ("idx", 6), ("idx", 23)],
        25: [("idx", 2), ("idx", 6), ("idx", 6)],
        26: [("str",)],
        27: [("blob",)],
        28: [("u2",), ("MemberForwarded",), ("str",), ("idx", 26)],
        29: [("u4",), ("idx", 4)],
        30: [("u4",), ("u4",)],
        31: [("u4",)],
        32: [("u4",), ("u2",), ("u2",), ("u2",), ("u2",), ("u4",), ("blob",), ("str",), ("str",)],
        33: [("u4",)],
        34: [("u4",), ("u4",), ("u4",)],
        35: [("u2",), ("u2",), ("u2",), ("u2",), ("u4",), ("blob",), ("str",), ("str",), ("blob",)],
        36: [("u4",), ("idx", 35)],
        37: [("u4",), ("u4",), ("u4",), ("idx", 35)],
        38: [("u4",), ("str",), ("blob",)],
        39: [("u4",), ("u4",), ("str",), ("str",), ("Implementation",)],
        40: [("u4",), ("u4",), ("str",), ("Implementation",)],
        41: [("idx", 2), ("idx", 2)],
        42: [("u2",), ("u2",), ("TypeOrMethodDef",), ("str",)],
        43: [("MethodDefOrRef",), ("blob",)],
        44: [("idx", 42), ("TypeDefOrRef",)],
    }

    def _colsize(self, col):
        kind = col[0]
        if kind == "u2":
            return 2
        if kind == "u4":
            return 4
        if kind == "str":
            return self.strsz
        if kind == "guid":
            return self.guidsz
        if kind == "blob":
            return self.blobsz
        if kind == "idx":
            return 2 if self.rows.get(col[1], 0) < 0x10000 else 4
        if kind in self.CODED:
            bits, tabs = self.CODED[kind]
            mx = max(self.rows.get(t, 0) for t in tabs)
            return 2 if mx < (1 << (16 - bits)) else 4
        raise ValueError(kind)

    def _rowsize(self, table):
        return sum(self._colsize(c) for c in self.SCHEMA[table])

    def read_row(self, table, index):
        """index 从 1 开始"""
        off = self.offsets[table] + (index - 1) * self.sizes[table]
        vals = []
        for col in self.SCHEMA[table]:
            kind = col[0]
            if kind in ("u2",):
                vals.append(u16(self.d, off))
                off += 2
            elif kind == "u4":
                vals.append(u32(self.d, off))
                off += 4
            elif kind == "str":
                vals.append(self._str(u16(self.d, off) if self.strsz == 2 else u32(self.d, off)))
                off += self.strsz
            elif kind == "blob":
                n = u16(self.d, off) if self.blobsz == 2 else u32(self.d, off)
                vals.append(n)
                off += self.blobsz
            elif kind == "guid":
                vals.append(u16(self.d, off) if self.guidsz == 2 else u32(self.d, off))
                off += self.guidsz
            elif kind == "idx":
                vals.append(u16(self.d, off) if self._colsize(col) == 2 else u32(self.d, off))
                off += self._colsize(col)
            elif kind in self.CODED:
                sz = self._colsize(col)
                raw = u16(self.d, off) if sz == 2 else u32(self.d, off)
                off += sz
                bits, tabs = self.CODED[kind]
                tag = raw & ((1 << bits) - 1)
                rid = raw >> bits
                tab = tabs[tag] if tag < len(tabs) else None
                vals.append((tab, rid, raw))
            else:
                raise ValueError(kind)
        return vals

    # ---------------- 语义查询 ----------------
    def methods(self):
        """返回 [(rid, name, rva, type_name)]"""
        out = []
        n_types = self.rows.get(2, 0)
        n_meth = self.rows.get(6, 0)
        # TypeDef 的 MethodList 决定方法归属
        starts = []
        for i in range(1, n_types + 1):
            row = self.read_row(2, i)
            starts.append((row[5], row[1]))
        starts.sort()
        for rid in range(1, n_meth + 1):
            r = self.read_row(6, rid)
            tname = ""
            for k, (mstart, tn) in enumerate(starts):
                nxt = starts[k + 1][0] if k + 1 < len(starts) else 1 << 30
                if mstart <= rid < nxt:
                    tname = tn
                    break
            out.append((rid, r[3], r[0], tname))
        return out

    def find_methods(self, type_name, method_name):
        return [m for m in self.methods()
                if m[3] == type_name and m[1] == method_name]

    def body(self, rva):
        off = self.rva2off(rva)
        h = self.d[off]
        if h & 3 == 2:  # tiny
            size = h >> 2
            return off + 1, size
        if h & 3 == 3:  # fat
            flags = u16(self.d, off)
            hsize = (flags >> 12) * 4
            size = u32(self.d, off + 4)
            return off + hsize, size
        raise ValueError("bad method header")

    def il(self, rva):
        off, size = self.body(rva)
        return off, self.d[off:off + size]

    def token_name(self, tok):
        tab = tok >> 24
        rid = tok & 0xFFFFFF
        try:
            if tab == 0x06:
                return "method:" + self.read_row(6, rid)[3]
            if tab == 0x0A:
                r = self.read_row(10, rid)
                parent = r[0]
                pdesc = ""
                if parent[0] == 1:  # TypeRef
                    tr = self.read_row(1, parent[1])
                    pdesc = "%s.%s" % (tr[2], tr[1])
                elif parent[0] == 2:  # TypeDef
                    td = self.read_row(2, parent[1])
                    pdesc = "%s.%s" % (td[2], td[1])
                return "memberref:%s.%s" % (pdesc, r[1])
            if tab == 0x04:
                return "field:" + self.read_row(4, rid)[1]
            if tab == 0x01:
                return "typeref:" + str(self.read_row(1, rid)[1])
            if tab == 0x02:
                return "typedef:" + str(self.read_row(2, rid)[1])
        except Exception as e:
            return "tok?0x%08X(%s)" % (tok, e)
        return "tok?0x%08X" % tok



# ---------------------------------------------------------------- 定位游戏
DLL_REL = os.path.join("Probably Stolen_Data", "Managed", "Assembly-CSharp.dll")
GAME = "Probably Stolen"


def _steam_from_registry():
    if not sys.platform.startswith("win"):
        return []
    try:
        import winreg
    except ImportError:
        return []
    out = []
    for root, key, value in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(root, key) as k:
                p = winreg.QueryValueEx(k, value)[0]
                if p and os.path.isdir(p):
                    out.append(p)
        except OSError:
            pass
    return out


def _steam_roots():
    roots = list(_steam_from_registry())
    home = os.path.expanduser("~")
    if sys.platform.startswith("win"):
        for d in "CDEFGHIJK":
            roots += ["%s:/Program Files (x86)/Steam" % d, "%s:/Program Files/Steam" % d,
                      "%s:/SteamLibrary" % d, "%s:/Steam" % d]
    else:
        roots += [os.path.join(home, ".steam", "steam"),
                  os.path.join(home, ".local", "share", "Steam"),
                  os.path.join(home, ".steam", "root"),
                  os.path.join(home, ".var", "app", "com.valvesoftware.Steam",
                               ".local", "share", "Steam"),
                  "/home/deck/.steam/steam"]
    env = os.environ.get("STEAM_ROOT")
    if env:
        roots.insert(0, env)
    return roots


def _vdf_libraries(vdf):
    libs = []
    try:
        with open(vdf, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if '"path"' not in line:
                    continue
                parts = line.split('"')
                if len(parts) >= 4:
                    libs.append(parts[3].replace("\\\\", "\\"))
    except OSError:
        pass
    return libs


def find_dll(game=""):
    if game:
        game = os.path.expanduser(game)
        if game.lower().endswith(".dll") and os.path.isfile(game):
            return game
        cand = os.path.join(game, DLL_REL)
        if os.path.isfile(cand):
            return cand
        for sub in ("steamapps/common", "common", ""):
            cand = os.path.join(game, sub, GAME, DLL_REL)
            if os.path.isfile(cand):
                return cand
        return ""

    libs = []
    for root in _steam_roots():
        if not os.path.isdir(root):
            continue
        libs.append(root)
        for v in ("libraryfolders.vdf", os.path.join("steamapps", "libraryfolders.vdf")):
            f = os.path.join(root, v)
            if os.path.isfile(f):
                libs += _vdf_libraries(f)
    seen = set()
    for lib in libs:
        if lib in seen:
            continue
        seen.add(lib)
        for sub in ("steamapps/common", "common", ""):
            cand = os.path.join(lib, sub, GAME, DLL_REL)
            if os.path.isfile(cand):
                return cand
    return ""


def game_running():
    if sys.platform.startswith("win"):
        try:
            import subprocess
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Probably Stolen.exe"],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20).stdout
            return b"Probably Stolen" in out
        except Exception:
            return False
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                if b"Probably Stolen" in f.read():
                    return True
        except OSError:
            continue
    return False


# ---------------------------------------------------------------- 三个补丁点
def find_site_a(p):
    """ModTrust.EnsureLoaded：签名不符就丢弃本机批准记录的分支"""
    m = p.find_methods("ModTrust", "EnsureLoaded")
    if not m:
        return "none", -1
    off, il = p.il(m[0][2])
    for i in range(len(il) - 12):
        if il[i] == 0x28 and il[i + 5] == 0x1A and il[i + 6] == 0x28 and il[i + 11] == 0x2C:
            t1 = struct.unpack_from("<I", il, i + 1)[0]
            t2 = struct.unpack_from("<I", il, i + 7)[0]
            if p.token_name(t1).endswith("ComputeMac") and p.token_name(t2).endswith("Equals"):
                return "orig", off + i + 11
    for i in range(len(il) - 7):
        if il[i] == 0x1A and il[i + 1] == 0x28 and il[i + 6] == 0x26 and il[i + 7] == 0x00:
            return "patched", off + i + 6
    return "none", -1


def find_site_b(p, buf):
    """ModLoader.EvaluateTrust：没有批准记录就走「未检查」的分支"""
    m = p.find_methods("ModLoader", "EvaluateTrust")
    if not m:
        return "none", -1, -1
    off, il = p.il(m[0][2])
    for i in range(len(il) - 14):
        if (il[i], il[i + 1], il[i + 2], il[i + 3]) != (0x11, 0x05, 0x17, 0x33):
            continue
        if il[i + 5] != 0x06 or il[i + 6] != 0x17 or il[i + 7] != 0x7D:
            continue
        if (il[i + 12], il[i + 13]) != (0x06, 0x2A):
            continue
        for j in range(i + 5, min(i + 0x400, len(il) - 27)):
            if il[j] != 0x06 or il[j + 1] != 0x18 or il[j + 2] != 0x7D:
                continue
            if il[j + 7] != 0x06 or il[j + 8] != 0x17 or il[j + 9] != 0x7D:
                continue
            if il[j + 14] != 0x06 or il[j + 15] != 0x7B:
                continue
            if il[j + 20] != 0x06 or il[j + 21] != 0x7B:
                continue
            if il[j + 26] != 0x28:
                continue
            return "orig", off + i + 5, off + j
        return "broken", off + i + 5, -1
    for j in range(len(il) - 27):
        if il[j] != 0x06 or il[j + 1] != 0x18 or il[j + 2] != 0x7D:
            continue
        if il[j + 14] != 0x06 or il[j + 15] != 0x7B or il[j + 26] != 0x28:
            continue
        target = off + j
        for s in range(max(off, target - 0x400), target):
            if buf[s] == 0x38 and buf[s + 5:s + 9] == b"\x00\x00\x00\x00":
                if s + 5 + struct.unpack_from("<i", buf, s + 1)[0] == target:
                    return "patched", s, target
    return "none", -1, -1


def find_site_c(p):
    """ModLoader.IsModEnabled：模组是否在启用列表里"""
    m = p.find_methods("ModLoader", "IsModEnabled")
    if not m:
        return "none", -1
    off, il = p.il(m[0][2])
    if len(il) == 12 and il[0] == 0x28 and il[5] == 0x02 and il[6] == 0x6F and il[11] == 0x2A:
        t1 = struct.unpack_from("<I", il, 1)[0]
        t2 = struct.unpack_from("<I", il, 7)[0]
        if p.token_name(t1).endswith("get_EnabledMods") and p.token_name(t2).endswith("Contains"):
            return "orig", off
    if il[:2] == b"\x17\x2a" and il[2:12] == b"\x00" * 10:
        return "patched", off
    return "none", -1


# ---------------------------------------------------------------- 主流程
def main():
    argv = [a for a in sys.argv[1:] if a not in ("-h", "--help")]
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0
    check = "--check" in argv or "--dry-run" in argv
    revert = "--revert" in argv or "--restore" in argv
    selective = "--selective" in argv or "--keep-toggle" in argv
    game = ""
    for flag in ("--game", "-g"):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 < len(argv):
                game = argv[i + 1]
            break

    dll = find_dll(game)
    if not dll:
        print("✗ 没找到游戏。")
        print("  如果装在非常规目录，请指定游戏根目录（里面有 Probably Stolen.exe）：")
        print('  python patch_mods.py --game "D:\\SteamLibrary\\steamapps\\common\\Probably Stolen"')
        return 1

    size = os.path.getsize(dll)
    print("游戏文件：%s" % os.path.normpath(dll))
    print("文件大小：%d 字节" % size)

    bak = dll + ".modfix.bak"
    if revert:
        if not os.path.isfile(bak):
            print("✗ 没有备份可还原。可在 Steam 里「属性 → 已安装文件 → 验证文件完整性」。")
            return 1
        if os.path.getsize(bak) != size:
            print("✗ 备份是另一个游戏版本的（%d 字节 / 当前 %d 字节），覆盖回去游戏会起不来。"
                  % (os.path.getsize(bak), size))
            print("  请改用 Steam「验证文件完整性」还原官方文件。")
            return 1
        shutil.copyfile(bak, dll)
        print("✓ 已还原官方文件。")
        return 0

    if game_running():
        print("✗ 游戏正在运行。请先完全退出游戏（不是最小化）再执行。")
        return 1

    buf = bytearray(open(dll, "rb").read())
    try:
        p = PE(bytes(buf))
    except Exception as e:
        print("✗ 这个文件不是预期的 .NET 程序集：%s" % e)
        return 1

    st_a, a = find_site_a(p)
    st_b, b, t_b = find_site_b(p, buf)
    st_c, c = find_site_c(p)
    label = {"patched": "已就位", "orig": "待处理", "broken": "结构异常", "none": "未找到"}
    print("  补丁 A（签名校验不再清空批准）：%s" % (label.get(st_a, st_a)))
    print("  补丁 B（无批准记录也放行）：    %s" % (label.get(st_b, st_b)))
    if selective:
        if st_c == "patched":
            print("  补丁 C（模组一律视为已启用）：已就位 —— 但 --selective 要求它不打")
        else:
            print("  补丁 C（模组一律视为已启用）：跳过（选择性模式，保留你的开关）")
    else:
        print("  补丁 C（模组一律视为已启用）：  %s" % (label.get(st_c, st_c)))

    if selective:
        if st_c == "patched":
            print("✗ 当前文件里已经有补丁 C（全开模式），它的存在会让你在列表里关模组无效。")
            print("  先还原官方文件，再用 --selective 重打：")
            print("    python patch_mods.py --revert")
            print("    python patch_mods.py --selective")
            return 1
        if st_a == "patched" and st_b == "patched":
            print("✓ 选择性补丁 A+B 都已就位，无需操作。")
            return 0
        if st_a not in ("orig", "patched") or st_b not in ("orig", "patched"):
            print("✗ 这个版本的程序结构变了，A/B 两处补丁点没能全部找到。")
            print("  已中止，没有修改任何文件。把这个输出发到 issue，我来适配新版本。")
            return 1
        if check:
            print("✓ 可以打选择性补丁（仅检查模式，未修改文件）。")
            return 0
    else:
        if st_a == "patched" and st_b == "patched" and st_c == "patched":
            print("✓ 补丁都已就位，无需操作。")
            return 0
        if st_a not in ("orig", "patched") or st_b not in ("orig", "patched") \
                or st_c not in ("orig", "patched"):
            print("✗ 这个版本的程序结构变了，三处补丁点没能全部找到。")
            print("  已中止，没有修改任何文件。把这个输出发到 issue，我来适配新版本。")
            return 1
        if check:
            print("✓ 可以打补丁（仅检查模式，未修改文件）。")
            return 0

    if os.path.isfile(bak) and os.path.getsize(bak) != size:
        old = bak + ".old-%d" % os.path.getsize(bak)
        if not os.path.isfile(old):
            os.replace(bak, old)
        print("  旧备份是别的版本，已另存为：%s" % os.path.basename(old))
    if not os.path.isfile(bak) or os.path.getsize(bak) != size:
        shutil.copyfile(dll, bak)
        print("  已备份官方文件：%s" % os.path.basename(bak))

    if st_a == "orig":
        buf[a] = 0x26
        buf[a + 1] = 0x00
    if st_b == "orig":
        buf[b] = 0x38
        struct.pack_into("<i", buf, b + 1, t_b - (b + 5))
        buf[b + 5:b + 9] = b"\x00" * 4
    if not selective and st_c == "orig":
        buf[c:c + 12] = b"\x17\x2a" + b"\x00" * 10
    open(dll, "wb").write(buf)

    if selective:
        print("✓ 完成（选择性模式）。启动游戏后不再要求逐个「审阅并启用」，")
        print("  但模组列表里的开关仍然有效 —— 你关掉的模组不会加载。")
        print("  新订阅的模组要进启用列表，跑一次 mods_sync.py（或双击「同步新模组.bat」）。")
    else:
        print("✓ 完成。启动游戏后，所有模组（包括新订阅的）都会直接加载，")
        print("  不需要再点「审阅并启用」，也不用手动加入启用列表。")
    print("  还原：python patch_mods.py --revert")
    return 0


if __name__ == "__main__":
    sys.exit(main())
