# MARINE // Pocket Stage

[简体中文](../README.md) · [Packages](#choose-a-package) · [Try the panel](#try-the-panel) · [Connect AI](#connect-ai) · [MIT](../LICENSE) · [Asset notices](../NOTICE.md)

**Three themes for REAPER 7, with a dockable pixel-art panel.** Use the themes and panel on [Windows x64 or macOS](../README.md#选择安装包) without Python or AI. MCP is optional on Windows.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/pocket/night.png">
  <img src="images/pocket/day.png" alt="Pocket Stage with a character display on the left, transport and meters in the middle, and section progress and track controls on the right." width="1150">
</picture>

[Day · HOT DEBUT !!!](images/pocket/day.png) · [Night · MIDNIGHT](images/pocket/night.png) · [Midnight Blue with Quiet](images/pocket/blue.png)

**Pocket Stage 5.3.0** · Choose Midnight Blue from the theme menu. In the portrait **SAMPLES** view, click **A− / A+** beside search for four text sizes. Right-click either key to reset.

**MCP 1.3.1** · A full preview lists the planned notes for new and replacement MIDI clips. Reread the area references when the selection changes.

**IN MIX → TRANS** aligns sample onsets at the source sample rate. Hold Shift and scroll over TRANS to nudge the result by 1 ms per step. On Windows, [read the current selection](mcp.en.md#read-the-current-selection-cursors-and-fx) and check several MIDI clips together. With [MARINE MCP 1.3.1](mcp.en.md#work-on-a-sound-together), point out a moment or show the change you made by hand. You decide which feedback to share.

**“Add drums here. Leave the gaps.”** Draw across empty tracks in REAPER. On Windows, Alt-right-drag makes a Razor Edit area and Shift-Alt-right-drag adds another. Or use [TRACKS → RAZOR](mcp.en.md#work-inside-an-area) to borrow the timing of a few piano items. With Windows MCP, ask to hear the drums with the piano and leave the piano untouched.

**Hear a note edit first** · Select notes in the piano roll on Windows and ask to hear them 12.5 ms earlier and 10 velocity units softer. [Compare the result](mcp.en.md#preview-and-review) in a temporary copy. The original stays unchanged by default. For levels alone, a measurement can close automatically. You can [limit the edit](mcp.en.md#work-on-part-of-a-midi-item) to the middle hit while listening to the surrounding phrase, then build on a version you liked. If the model points to an excerpt on the deck, you choose whether to play it or send feedback.

**Hear B and keep A.** While comparing a sample in IN MIX on Windows, [choose the source](mcp.en.md) for an MCP audition or export. Confirm B in REAPER to hear its current alignment and MATCH trim. The original take stays in place.

Track names align left in all three themes. Mixer titles use centered semibold text. The mixer and portrait panel have larger controls. Choose **Quiet - 静海** for the mixer alone to keep the hearts on the track panel.

## Choose a package

Install [REAPER 7](https://www.reaper.fm/download.php) first. Open the [5.3.0 release page](https://github.com/xunxs/Marine-Pocket-Stage/releases/tag/v5.3.0) and choose a ZIP by its filename ending under **Assets**. Use REAPER 7 Universal on Mac.

| Package | What you get |
| --- | --- |
| **`Full_Win64`** | All three themes, the panel and optional MCP on Windows x64. No separate AddOn needed. |
| `Theme_Win64` | All three themes and the panel for Windows x64. |
| `AddOn_Win64` | MCP for an existing Windows x64 profile. [Install in the target profile](mcp.en.md#addon) before running setup. |
| `Theme_macOS` | All three themes and the panel for macOS 11 or later. [Mac setup in Chinese](macos.md). |

Upgrading? Back up your profile and client settings. Keep the panel, native modules and optional MCP service on the same build. The four ZIPs in this [release](https://github.com/xunxs/Marine-Pocket-Stage/releases) share a build ID starting with `R`. Check it against `BUILD.json` and verify the downloads against `SHA256SUMS.txt`. The [root README](../README.md) lists the panel and MCP versions.

## Try the panel

Extract Full or Theme into a new writable folder. Double-click **`Start.cmd`** on Windows or **`Start.command`** on Mac to open REAPER in a separate `Profile`. Skip `Install.lua` for a trial. Check audio and plug-in settings before opening a project copy. Open `Guide.html` for the offline manual in Chinese.

**Upgrading?** Back up your projects, REAPER resource folder and client settings. Keep the old `Profile` separate. To update your regular REAPER installation, run `Install.lua` from the matching Theme package via the action list and restart REAPER. Update MCP components together and check your client paths.

The Mac package includes an experimental wallpaper feature. Its extension is not notarized by Apple. Mac tests use an isolated REAPER 7.86 profile on Apple silicon and Intel to check startup, all six tabs, theme switching, hiding and reopening the panel, and the measured level of a test tone. Physical audio interfaces and Chinese input methods are outside that scope. MCP and smooth wheel scrolling are available only on Windows x64.

1. Create two tracks in the blank project. Click a name in **TRACKS** to select that track in REAPER.
2. Click the wings in the top bar to give the current tool the whole window. Click again to bring the transport back. Use the small window icon next to the wings for a vertical layout.
3. Right-click **DAY / NIGHT / BLUE** to choose a palette. Click to switch between day and your last dark theme. In REAPER’s main window, press **Ctrl+Shift+P** on Windows or **⌘+Shift+P** on Mac to hide or restore the panel.

<p align="center">
  <a href="images/pocket/tracks.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/tracks.png" width="208"><img src="images/pocket/tracks.png" width="156" alt="TRACKS · Track list with Kick selected"></picture></a>
  <a href="images/pocket/rack.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/rack.png" width="208"><img src="images/pocket/rack.png" width="156" alt="FX RACK · Main and Crush in parallel"></picture></a>
  <a href="images/pocket/routing.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/routing.png" width="208"><img src="images/pocket/routing.png" width="156" alt="ROUTING · Sidechain to Bass on channels 3/4"></picture></a>
  <a href="images/pocket/samples.png"><picture><source media="(min-width: 920px)" srcset="images/pocket/samples.png" width="208"><img src="images/pocket/samples.png" width="156" alt="SAMPLES · Snare preview below the file list"></picture></a>
</p>

[TRACKS](../README.md#tracks-轨道) · [FX RACK](../README.md#fx-rack-插件编组) · [ROUTING](../README.md#routing-路由) · [SAMPLES](../README.md#samples-采样库)

Open an image at full size, or use the links above for detailed controls in Chinese. The screenshots come from Pocket Stage revision 28 and pre-release test projects on Windows. Some meters and transport states are simulated. The packages contain no demo project or music.

**Find a sound.** With the panel focused, press `/` to search across tracks, plug-ins and samples. Use the arrow keys to highlight results. On a plug-in, `Enter` adds it to the track shown under **TARGET**. In **SAMPLES**, use **+ KEEP** to put up to six choices in **BASKET**.

**Check levels.** In the VU page, click a peak number or the bars to clear peak indicators. Clicking the **MASTER** label toggles master mute.

[Illustrated guide in Chinese](guide.md#从这里开始) · [Keyboard reference in Chinese](../README.md#快捷键速查) · [Upgrades and rollback in Chinese](upgrade.md)

## Connect AI

On Windows x64, start with read-only access. With Full, run `Setup_MCP.cmd` from the extracted root using 64-bit Python 3.11 or newer (3.12 recommended). Setup needs internet access. When it says **Ready**, select your project and choose **MCP OFF → READ** in the top bar. Follow the [client setup instructions](mcp.en.md#first-connection).

Try asking for the project tempo, time signature and track count. To review edits, switch to **ASK**, reconnect your client and inspect the preview before approving it. Hiding the panel leaves access active. Select **OFF** to disconnect and cancel pending or running tasks. A client may forward project data to a cloud model.

Set a channel per note when creating or replacing a MIDI part, or insert a WAV from a subfolder of the project’s `Media` directory. To [hear one short passage](mcp.en.md#listen-once), specify a time window and a signal point. Audio stays local unless sharing is requested and authorized.

You can also [work on a sound together](mcp.en.md#work-on-a-sound-together). Show the model what changed when you turned a knob. Mark a specific moment in a particular mix, or take over an adjustable trial and make your own version. Each of these steps is optional.

[Connection and recovery](mcp.en.md) · [Design principles in Chinese](mcp-architecture.md#三条设计哲学) · [Report a problem](https://github.com/xunxs/Marine-Pocket-Stage/issues)

MARINE is an unofficial DJMAX RESPECT V fan project. Original project code is [MIT licensed](../LICENSE). Artwork, characters, screenshots and other assets have [separate terms](../NOTICE.md).
