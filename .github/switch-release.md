**Unofficial Nintendo Switch port of [CrashWOC: NuWorld](https://github.com/denzi-gh/crashwoc-nuworld)**, based on NuWorld 0.11.2.

The whole game runs from start to end on a Switch 1 with homebrew (Atmosphère), at 60 fps in nearly every level with the CPU overclock below. Saves and settings work. It contains no game data: you import your own disc image on the first start.

**NuWorld is made by denzi and its contributors. Please support the original project:** [repository](https://github.com/denzi-gh/crashwoc-nuworld) and [Discord](https://discord.gg/kmCPpW4KvJ). Report Switch problems here, not on their tracker.

## Install
1. Extract `NuWorld-Switch.zip` to the root of your SD card. It puts `NuWorld.nro` and the level previews in `sdmc:/switch/NuWorld/` (the previews are optional: without them the game shows the original pictures). Updating from an older version: do the same and overwrite (or use the in-game updater).
2. Copy your disc image (PAL v1.03 / v2.01 or USA v1.00 / v1.01, `.iso` or `.bin` + `.cue`) to `sdmc:/switch/NuWorld/import/`.
3. Open the Homebrew Menu from a game holding **R** (or use a forwarder), start NuWorld, press **Import**, then **Start game**.

From 1.3 on NuWorld can update itself: it asks on the first start (say no and the console never goes online), and a new version is installed from the title menu with **ZL**, after its signature is checked. See [Updates](https://github.com/UluP-Labs/crashwoc-nuworld-nx/blob/main/docs/switch.md#updates).

Recommended: CPU 1683 MHz with sys-clk, GPU and memory at their stock clocks. The whole game plays like that: 60 fps in nearly every level, about 50 in the busiest (Crash and Burn, Compactor Reactor). **L3 + R3** open the debug menu.

Full guide: [docs/switch.md](https://github.com/UluP-Labs/crashwoc-nuworld-nx/blob/main/docs/switch.md). Switch port by Manu ([UluP Labs](https://github.com/UluP-Labs)) together with Claude (Anthropic's AI). GPL-3.0. Not affiliated with Nintendo, Activision or Sony.
