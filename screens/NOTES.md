# 遊戲裡的影片螢幕與 Bad Apple!! 測試（構建 25480438，2026-12-05）

目標：做出像戰地 4「上海之圍」那種在任務地圖裡播自己影片的大螢幕。第一步用 `BadApple.mp4`
確認換影片的流程。

## 結論

| 螢幕 | 怎麼做的 | 能不能換成自己的影片 |
|---|---|---|
| 艦橋／艦上螢幕 | Bink 2 影片，遊戲程式碼播放，畫面寫進材質 `ship_video` 的貼圖槽 | 可以：替換影片資源（純資料 patch） |
| 新兵訓練關的電視 | Bink 2 影片，教學關程式碼播放，材質 `tutorial_video` | 可以：替換影片資源（純資料 patch） |
| 城市電視、機場宣傳螢幕 | **不是影片**：靜態貼圖或翻頁圖集（`AtlasSize` 2×8＝16 格） | 只能換貼圖；要真的播影片得另外放一塊螢幕 |
| 任意任務、任意位置 | 遊戲 Lua 有 Stingray 的 `VideoPlayer`、`World.create_world_gui`、`Gui.video_3d` | 用 Lua addon 在地圖裡生成 3D 影片螢幕（實驗中） |

「哪支影片播在哪個螢幕」不在任何資料資源裡（全面掃過關卡、實體、預製件、unit、材質都沒有引用影片），是程式碼寫死的。
所以純資料只能**替換既有影片的內容**，要在一般任務裡放影片螢幕只能走 Lua。

## 影片資源格式

- 類型 `bk2`（`h64("bk2")` = `5ee65304478f8db5`；HD2SDK 叫它 bik2，FileDiver 叫 bik）。遊戲裡共 181 支、約 7.6 GB。
- 主檔 16 位元組：`e9 03 00 00` 加 12 個 0（每支都一樣）。stream 就是**原封不動的 .bk2 檔**，沒有 gpu 部分。
- 全部是 `KB2n` 容器，標頭 +0x24 旗標 `0x40012`。大部分 1920×1080、30 fps、**沒有音軌**（聲音另走 Wwise）。
  例外：開場 `c4038098ec6384ab` 3840×2160、`3d7f04931c0dd5f2` 4K 60 fps 有音軌、`ec13350eccc9b960` 256×256。
- 影片包：每支大影片各自一個包（封存檔名就是包名），另外：

| 包 | 封存檔 | 內容 |
|---|---|---|
| `packages/generated/videos/videos_ship_small` | `883e7f665951e165` | 艦上小螢幕 5 支（`3901b94adf0487a5` 120 格、`72f92b74e64f25fa` 432 格、`77cdf8fc5e7995d6` 120 格、`879ef32c8c87a872` 300 格、`99e6f63033a48f85` 120 格），被 `packages/content/ship` 引用 |
| `packages/generated/videos/videos_stratagems` | `e4d793e60c63aa56` | 96 支戰略配備預覽影片（2048×768），例如 `content/videos/stratagems/tank` = `789381eb85799a1c` |
| `packages/generated/videos/video_tutorial_idle_flag` | `eb875b898e74d189` | 訓練關電視 `7b554b4e5cde80b8`（900 格 1080p） |
| `packages/generated/videos/video_arrowhead_logo` | `24b0d81229db822b` | 開機 logo `c08afc84be2bc3fa` |

## 艦橋

- 螢幕 unit：`content/env_ship/propaganda_screen`（`8a8eaf08882e8854`），由艦上關卡 `e3757ec36afd88fa` 擺放，封存檔 `fc5b6bff0db90aab`（`packages/content/ship`）。
- 材質 `content/art_shared/materials/ship_video`（`e42269f0b570364d`，沒有父材質，自帶著色器）：貼圖槽
  `ShipVideoTextureY / R / B`（Bink 的 Y、Cr、Cb 平面）與 `ShipVideoUi`，預設都是 1×1 假貼圖。
- 播放系統：unit `content/env_ship/bridge/bridge_ship_video_system`（`a3f130ed14cf40c3`，實體列 195，只有 UnitComponent），
  由關卡 `4d7dbdaf114d7e6a` 擺放。程式碼解碼影片後把三個平面綁到所有 `ShipVideoTexture*` 槽。
- 艦上的大新聞影片（1080p、30～140 秒）各自一個包，哪支在播由程式碼決定；這次的測試先換 `videos_ship_small` 的 5 支。

## 新兵訓練關的電視

- unit `2488f643c00e8620`（名稱未知），在訓練關關卡 `eb2ad166c51bb60f`（封存檔 `09985dc611a3a8b6`）與
  `packages/content/mission_tutorial`（`3b2c86dd5b316eb2`）裡。
