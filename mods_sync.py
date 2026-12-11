#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""深空当铺（Probably Stolen）模组启用列表同步 / 选择工具

配合 patch_mods.py --selective 使用：补丁只负责「不再要求逐个审阅」，
哪些模组真正加载，由存档里的 modOrder 决定 —— 这个脚本就是编辑它的。

游戏怎么判断「哪些模组加载」（反编译结论）：
    · 唯一真相是 SaveFile.es3 里的 "modOrder"（List<string>）；
    · ModLoader.LoadModOrder() 读进 EnabledMods = new HashSet(modOrder)；
    · 加载前 IsModEnabled(id) == EnabledMods.Contains(id)；
    · 在列表里关掉一个模组 = 从 modOrder 移除 + ModTrust.Revoke(id) 删掉信任记录，
      所以事后再也分不清「你主动关的」和「从没见过的新模组」。

本工具用 mods_known.json 补这份记忆：见过的 ID 记下来，
「见过但不在列表里」= 你关的，不动；「从没见过」= 新订阅，默认加进去。

用法（游戏需完全退出）：
    python mods_sync.py                # 同步：把「从没见过的新模组」加入启用列表
    python mods_sync.py --list         # 看看当前哪些开、哪些关
    python mods_sync.py --disable ID   # 关掉某个模组（ID 或名字的一部分，会提示匹配）
    python mods_sync.py --enable ID    # 重新打开
    python mods_sync.py --game DIR     # 手动指定游戏根目录
    python mods_sync.py --force        # 游戏还在跑也强行写（不推荐）

存档位置：
    Windows           %USERPROFILE%\\AppData\\LocalLow\\Questing Goose Studio\\Probably Stolen\\SaveFile.es3
    Linux / Deck      ~/.steam/steam/steamapps/compatdata/4348910/pfx/drive_c/users/steamuser/...
