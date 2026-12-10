# Probably Stolen · Mod Auto-Approve

> Patch that makes every mod load at startup — no more per-machine "Review and enable".

[中文说明](README.md)

## What it does

Probably Stolen asks you to approve every mod once per computer, and keeps the approval in a
signature-bound field inside `SaveFile.es3`. Steam Cloud copies that file between machines, the
signature stops matching, and **all** approvals get wiped:

```
[ModLoader] audit: trust store signature did not match; approvals discarded
```

On top of that a mod must sit in the enabled list (`modOrder`), which new subscriptions never do.

This tool removes both gates with three IL patches. Every mod — including freshly subscribed ones —
loads at startup.

## Usage

Requires **Python 3.8+**. On Windows, just double-click `run-windows.bat`.
On Linux / macOS / Steam Deck run `sh fix.sh`. Fully exit the game first.

```bash
python patch_mods.py            # patch (auto-detects the Steam library)
python patch_mods.py --check    # check only, writes nothing
python patch_mods.py --revert   # restore the original file
python patch_mods.py --game "/path/to/Probably Stolen"
```

Steam replaces `Assembly-CSharp.dll` on every game update, which removes the patch. Just run the
script again — it locates the methods through .NET metadata instead of hard-coded offsets, so minor
updates usually work without changes.

## The three patches

| # | Method | Change | Effect |
|---|---|---|---|
| A | `ModTrust.EnsureLoaded` | `brfalse.s` → `pop; nop` | signature mismatch no longer wipes approvals |
| B | `ModLoader.EvaluateTrust` | jump straight to the approved branch | no record is treated as approved |
| C | `ModLoader.IsModEnabled` | `return true` | every mod counts as enabled |

Patched bytes are IL, so the same script works on Windows, Steam Deck (Proton) and ARM64 + FEX
handhelds running the same Windows build. The original file is backed up as
`Assembly-CSharp.dll.modfix.bak`.

## What is NOT bypassed

The publisher/workshop/author blocklist, the "always refused" scanner rules
(`reflection-external`, `native`, `dynamic-code`, `threads` since 2026-12-10, Steam account and cloud
writes, patching the trust layer itself), the "needs developer verification" flag and the global kill
switch all still apply.

## Risk

After B and C you effectively trust every mod unconditionally — a mod DLL runs with the same
privileges as the game. Only use this on a single-player game you legitimately own, and don't
subscribe to random uploads. Restore anytime with `--revert` or Steam's "Verify integrity of game
files".

## Tested on

| Game version | dll size | Status |
|---|---|---|
| 1.0.1.2 (VERSION 101-Rev2) | 5,381,896 | ✅ |
| 1.0.1.4 (VERSION 101-Rev4) | 5,408,008 | ✅ |

## License

MIT. Unofficial; not affiliated with the developer. Modding docs:
[dragonpan2/probably-stolen-modding](https://github.com/dragonpan2/probably-stolen-modding).