- 材質 `content/art_shared/materials/tutorial_video`（`a09264d6fdbcb283`），父材質 `content/art_shared/base_shaders/video`
  （`fe343b023c9c3106`），貼圖槽 `ScreenVideoTextureY / R / B`，`EmissiveIntensity` 3。
- 影片應是 `video_tutorial_idle_flag`（`7b554b4e5cde80b8`）：唯一跟訓練關有關的影片包。未實際看過畫面確認。
- 介面影片材質是第三種：`content/ui/shared/material/ui_video`（`ffb5c03c43ee646d`，在 `packages/boot`，永遠載入），
  父材質 `base_shaders/ui_video`，貼圖槽 `UiVideoTexture*`。

## 城市螢幕（不是影片）

| 物件 | unit | 螢幕材質 | 內容 |
|---|---|---|---|
| `colonies/props/colony_tv_01` | `00094422fbeecae9` | `a0450af5c01e31bb` | `InputImage` `37658b9553b3e6b7` 2048×512，`AtlasSize` 1×1（靜態） |
| `colonies/props/colony_tv_02`、`_05` | `44c59c5d2f4f0096`、`7c26905cff7a193f` | `e15deb97438afd19` | `InputImage` `b0556c2a84fd0d0c` 2048×2048，`AtlasSize` 2×8（16 格翻頁） |
| `industrial/airport/propaganda_screen_01`、`_02` | `3f52eb9fc33d074b`、`c581d2f10a82b10b` | `a92025242afbc72c`、`4736260b8a971778` | 父材質 `props/prop_emissive`，自發光貼圖 512×256（靜態） |
| `colonies/props/colony_billboard_01` | `4c0ad6ed6d8e026d` | 只有城市通用材質 | 沒有螢幕 |

（路徑前綴都是 `content/env_super_earth/`。）

電視用的是 CRT 螢幕著色器（父材質 `2f8279894fea04c5`）：`InputImage` 加 `ScreenRect`、`AtlasSize`、`EmissiveAmount`、
`DistortionAmount`、`ArtifactsAmount`、`LightBleedAmount`、`DirtAmount` 等，掃描線與髒污效果來自 `screen_distort`、
`screen_lightbleed`、`screen_roughness`、`dirt_mask`。翻頁速度寫在著色器裡，材質沒有速度參數。

## 公開 mod 的做法

- Nexus 上換影片的 mod 幾乎都是**換開場影片**：HELLMARINES Intro（2258）、NIKKE Intro（15322）、Darktide Trailer
  Intro（7174）、Arcane Intro（7991）、House M.D Intro（8859）、Illuminate Intro（1472）、Armored Core（9980）等。
  做法都是開機封存檔 `9ba626afa44a3aa3` 的 `.patch_0` ＋ `.stream`。Nexus 頁面有 Cloudflare 人機驗證，這次讀不到內文。
