---
name: video-screens-badapple
description: HD2 影片螢幕研究與 Bad Apple 測試包（2026-12-05）：bk2 格式、艦橋／訓練電視可換、城市電視是翻頁貼圖、Lua VideoPlayer 路線；細節在 screens/NOTES.md
metadata:
  node_type: memory
  type: project
  originSessionId: 38a0c569-ba72-46bd-aff6-e379c917e154
  modified: 2026-12-05T11:25:16.035Z
---

2026-12-05：使用者要做「上海之圍」式的任務地圖大螢幕，先用 BadApple.mp4 測。細節全在 `screens/NOTES.md`，腳本 `screens/build_badapple.py`、addon `screens/addon/badapple_tv.lua`。

- 影片類型 `bk2`（5ee65304478f8db5），主檔 16 B `e9 03 00 00`+0，stream 就是 .bk2（KB2n、旗標 0x40012、多半無音軌）。播哪支是程式碼寫死，資料裡沒有引用。
- 使用者決定：城市電視（翻頁貼圖）不管，改成「把電視搬進任務播 BA」→ Lua 路線：stingray 有 VideoPlayer、World.create_video_player/create_world_gui、Gui.video_3d；載包靠 HellForge Lua 橋接 load_package。
- 編碼要 RAD Video Tools（bink2c /V6344，2025.05 或 2026.06 版）；本機沒有，下載前要問使用者。

**Why:** 下一次接手時要知道哪些已證實、哪些還沒在遊戲裡測過（Lua 三個引擎函式的參數、load_package 會不會拒 videos_stratagems）。
**How to apply:** 先看 screens/NOTES.md 的「待辦」；遊戲測試結果看 Bingus 日誌 BadAppleTV.log。相關：[[hd2-port-rules]]、[[iceworld-stamp-project]]
