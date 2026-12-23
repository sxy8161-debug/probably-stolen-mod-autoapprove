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

This tool removes both gates, with **two modes**:

- **Default (force-all)**: patches A + B + C — every mod loads at startup, the enabled list is irrelevant.
- **`--selective` (keep the toggles)**: patches A + B only — no more approval prompts, but the in-game
  mod toggles still work. Pair it with `mods_sync.py` so newly subscribed mods land in the enabled list.

## Usage

Requires **Python 3.8+**. On Windows, just double-click `run-windows.bat`
(add `--selective` for the toggle-preserving mode).
On Linux / macOS / Steam Deck run `sh fix.sh`. Fully exit the game first.

```bash
python patch_mods.py              # patch A+B+C (force-all; auto-detects the Steam library)
python patch_mods.py --selective  # patch A+B only — in-game mod toggles keep working
python patch_mods.py --check      # check only, writes nothing
python patch_mods.py --revert     # restore the original file
python patch_mods.py --game "/path/to/Probably Stolen"
```

Steam replaces `Assembly-CSharp.dll` on every game update, which removes the patch. Just run the
script again — it locates the methods through .NET metadata instead of hard-coded offsets, so minor
updates usually work without changes.

## Selective mode: keep some mods off

```bash
python patch_mods.py --selective   # no approval prompts, toggles still honoured
python mods_sync.py                # add never-seen mods to the enabled list
python mods_sync.py --list         # show current state
python mods_sync.py --disable pen  # disable by id or name fragment
python mods_sync.py --enable pen   # re-enable
```

The game decides what to load purely from the `modOrder` string array inside `SaveFile.es3`.
Freshly subscribed mods are never in there, which is why patch C exists. `mods_sync.py` appends
never-seen IDs and records them in `mods_known.json`; IDs that were seen before but are missing from
the list are treated as *deliberately disabled by you* and left alone. The save is backed up to
`SaveFile.es3.before_sync.bak` before every write.

On Windows you can also double-click `同步新模组.bat`.

## The three patches

| # | Method | Change | Effect |
|---|---|---|---|
| A | `ModTrust.EnsureLoaded` | `brfalse.s` → `pop; nop` | signature mismatch no longer wipes approvals |
| B | `ModLoader.EvaluateTrust` | jump straight to the approved branch | no record is treated as approved |
| C | `ModLoader.IsModEnabled` | `return true` | every mod counts as enabled (**skipped with `--selective`**) |

Patched bytes are IL, so the same script works on Windows, Steam Deck (Proton) and ARM64 + FEX
handhelds running the same Windows build. The original file is backed up as
`Assembly-CSharp.dll.modfix.bak`. `mods_sync.py` only rewrites the `modOrder` array inside the save —
everything else is preserved byte-for-byte.

## What is NOT bypassed

The publisher/workshop/author blocklist, the "always refused" scanner rules
(`reflection-external`, `native`, `dynamic-code`, `threads` since 2026-12-10, Steam account and cloud
writes, patching the trust layer itself), the "needs developer verification" flag and the global kill
switch all still apply.

## Risk

After B (and C in the default mode) you effectively trust every mod unconditionally — a mod DLL runs
with the same privileges as the game. Also, patch C makes the in-game mod toggles stop working
entirely; go back with `--revert` then `--selective` if you want them back. Only use this on a
single-player game you legitimately own, and don't subscribe to random uploads. Restore anytime with
`--revert` or Steam's "Verify integrity of game files".

## Tested on

| Game version | dll size | Status |
|---|---|---|
| 1.0.1.2 (VERSION 101-Rev2) | 5,381,896 | ✅ |
| 1.0.1.4 (VERSION 101-Rev4) | 5,408,008 | ✅ |
| 1.0.1.5 (release) | 5,403,904 | ✅ both modes |
| 1.0.1.6 (beta, VERSION 101-Rev6) | 5,418,752 | ✅ both modes |
| 1.0.2.1 (VERSION 102-Rev1) | 5,492,480 | ✅ A+B selective |
| 1.0.2.2 (VERSION 102-Rev2) | 5,493,504 | ✅ A+B selective |

1.0.2.1 (102-Rev1) adds a "player click consent" gate to the in-game review flow (`ModLoader.RequireClickConsent`: approving a mod that asks for capabilities requires a real left click on the confirm button that frame). It only affects the review / developer-mode flow, not the A+B patch: mods without a trust record are still treated as approved and the in-game toggles keep working.

## License

MIT. Unofficial; not affiliated with the developer. Modding docs:
[dragonpan2/probably-stolen-modding](https://github.com/dragonpan2/probably-stolen-modding).