- 沒找到換艦橋或地圖螢幕影片的公開 mod。
- 最完整的公開工具是 [hd2-intro-modder](https://github.com/XccQ114/hd2-intro-modder)（GitHub，CC BY-NC 4.0）：
  - 編碼：RAD Video Tools `radvideo64.exe bink2c <in> <out.bk2> /V6344`。`/V6344` 讓旗標變 `0x40012`；
    沒有 `/V` 時是 `0x40010`，作者說會當機。RAD Video Tools 2026.11 版寫出 `0x08040012`，作者拒用；2025.05、2026.06 版可用。
  - 小於 720p 會花屏，所以先用 ffmpeg 放大到 1280×720；大於 1440p 縮到 2560×1440；最高 60 fps。
  - 路徑有中文會讓 radvideo64 卡住，要先複製到英文暫存資料夾。
  - 開場的聲音是 stream 開頭的一段 Wwise Vorbis `.wem`（用 WwiseConsole 轉），不是 Bink 音軌。
- ffmpeg 沒有 Bink 2 編碼器（只有 Bink 1 解碼），所以一定要 RAD Video Tools。

## 轉檔（BadApple.mp4）

- 原檔：480×360（4:3）、30 fps、3 分 39 秒（6570 格）、AAC 立體聲。
- `screens/build_badapple.py encode`：ffmpeg 放大到 960×720、左右補黑到 1280×720（16:9）、30 fps、去掉聲音，
  再交給 `radvideo64 bink2c ... /V6344`，最後檢查 `KB2n`、旗標 `0x40012`、高度 ≥ 720。
- 本機有 ffmpeg（`ffmpeg`），**沒有 RAD Video Tools**，要下載
  （免費，radgametools.com）。
- 聲音：遊戲的螢幕影片都沒有音軌，這次先做無聲。要有聲音得把音樂轉成 Wwise `.wem`，再從 Lua 用 `WwiseWorld` 播
  （API 表裡有 `Wwise`、`WwiseWorld`），之後再做。

## 測試包 `screens/dist/BadApple-TV`（HellForge pack）

`python -I screens/build_badapple.py pack <badapple.bk2>` 產生，三個選項可在 Mods 頁面分別開關：

| 選項 | 檔案 | 效果 |
|---|---|---|
| 新兵訓練電視 | `tutorial/eb875b898e74d189.patch_0` | 訓練關電視播 BA（純資料） |
| 艦上螢幕 | `bridge/883e7f665951e165.patch_0` | `videos_ship_small` 5 支全換成 BA，共用同一段 stream（純資料） |
| SOS 信標大螢幕（實驗） | `beacon/e4d793e60c63aa56.patch_0` ＋ `beacon/9ba626afa44a3aa3.patch_0` | 戰車配備預覽影片換成 BA，加上 Lua addon |

只動 patch，不改遊戲原檔；安裝要等遊戲關閉。

### SOS 信標大螢幕（Lua addon `screens/addon/badapple_tv.lua`）

- 需要 Bingus Shared Loader（目前在 hellforge-mods.json 裡是停用的）與 HellForge。不需要 HD2Runtime。
- 做法：透過 HellForge 的 Lua 橋接（`hellforge_modloader.dll` 的 `hellforge_lua_listen/poll`）收「戰略配備」事件，
  丟出 SOS 信標（類型 145）後：`hellforge_lua_load_package` 載入 `videos_stratagems` 包 →
  `World.create_video_player(world, 'content/videos/stratagems/tank', true)` →
  `World.create_world_gui(world, 單位矩陣, 1, 1)` → 兩片背對背的 `Gui.video_3d`（材質 `ui_video`），16×9 m，
  底邊離信標 1.5 m。再丟一次 SOS 會搬過去；任務結束就放掉。
- 根據：Bingus 日誌（`%LOCALAPPDATA%\CowboyBingus\Helldivers2\Logs\FirstPerson.log`）列出的 stingray API 表有
  `VideoPlayer`、`World.create_video_player / destroy_video_player / create_world_gui`、
  `Gui.video / video_3d / update_video_3d / destroy_video_3d / has_video_player`。`Application` 沒有 `resource_package`，
  所以載包要靠 HellForge。
- **未證實的地方**（每一步都先寫日誌再呼叫，當機時看 `BadAppleTV.log` 最後一行就知道是哪一步）：
  1. HellForge 的 `load_package` 只收它目錄（`mappings/references.json`）裡的包，`videos_stratagems` 可能被拒，
     拒絕原因會寫進日誌。被拒就改用 HellForge 資料規格的「自己的包」（`"package": ..., "load": "session"`）。
  2. 三個引擎函式的參數順序照 Stingray 文件寫；HD2 的綁定不檢查參數，錯了會直接當機。
  3. `ui_video` 材質的貼圖槽是 `UiVideoTexture*`，`Gui.video_3d` 會不會把畫面綁到這三個槽未知；
     不行就改試 `tutorial_video`（`ScreenVideoTexture*`）。
  4. 3D GUI 的平面假設是本地 x（右）、z（上），朝 -y；如果螢幕是平躺的，改轉軸。
- HellForge 的事件佇列是所有 Lua mod 共用一個，HD2Runtime 也會取，兩者同時啟用時可能互搶事件。

## 怎麼換城市大螢幕

1. **真的播影片（建議）**：用上面的 Lua 螢幕，不靠信標，而是放在固定座標。座標從城市地塊的關卡資料找
   `colony_tv_*` 或建築牆面的擺放位置（`iceworld/scripts/build_city_stamp.py` 已經會讀城市印模的擺放），
   在任務開始（`HF_ON_MISSION_START`）時生成。尺寸、朝向照建築牆面調；可以多塊共用一個 `VideoPlayer`。
2. **只換畫面、不播影片**：替換 `colony_tv_02/05` 的 `InputImage`（`b0556c2a84fd0d0c`）成自己的圖集，並在材質
   `e15deb97438afd19` 改 `AtlasSize`（最多可到 8×8 或 16×16，但每格解析度會變低、翻頁速度固定）。
   影響所有用這個材質的城市電視。這條路使用者已決定不走。

## 待辦

- [ ] 下載 RAD Video Tools（需使用者同意），轉出 `badapple.bk2`，`pack` 出測試包。
- [ ] 使用者確認後安裝（遊戲關閉時），依序測：艦上螢幕 → 訓練電視 → SOS 信標大螢幕。
- [ ] 依 `BadAppleTV.log` 修正 Lua 螢幕；成功後做城市固定位置版本與 Wwise 聲音。