"""

import os
import re
import sys
import glob
import json
import shutil
import subprocess

GAME_DIR_NAME = "Probably Stolen"
APPID = "4348910"
SAVE_REL = os.path.join("Questing Goose Studio", "Probably Stolen", "SaveFile.es3")


def say(msg=""):
    print(msg, flush=True)


def die(msg):
    say("")
    say("[失败] " + msg)
    sys.exit(1)


# ---------------------------------------------------------------- 定位
def steam_libraries():
    """返回可能的 Steam 根目录（含 libraryfolders.vdf 里登记的库）"""
    home = os.path.expanduser("~")
    roots = []

    if os.environ.get("STEAM_ROOT"):
        roots.append(os.environ["STEAM_ROOT"])

    if sys.platform.startswith("win"):
        for d in "CDEFGHIJK":
            roots += [
                "%s:\\Program Files (x86)\\Steam" % d,
                "%s:\\Program Files\\Steam" % d,
                "%s:\\SteamLibrary" % d,
                "%s:\\Steam" % d,
            ]
    else:
        roots += [
            os.path.join(home, ".steam", "steam"),
            os.path.join(home, ".local", "share", "Steam"),
            os.path.join(home, ".steam", "root"),
            os.path.join(home, ".var", "app", "com.valvesoftware.Steam",
                         ".local", "share", "Steam"),
            "/home/deck/.steam/steam",
        ]

    libs = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        libs.append(root)
        for vdf in ("libraryfolders.vdf", os.path.join("steamapps", "libraryfolders.vdf")):
            p = os.path.join(root, vdf)
            if os.path.isfile(p):
                try:
                    with open(p, "r", encoding="utf-8", errors="ignore") as f:
                        for line in f:
                            if '"path"' in line:
                                parts = line.split('"')
                                if len(parts) >= 4:
                                    libs.append(parts[3].replace("\\\\", "\\"))
                except OSError:
                    pass
    return libs


def find_game(game_arg=""):
    if game_arg:
        p = os.path.abspath(os.path.expanduser(game_arg))
        if os.path.isfile(os.path.join(p, "Probably Stolen.exe")) or \
                os.path.isdir(os.path.join(p, "Mods")):
            return p
        die("在 %s 下没看到 Probably Stolen.exe / Mods 目录，请指向游戏根目录。" % p)

    seen = set()
    for lib in steam_libraries():
        if lib in seen:
            continue
        seen.add(lib)
        for sub in ("steamapps/common", "common", ""):
            p = os.path.join(lib, sub, GAME_DIR_NAME)
            if p and os.path.isdir(p):
                return p
    die("没找到游戏目录。用 --game 指定根目录，或设置环境变量 STEAM_ROOT。")


def find_save(game):
    """Windows 直接读 LocalLow；Linux/Deck 走 Proton 前缀"""
    cands = []

    if sys.platform.startswith("win"):
        cands.append(os.path.join(os.environ.get("USERPROFILE", ""),
                                  "AppData", "LocalLow", SAVE_REL))
    else:
        home = os.path.expanduser("~")
        for steam in (os.path.join(home, ".steam", "steam"),
                      os.path.join(home, ".local", "share", "Steam"),
                      os.path.join(home, ".var", "app", "com.valvesoftware.Steam",
                                   ".local", "share", "Steam")):
            cands.append(os.path.join(steam, "steamapps", "compatdata", APPID, "pfx",
                                      "drive_c", "users", "steamuser",
                                      "AppData", "LocalLow", SAVE_REL))

    # 兜底：从游戏目录往上找 steamapps，再找 compatdata
    steamapps = os.path.dirname(os.path.dirname(game))
    cands.append(os.path.join(steamapps, "compatdata", APPID, "pfx", "drive_c",
                              "users", "steamuser", "AppData", "LocalLow", SAVE_REL))

    for p in cands:
        if p and os.path.isfile(p):
            return p
    die("没找到 SaveFile.es3。至少先在游戏里启用一个模组、退出游戏，再运行本工具。\n"
        "       找过这些位置：\n       " + "\n       ".join(x for x in cands if x))


def game_running():
    try:
        if sys.platform.startswith("win"):
            out = subprocess.run(["tasklist"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=15).stdout
            return b"Probably Stolen" in out
        out = subprocess.run(["pgrep", "-f", "Probably Stolen"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, timeout=15)
        return out.returncode == 0
    except Exception:
        return False


# ---------------------------------------------------------------- 扫模组
def parse_manifest(path):
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            t = f.read()
    except OSError:
        return None
    mid = re.search(r"<ID>\s*(.*?)\s*</ID>", t, re.S)
    name = re.search(r"<Name>\s*(.*?)\s*</Name>", t, re.S)
    if not mid:
        return None
    return mid.group(1), (name.group(1) if name else "")


def discover(game):
    """返回 {id: (显示名, 路径)}"""
    found = {}
    folders = [os.path.join(game, "Mods")]
    wc = os.path.join(os.path.dirname(os.path.dirname(game)), "workshop", "content", APPID)
    if os.path.isdir(wc):
        folders.append(wc)
    for base in folders:
        for mf in glob.glob(os.path.join(base, "*", "manifest.xml")):
            got = parse_manifest(mf)
            if got and got[0] not in found:
                found[got[0]] = (got[1] or "(无名字)", mf)
    return found


# ---------------------------------------------------------------- ES3 modOrder
def read_order(raw):
    """在 SaveFile.es3 里定位 modOrder 的 value 数组，返回 (起, 止, [id...])"""
    m = re.search(r'"modOrder"\s*:\s*\{\s*"__type"\s*:\s*"[^"]*"\s*,\s*"value"\s*:\s*\[', raw)
    if not m:
        return None
    start = m.end()          # '[' 之后
    depth = 1
    i = start
    while i < len(raw) and depth:
        c = raw[i]
        if c == '"':
            i += 1
            while i < len(raw) and raw[i] != '"':
                i += 2 if raw[i] == "\\" else 1
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
        i += 1
    end = i - 1              # ']' 的位置
    body = raw[start:end]
    ids = re.findall(r'"((?:[^"\\]|\\.)*)"', body)
    return start, end, ids


def write_order(path, raw, start, end, ids):
    body = ",".join(json.dumps(x, ensure_ascii=False) for x in ids)
    new = raw[:start] + body + raw[end:]
    shutil.copyfile(path, path + ".before_sync.bak")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    return new


# ---------------------------------------------------------------- 主流程
def main():
    argv = sys.argv[1:]
    game_arg = ""
    for flag in ("--game", "-g"):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 < len(argv):
                game_arg = argv[i + 1]
            break

    game = find_game(game_arg)
    save = find_save(game)
    mods = discover(game)
    if not mods:
        die("一个模组都没扫到，检查 %s 下的 Mods 目录与创意工坊 content 目录。" % game)

    if game_running() and "--force" not in argv:
        die("游戏正在运行，请先完全退出（存档里的列表会被游戏覆盖）。")

    with open(save, "r", encoding="utf-8-sig", errors="ignore") as f:
        raw = f.read()
    got = read_order(raw)
    if not got:
        die("存档里没有 modOrder 这个键。先在游戏里启用任意一个模组、退出游戏，再运行本工具。")
    start, end, order = got

    known_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods_known.json")
    known = []
    if os.path.isfile(known_path):
        try:
            with open(known_path, encoding="utf-8") as f:
                known = json.load(f)
        except Exception:
            known = []

    def label(mid):
        return mods.get(mid, ("(已不在磁盘上)", ""))[0]

    # --list
    if "--list" in argv:
        say("当前 %d 个模组，启用 %d 个：" % (len(mods), len(order)))
        for mid in sorted(mods, key=lambda x: label(x).lower()):
            say("  [%s] %-46s %s" % ("✓" if mid in order else " ", mid, label(mid)))
        extra = [x for x in order if x not in mods]
        if extra:
            say("\n启用列表里还有 %d 个磁盘上已不存在的条目（订阅被删时会这样）：" % len(extra))
            for x in extra:
                say("  " + x)
        return

    # --disable / --enable
    for flag in ("--disable", "--enable"):
        if flag in argv:
            i = argv.index(flag)
            if i + 1 >= len(argv):
                die("%s 后面要跟模组 ID（可以只写一部分）" % flag)
            key = argv[i + 1].strip().lower()
            hits = [m for m in mods if m.lower() == key]
            if not hits:
                hits = [m for m in mods if key in m.lower() or key in label(m).lower()]
            if not hits:
                die("没有匹配的模组：%s" % key)
            if len(hits) > 1:
                say("匹配到多个，请写更完整的 ID：")
                for m in hits:
                    say("  %s  %s" % (m, label(m)))
                sys.exit(1)
            mid = hits[0]
            if flag == "--disable":
                if mid not in order:
                    say("%s 本来就是关闭的。" % label(mid))
                    return
                order = [x for x in order if x != mid]
                say("已关闭：%s (%s)" % (label(mid), mid))
            else:
                if mid in order:
                    say("%s 本来就是启用的。" % label(mid))
                    return
                order = order + [mid]
                say("已启用：%s (%s)" % (label(mid), mid))
            write_order(save, raw, start, end, order)
            if mid not in known:
                known.append(mid)
                with open(known_path, "w", encoding="utf-8") as f:
                    json.dump(sorted(set(known)), f, ensure_ascii=False, indent=1)
            return

    # 默认：同步
    added, kept_off = [], []
    for mid in mods:
        if mid in order:
            continue
        if mid in known:
            kept_off.append(mid)      # 以前见过、现在不在列表里 → 你关掉的，别动
        else:
            added.append(mid)
    if added:
        order = order + added
        write_order(save, raw, start, end, order)
    with open(known_path, "w", encoding="utf-8") as f:
        json.dump(sorted(set(list(mods.keys()) + known)), f, ensure_ascii=False, indent=1)

    say("扫描到 %d 个模组；启用列表现在有 %d 个。" % (len(mods), len(order)))
    if added:
        say("新加入 %d 个（首次出现，默认开启）：" % len(added))
        for m in sorted(added, key=lambda x: label(x).lower()):
            say("  + %s" % label(m))
    else:
        say("没有新模组。")
    if kept_off:
        say("保持关闭 %d 个（之前就在列表外，视为你的选择）：" % len(kept_off))
        for m in sorted(kept_off, key=lambda x: label(x).lower()):
            say("  - %s" % label(m))
    say("")
    say("直接启动游戏即可；想改某个开关：mods_sync.py --disable 名字的一部分 / --enable 名字的一部分")


if __name__ == "__main__":
    main()
