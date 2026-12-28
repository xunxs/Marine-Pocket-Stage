# 掌机选样笔记

这轮沿着“找一条声音、听它合不合拍、留下候选、拖进工程”走了一遍。下面的社区帖子描述的是个人经历，用来选取测试场景。掌机的表现以本地复测为准。

## 先听再放，两个时长该信谁

有位 REAPER 用户反馈，开启 Tempo Match 后，预听和放进工程听到的速度仍有差别。[用户反馈](https://www.reddit.com/r/Reaper/comments/1q5vt02/) REAPER 后续的更新记录也提到了预听设置与导入偏好冲突时的提示。[REAPER 7 更新记录](https://www.reaper.fm/download-old.php?ver=7x#:~:text=when%20tempo-match%20preview%20settings%20do%20not%20match%20global%20import%20preferences)

Bitwig 在浏览器里把预听和导入速度放在同一个选项下。选择原速或跟随工程，插入片段会沿用相应的播放方式。[Bitwig 浏览器手册](https://www.bitwig.com/userguide/latest/common_browser_elements/)

掌机里复现的是读数矛盾。一个 120 BPM、长 4 秒的 Loop 同步到 150 BPM 时，标题显示 3.20 秒，波形中点却显示 2.00 秒。现在标题、悬停时间和播放读数共用试听时长，中点约为 1.60 秒。拖入时只显示实际落点的时长。落点处有速度变化时，保留速度变化提示。无法同步时，原来的 SYNC 键变琥珀色，旁边说明原速播放的原因。

## 连听一排文件时，眼睛留在哪里

Live 12 的浏览器让用户用上下键连续试听，在同一块波形中定位。原速预听等模式有各自的定位限制。[Live 12 试听说明](https://www.ableton.com/en/live-manual/12/working-with-the-browser/#previewing-files) REAPER 的更新记录也专门提到如何标出仍在播放、但已离开选择的文件。[REAPER 7 更新记录](https://www.reaper.fm/download-old.php?ver=7x#:~:text=highlight%20filename%20of%20currently-playing%20file%20if%20not%20selected)

掌机保留一块主波形。粉色标出当前选择，薄荷色标出正在试听的文件。托盘沿用已保存的缩略波形，换选中项时不重新缩放。试听音量也容易和插入增益混淆，有用户曾专门询问拖入后看起来过响的问题。[用户讨论](https://www.reddit.com/r/Reaper/comments/1hx5yfs/) 现在 VOL 和 AUTO 的悬停提示先说明只影响预听。

## 给文件名和落点留位置

Live 12 保留名称列，搜索和筛选时才显示结果栏。清除搜索词和清除全部筛选各有入口。[Live 12 浏览器说明](https://www.ableton.com/en/live-manual/12/working-with-the-browser/#content-pane)

掌机选中 SNARE 等分类后，列表把原来重复显示分类的空间让给名称和来源。只有一页时收起翻页箭头。右击搜索框清词并保留分类，点 X 清除全部筛选。结果为空时，试听区收起无法执行的点击提示。

托盘已有六个位置，直接借用落点的波形区域说明操作。列表里的文件拖到空格显示 **+ KEEP**，拖到已有候选的格子显示 **IN USE**。托盘内部拖动时，空格显示 **MOVE**，已有候选的格子显示 **SWAP**。按 Esc 取消，候选顺序和工程内容都应保持原样。
