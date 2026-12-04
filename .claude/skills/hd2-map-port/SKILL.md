---
name: hd2-map-port
description: Port a map from another game (CS2 / Source 2 so far; GMod and s&box next) into HELLDIVERS 2 as the Deactivate TCS (#92) stamp, with the original look, exact triangle-mesh Havok collision, and the objectives and extraction on a platform outside the map. Use when the user wants to bring an external map into HD2, add a map to this pipeline, fix a ported map (collision, crashes, textures, objectives, extraction), or package a map release.
---

# HD2 地圖移植

把外部遊戲的地圖原樣放進 HELLDIVERS 2（構建 25480438、HellForge 0.5），取代「關閉 TCS」任務（#92）的印模內容。已完成三張 CS2 地圖：fy_iceworld remake、舊版 fy_iceworld、de_dust2，實測外觀、碰撞、任務、撤離都正常。

先讀 `docs/PORTING.md`（摘要）。查格式或過去的測試結果時讀 `docs/NOTES.md`。

## 規則

- **回覆一律用繁體中文**；程式碼註解可以用英文。
- **轉出的地圖和遊戲原檔不進 git**：
  - 轉出的地圖屬原作者（Valve、創意工坊作者）。
  - 遊戲原檔包括 `samples/` 的範本、stamp 設定和 `.patch_*`。
  - `.gitignore` 已排除 `extracted*/`、`build/`、`dist/`、`samples/*`、`reference/`。
- **不放空氣牆**：CS 的 playerclip、grenadeclip、sky 不搬。
- **地圖本身不改**：不為了連接平台而加坡道或開門，玩家靠重新部署進出地圖。
- **遊戲執行時不能覆蓋 mods 裡的檔案**：用背景迴圈等 `helldivers2.exe` 結束再複製。
- **除非使用者要求，不 commit、不 push。**

## 環境

- Python 3，需要 numpy、Pillow 和 lz4。Pillow 要新到能存 BC3 的 DDS，貼圖壓縮直接用它。
- Source2Viewer CLI 21.2 放在 `tools/source2viewer-21.2/`。
- 環境變數（預設是原作者機器上的路徑）：
  - `HD2_GAME_DATA`：遊戲 data 資料夾。
  - `HD2_DARKFLUID_RESOURCES`：暗流體移植的 `zz.darkfluid-resources`，TCS 印模的 bundle 從這裡取。
  - `HD2_DARKFLUID_PORT_DIR`：`local.darkfluid-port` mod 資料夾。
  - `HD2_HOST_OPS_ZIP`：房主用的 host-ops-test zip。
- 範本：`python -I scripts/fetch_samples.py`，從遊戲資料取出到 `samples/`。
- 靶場 mod 1.2.9 的 data 放在 `reference/firing-range-1.2.9/data`，材質和貼圖標頭從這裡仿製。

## 流程

1. **匯出**（Source 2 地圖）：
   - 外觀：`Source2Viewer-CLI -i <map>.vpk -f maps/<map>/world.vwrld_c --game steam:730/game/csgo --gltf_export_format glb --gltf_export_materials -o extracted_<名稱>/glb`
   - 碰撞：`-f maps/<map>/world_physics.vmdl_c`，輸出到 `extracted_<名稱>/physglb`。
   - 創意工坊的多檔 vpk 要先解開，再重新打成單一 vpk。Source2Viewer 只有從單一 vpk 匯出時才找得到 worldnodes。
   - 單位已是公尺。軸向 glTF (x, y, z) → HD2 (x, −z, y)。
2. **設定**：在 `scripts/remake.py` 的 `MAPS` 加一筆。
   - 必填：`root`、`map`、`name`、`tag`、`skip`（不搬的碰撞網格）、`skip_visual`。
   - 選填：
     - `skip_blend`：不畫所有 BLEND 材質。
     - `lift`：抬高高度，預設 10 m。
     - `tex_max`、`nrm_max`：顏色和法線貼圖的大小上限。
     - `platform_x`：平台中心 x。
     - `platform_rise`：平台頂比地圖主地面高多少。
     - `platform_overlap`：平台伸進地圖南緣多少。
   - 平台用的材質名加進 `build_tcs_iceworld.PLATFORM_MATERIALS`。
3. **建置**：`python -I scripts/build_tcs_iceworld.py <名稱>`，產出在 `build/tcs-<名稱>-keeplogic`。
   - 檢查輸出：
     - 碰撞三角形數、網格形狀數。
     - 每個外觀 unit 的 GPU 大小。
     - 最後一行 `read back OK`。
4. **打包**：
   - 在 `scripts/package.py` 的 `MAPS` 和 `PACKS` 各加一筆。
   - 執行 `python -I scripts/package.py <名稱> <發佈名>`，產出在 `dist/`。
5. **安裝與測試**：
   - 把地圖包複製到 HellForge 的 `mods/<PACKS 名稱>`。
   - 地圖包都改同一組 TCS 印模，只能啟用一個；跟 `zz.darkfluid-resources` 也不能同時開。
   - 房主按 F11 開 host-ops-test，選蟲族星球、任務組 6，自定義任務選 #92。
   - 測試清單：
     - 能進任務、外觀和貼圖正常。
     - 玩家擋得住、門和樓梯走得過。
     - 3 座電池艙和 1 顆蟲卵能完成。
     - 撤離點出現，能撤離。

## 設計重點（為什麼這樣做）

- **碰撞**：
  - `cms.py` 把 CS2 的碰撞三角形原樣寫成 `hknpCompressedMeshShape`，格式規則寫在檔頭。
  - 每個網格形狀最多 2 萬面，每個碰撞 unit 掛 3 個 actor：actor 旗標 1、種類 3、static 範本、過濾 default。
  - 方塊近似（`COLLISION = "boxes"`）會把門吃掉，只留作備用。
- **碰撞 unit 沉到地底 30 m**：基底 unit 5ae9 是 kill volume，在任務裡會畫出紫色 1 m 方塊。
- **抬高地圖**：敵人的尋路不認我們的碰撞，地圖貼地時蟲子會穿牆。
- **外觀拆成多個 unit**（每個 ≤ 120 萬頂點、≤ 64 種材質）：165 MB 的頂點緩衝在 `CreatePlacedResource` 失敗，開機就崩潰（`exe+0x6a9c1d`）。
- **印模**：
  - 新資源一定要列進印模的 package 清單，否則不會載入。
  - 重排擺放時，連結表（檔頭第 50 欄）要跟著重新編號。
  - 撤離點是 S0 第 5 類紀錄指定的擺放，不能刪。
  - 要留 1 顆蟲卵，否則蟲卵目標會卡在 0/0。

## 除錯

- 崩潰時先看 HellForge `logs/sessions/<id>/modloader.log` 的 `crash:` 行，找出崩潰位址和堆疊。
- 遊戲 exe 有加殼，反組譯要用解包後的映像，見 `docs/NOTES.md`。
- 碰撞有問題時：
  - 先用 `scripts/cms_decode.py` 把產出的 physics 解回三角形檢查。
  - 也可以參考 `build/cms/roundtrip.py`（不在庫裡）的做法：自己寫一份來回驗證。

## 下一步：GMod 和 s&box

前段要新寫，後段（網格碰撞、外觀 unit、印模、平台、打包）照用。

- **GMod**：
  - 地圖是 Source 1 的 BSP v20，例如 `garrysmod/maps/gm_construct.bsp`。
  - 外觀：從 faces 和 displacements 取。
  - 碰撞：用實心筆刷的面，排除 playerclip。
  - 貼圖：VTF，在 HL2 的 vpk 裡。
  - 道具：MDL，搭配 .phy。
- **s&box**：
  - 地圖是 scene（JSON），例如 `addons/flatgrass/Assets/maps/flatgrass/flatgrass.scene`。
  - 內容有 MeshComponent（編輯器網格）、地形，以及 ModelRenderer / ModelCollider 道具。
  - 道具模型可以用 Source2Viewer 匯出。
