# MARINE // Pocket Stage

[简体中文](../README.md) · [Packages](#choose-a-package) · [Try the panel](#try-the-panel) · [Connect AI](#connect-ai) · [MIT](../LICENSE) · [Asset notices](../NOTICE.md)

**Day and night themes for REAPER 7, with a dockable pixel-art panel.** This [local preview](../README.md#本地预览选包) is for Windows x64. The themes and panel work without Python or AI.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/pocket/night.png">
  <img src="images/pocket/day.png" alt="Pocket Stage with a character display on the left, transport and meters in the middle, and section progress and track controls on the right." width="1150">
</picture>

[Day · HOT DEBUT !!!](images/pocket/day.png) · [Night · MIDNIGHT](images/pocket/night.png)

## Choose a package

Install [REAPER 7 for Windows x64](https://www.reaper.fm/download.php) first. The main branch is a source preview. For downloads, see [public releases](https://github.com/xunxs/Marine-Pocket-Stage/releases). If you have the Windows test build, use the ZIPs provided alongside `BUILD.json`.

| Package | What you get |
| --- | --- |
| **`Full_Win64`** | Both themes, the panel and optional MCP. About 12 MB, including the offline manual (`Guide.html`). |
| `Theme_Win64` | Both themes and the panel. |
| `AddOn_Win64` | MCP for an existing Windows test profile. [Install in the target profile](mcp.en.md#addon) before running setup. |

Full already includes MCP. The three ZIP names share a build ID starting with `R`. Check it against `BUILD.json` and verify the downloads against `SHA256SUMS.txt`. The [root README](../README.md) lists the panel and MCP versions.

## Try the panel

Extract Full or Theme into a new writable folder. Double-click **`Start.cmd`** to open REAPER in a separate `Profile`. Skip `Install.lua` for a trial. Check audio and plug-in settings before opening a project copy.

1. Create two tracks in the blank project. Click a name in **TRACKS** to select that track in REAPER.
2. Click the wings in the top bar to give the current tool the whole window. Click again to bring the transport back. Use the small window icon next to the wings for a vertical layout.
3. Switch between **DAY** and **NIGHT**. The button names the theme you will switch to. In REAPER’s main window, press **Ctrl+Shift+P** to hide or restore the panel.

<p align="center">
  <a href="images/pocket/tracks.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/tracks.png" width="208"><img src="images/pocket/tracks.png" width="156" alt="TRACKS · Track list with Kick selected"></picture></a>
  <a href="images/pocket/rack.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/rack.png" width="208"><img src="images/pocket/rack.png" width="156" alt="FX RACK · Main and Crush in parallel"></picture></a>
  <a href="images/pocket/routing.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/routing.png" width="208"><img src="images/pocket/routing.png" width="156" alt="ROUTING · Sidechain to Bass on channels 3/4"></picture></a>
  <a href="images/pocket/samples.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/samples.png" width="208"><img src="images/pocket/samples.png" width="156" alt="SAMPLES · Snare preview below the file list"></picture></a>
</p>

[TRACKS](../README.md#tracks-轨道) · [FX RACK](../README.md#fx-rack-插件编组) · [ROUTING](../README.md#routing-路由) · [SAMPLES](../README.md#samples-采样库)

Open an image at full size, or use the links above for detailed controls in Chinese. The examples use Pocket Stage revision 28 and Windows preview test fixtures. Some meters and transport states are simulated. The packages contain no demo project or music.

**Find a sound.** With the panel focused, press `/` to search across tracks, plug-ins and samples. Use the arrow keys to highlight results. On a plug-in, `Enter` adds it to the track shown under **TARGET**. In **SAMPLES**, use **+ KEEP** to put up to six choices in **BASKET**.

**Check levels.** In the VU page, click a peak number or the bars to clear peak indicators. Clicking the **MASTER** label toggles master mute.

[Illustrated guide in Chinese](guide.md#从这里开始) · [Keyboard reference in Chinese](../README.md#快捷键速查) · [Upgrades and rollback in Chinese](upgrade.md)

## Connect AI

Start with read-only access. With Full, run `Setup_MCP.cmd` from the extracted root using 64-bit Python 3.11 or newer (3.12 recommended). Setup needs internet access. When it says **Ready**, select your project and choose **MCP OFF → READ** in the top bar. Follow the [client setup instructions](mcp.en.md#first-connection).

Try asking for the project tempo, time signature and track count. To review edits, switch to **ASK**, reconnect your client and inspect the preview before approving it. Hiding the panel leaves access active. Select **OFF** to disconnect and cancel pending or running tasks. A client may forward project data to a cloud model.

[Connection and recovery](mcp.en.md) · [Design principles in Chinese](mcp-architecture.md#三条设计哲学) · [Report a problem](https://github.com/xunxs/Marine-Pocket-Stage/issues)

MARINE is an unofficial DJMAX RESPECT V fan project. Original project code is [MIT licensed](../LICENSE). Artwork, characters, screenshots and other assets have [separate terms](../NOTICE.md).
