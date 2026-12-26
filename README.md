# Texture Pack Merger

Pick textures from several Minecraft resource packs and make one pack out of them.

1. **Add packs.** Zips, folders, or a zip full of pack zips. Packs already in your
   Minecraft instances (MCOS launcher, Prism, ATLauncher, the official launcher) are listed
   too, so you can add one with a double-click. The top pack wins, like Minecraft's own list.
   Drag to reorder. **Get packs from Modrinth…** searches Modrinth's resource packs
   (only resource packs; size and sort filters, made for your Minecraft version by
   default) and downloads one with a double-click into
   `~/.local/share/texture-pack-merger/modrinth`.
2. **Pick textures.** Every texture the packs change is in a grid (Blocks, Items, Mobs &
   entities, Armor, Menus & HUD, Sky & effects, Mods) with a search. Click one to see every
   pack's version side by side, plus Minecraft's default, then click the one you want.
   You can also pick a pack for everything shown (a whole category or search) at once, or
   right-click a few textures.
3. **Make the pack.** Choose the Minecraft version and where it goes: a file, or straight
   into an instance, where it is also turned on.

What goes into the pack:

- `pack.mcmeta` for the version you chose (old `pack_format`, or `min_format`/`max_format`
  for 1.21.9 and newer). Packs' overlays are applied for that version.
- A texture's animation file comes with the texture you picked.
- Language files, `sounds.json`, fonts and atlases are combined from all packs, as
  Minecraft does. Everything else comes from the top pack that has it. OptiFine connected
  textures stay whole per block.
- `credits.txt` naming every pack used, and their license files under `credits/`.

Minecraft's own textures are only shown for comparison, read from the client jar already on
your computer (or downloaded from Mojang into `~/.cache/texture-pack-merger` when you ask).
They are never put into a pack.

Your packs and picks are remembered in `~/.config/texture-pack-merger/session.json`.

## Without the window

```
texture-pack-merger --merge out.zip --version 1.21.11 top-pack.zip other-pack.zip
```

## Install

**Windows:** run `texture-pack-merger-VERSION-windows-setup.exe` from [Releases](../../releases).
On a PC with an ARM processor (Snapdragon), take `texture-pack-merger-VERSION-windows-arm64-setup.exe`.

**Mac (not tested):** `texture-pack-merger-VERSION-mac-apple-silicon-untested.dmg`, or `mac-intel` for an Intel Mac, from
[Releases](../../releases). Nobody has tried it on a real Mac, so parts of it may not work. macOS 14 or newer; the first
time, allow it in System Settings > Privacy & Security.

**Linux:** Get the `.rpm`, `.deb` or Arch package from [Releases](../../releases), or from the MCOS
Store. Needs Python 3 and PyQt6.

**Phone:** install it with MCOS Updater, or take `texture-pack-merger-VERSION.apk` from
[Releases](../../releases). It's in `phone/`, uses the same Python as the computer version and is built
with [the MCOS phone kit](https://github.com/Kinggregv2/MCOS-store/tree/main/phone-kit). The finished pack
goes to the phone's Download folder.

## Building

Every merge to `main` builds all three packages and publishes them as a new release
(`.github/workflows/build.yml`). `mcos-build.json` lets the MCOS Store build it from source.
`tools/gen-formats.py` refreshes `data/formats.json` (each Minecraft version's pack format,
read from Mojang's client jars); a weekly workflow does that by itself.

Tests: `python3 -m unittest discover -s tests`
