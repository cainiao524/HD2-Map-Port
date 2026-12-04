# CS2 地圖移植到 HELLDIVERS 2：摘要

2026-12-04 狀態：fy_iceworld remake、舊版 fy_iceworld、de_dust2 三張都完成，實測沒有問題。外觀、貼圖、碰撞都跟 CS2 一致，任務能完成也能撤離。

細節、格式筆記和每一版的測試紀錄在 [NOTES.md](NOTES.md)，這份只整理結論。

## 成果

| 地圖 | 來源 | 外觀 | 碰撞 | 地圖包 | 發佈包 |
|---|---|---|---|---|---|
| fy_iceworld remake | 創意工坊 3232823461 | 249 萬面、45 種材質，2 個 unit | 208 萬面 → 128 個網格形狀、43 個 unit | `zz.iceworld-remake-tcs` | `dist/IceWorld-Remake-v2.zip` |
| fy_iceworld（舊版） | CS2 的 maps/fy_iceworld.vpk | 9170 面、8 種材質 | 484 面 → 1 個網格形狀 | `zz.iceworld-vanilla-tcs` | `dist/IceWorld-Original-v2.zip` |
| de_dust2 | CS2 的 maps/de_dust2.vpk | 432 萬面、238 種材質，5 個 unit | 42 萬面 → 32 個網格形狀、11 個 unit | `zz.dust2-tcs` | `dist/Dust2-v2.zip` |

- 每個發佈包都有三樣東西：
  - 主 mod `local.darkfluid-port`：三個包都一樣，裝一次就好。
  - 這張地圖的地圖包。
  - 房主用的 host-ops-test。
- 地圖包都改同一組 TCS 印模，所以一次只能啟用一個；跟暗流體的 `zz.darkfluid-resources` 也不能同時開。
- 轉出的地圖屬原作者（Valve、創意工坊作者），只放在本機，不上公開 GitHub。

## 做法

地圖放進「關閉 TCS」（任務 #92）的印模，取代印模原本的內容：

1. **匯出**：用 Source2Viewer CLI 從 vpk 匯出兩份 glb。
   - 外觀：`world.vwrld_c`，加上 `--gltf_export_materials`。
   - 碰撞：`world_physics.vmdl_c`。
   - 單位是公尺，軸向 glTF (x, y, z) → HD2 (x, −z, y)。
2. **外觀**：
   - 每個 glTF primitive 是一個網格組，用 u16 索引。
   - 拆成多個 unit，每個最多 120 萬頂點、64 種材質。dust2 單一 unit 時 165 MB 的頂點緩衝建不出來，開機就崩潰。
   - 材質仿靶場 mod：顏色貼圖 BC 壓縮，加上法線貼圖。
   - 需要透明裁切的材質（植物、鐵窗、貼花）先不畫。
3. **碰撞**：
   - CS2 的碰撞三角形原樣寫成 Havok 的 `hknpCompressedMeshShape`（`scripts/cms.py`）。
   - 每個網格形狀最多 2 萬面，每個碰撞 unit 掛 3 個 actor。
   - 碰撞 unit 沉到地底 30 m，形狀往上補回 30 m，避免畫出基底 unit 的紫色方塊。
   - playerclip、grenadeclip 和天空邊界不搬，不放空氣牆。
4. **印模**：
   - 刪掉原本的建築、道具、蒸汽、孢子樹和蟲卵，只留 1 顆蟲卵；沒有蟲卵，蟲卵目標會卡在 0/0。
   - 留下任務邏輯：控制器、3 座電池艙、按鈕和撤離點。
   - 連結表跟著擺放順序重新編號，S0 設定也一起清理。
   - 新資源一定要列進印模的 package 清單，否則不會載入。
5. **任務平台與抬高**：
   - 蟲子的尋路不認地圖的碰撞，所以整張地圖抬高：fy_iceworld 10 m，dust2 14 m。
   - 任務目標和撤離點放在地圖南邊一座同高的平台上。
   - 地圖本身不改：進出地圖靠重新部署。

## 新增一張地圖

1. 用 Source2Viewer 匯出到 `extracted_<名稱>/glb` 和 `extracted_<名稱>/physglb`。
2. 在 `scripts/remake.py` 的 `MAPS` 加一筆設定：
   - 必填：資料夾、unit 名稱、貼圖前綴（tag）、不搬的碰撞網格、不畫的材質。
   - 視需要：抬高高度、貼圖上限、平台位置。
3. 在 `scripts/package.py` 的 `MAPS` 和 `PACKS` 各加一筆：標題、說明、地圖包資料夾名。
4. 建置：`python -I build_tcs_iceworld.py <名稱>`，產出在 `build/tcs-<名稱>-keeplogic`。
5. 打包：`python -I package.py <名稱> <發佈名>`，產出在 `dist/`。

## 踩過的坑

| 現象 | 原因 | 解法 |
|---|---|---|
| 碰撞完全沒作用 | physics 沒列進印模的 package 清單 | 新資源全部加進 package |
| 玩家穿牆 | 碰撞過濾 f786f2a5 在任務地圖上擋不住玩家 | 改用 default（f2760503）或 terrain（a0d00a12） |
| 到處是紫色半透明方塊 | 基底 unit 5ae9 是 kill volume，會畫出 1 m 方塊 | 碰撞 unit 沉到地底 30 m |
| 載入任務崩潰（exe+0xd827de） | 單一形狀的 actor 用了複合形狀才有的旗標 | actor 旗標 1、種類只寫低位元組 |
| 開機崩潰（exe+0x6a9c1d） | 外觀 unit 太大，CreatePlacedResource 失敗 | 外觀拆成多個 unit |
| 蟲子穿牆 | 敵人尋路不看碰撞 | 地圖抬高 |
| 門走不過去 | 1 m 方塊近似碰撞 | 改用三角網格碰撞 |
| 沒有撤離點 | 降落點擺放跟著 default 圖層被刪 | 保留 S0 第 5 類紀錄指定的擺放 |

## 檔案

| 檔案 | 用途 |
|---|---|
| `scripts/remake.py` | 各地圖設定、外觀、材質、碰撞三角形 |
| `scripts/build_tcs_iceworld.py` | 改寫 TCS 印模、產生地圖包 |
| `scripts/cms.py`、`scripts/cms_decode.py` | 三角網格碰撞的編碼器、解碼器 |
| `scripts/physics_writer.py`、`scripts/havok_tag.py` | physics 資源包裝、Havok tagfile |
| `scripts/package.py` | 打包發佈資料夾和 zip |
| `samples/7d0c4ee7abd87998.physics` | 網格碰撞的範本（遊戲原檔） |
