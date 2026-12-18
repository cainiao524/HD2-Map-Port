# CS2 地圖移植到 HELLDIVERS 2：摘要

2026-12-05 狀態：fy_iceworld remake、舊版 fy_iceworld、de_dust2 三張都完成，實測沒有問題。外觀、貼圖、碰撞都跟 CS2 一致，任務能完成也能撤離。dust2 的戰備球（v4 起）、鐵絲網透明（HQ-v1）、色調（HQ-v2 起）、室內燈（HQ-v4）實測正常。TCS 印模的佔地放大到蓋住整張 dust2，實測地形整平。

細節、格式筆記和每一版的測試紀錄在 [NOTES.md](NOTES.md)，這份只整理結論。

## 成果

| 地圖 | 來源 | 外觀 | 碰撞 | 地圖包 | 發佈包 |
|---|---|---|---|---|---|
| fy_iceworld remake | 創意工坊 3232823461 | 249 萬面、45 種材質，2 個 unit | 208 萬面 → 128 個網格形狀、43 個 unit | `zz.iceworld-remake-tcs` | `dist/IceWorld-Remake-v3.zip` |
| fy_iceworld（舊版） | CS2 的 maps/fy_iceworld.vpk | 9170 面、8 種材質 | 484 面 → 1 個網格形狀 | `zz.iceworld-vanilla-tcs` | `dist/IceWorld-Original-v3.zip` |
| de_dust2 | CS2 的 maps/de_dust2.vpk | 432 萬面、238 種材質，5 個 unit | 42 萬面 → 32 個網格形狀、11 個 unit | `zz.dust2-tcs` | `dist/Dust2-v4.zip` |
| de_dust2 最高畫質 | 同上，貼圖原解析度、透明裁切、色調、室內燈 | 11 個 unit，GPU 約 2 GB | 同上 | `zz.dust2-tcs` | `dist/Dust2-HQ-v4.zip` |
| de_mirage（城市印模，地塊 220 m 實測成功） | CS2 的 maps/de_mirage.vpk | 見下方「城市印模」 | 12.3 萬面 → 12 個網格形狀 | `zz.mirage-city` | `dist/Mirage-City-v1.zip` |
| gm_bf4shanghai（GMod；v1 實機能進任務但遠景太黑，v2 改 metal=False 待實測） | 本機 GMA，Workshop 3814870430；wsxfk1918／Nanawoakari，BF4 素材 EA/DICE | 512.722 萬面、493 種材質，9 個 unit；全包 GPU 0.719 GiB | 232.799 萬面 → 172 個網格形狀、58 個 unit，五種物理材質 | `zz.shanghai-tcs` | `dist/Shanghai-v1.zip`，私人測試，禁止再散布 |

- 每個發佈包都有三樣東西：
  - 主 mod `local.darkfluid-port`：三個包都一樣，裝一次就好。
  - 這張地圖的地圖包。
  - 房主用的 host-ops-test。
- 地圖包都改同一組 TCS 印模，所以一次只能啟用一個；跟暗流體的 `zz.darkfluid-resources` 也不能同時開。
- **上海包例外**：不附其他版本的 `local.darkfluid-port` 或 host-ops。沿用已裝的 **1.3.2**；把獨立的 `tcs_area_shanghai.txt` 複製到該 mod 資料夾，改名 `tcs_area.txt`。900 m 佔地中心為 (0,-43)，64 圓；上海內容與這個偏移仍待 Claude 安裝後實機驗收。前段用 `scripts/gmod_shanghai.py`，後段沿用 TCS 管線，詳見 NOTES 的 2026-12-06 上海段落。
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
   - 透明裁切（MASK）的材質（鐵絲網、鐵窗、植物）用遊戲的樹葉材質畫（`cutout=True`）；半透明（BLEND，貼花、招牌）還不畫。
   - glTF 的 baseColorFactor 是 CS2 的材質色調，要烘進顏色貼圖（`tint=True`），不然像 A 包的藍布會變灰。
   - 貼圖要帶完整 mip，檔頭用不串流的 `44dae7fc 0 ffffffff`。串流檔頭配單一 mip 會在開機時崩潰（cbble 包，`exe+0x5670b4`）。
3. **碰撞**：
   - CS2 的碰撞三角形原樣寫成 Havok 的 `hknpCompressedMeshShape`（`scripts/cms.py`）。
   - 每個網格形狀最多 2 萬面，每個碰撞 unit 掛 3 個 actor。
   - 碰撞 unit 沉到地底 30 m，形狀往上補回 30 m，避免畫出基底 unit 的紫色方塊。
   - playerclip、grenadeclip 和天空邊界不搬，不放空氣牆。
   - 物理材質依 CS2 的碰撞群組名對應到 concrete、stone、metal、wood、gravel。全部用 default 時，補給之類的戰備球在地圖上一直彈：它們要求落點附近有降落艙（hellpod）導航網格，而導航網格不收 default 材質的碰撞。
4. **印模**：
   - 刪掉原本的建築、道具、蒸汽、孢子樹和蟲卵，只留 1 顆蟲卵；沒有蟲卵，蟲卵目標會卡在 0/0。
   - 留下任務邏輯：控制器、3 座電池艙、按鈕和撤離點。
   - 連結表跟著擺放順序重新編號，S0 設定也一起清理。
   - 新資源一定要列進印模的 package 清單，否則不會載入。
5. **任務平台與高度**：
   - 地圖貼地：最低的可走地面落在印模地面上，比主地面低的地方才不會被地形填掉。舊版 fy_iceworld 抬 0 m，remake 抬 2.1 m，dust2 抬 4.5 m（`lift`）。
   - 以前用方塊碰撞時，蟲子尋路不認地圖碰撞，所以把地圖抬高 10–14 m。改成三角網格碰撞後，蟲子會照碰撞尋路，地圖就放回地面（v3）。
   - 任務目標和撤離點放在地圖南邊一座同高的平台上。
   - 地圖本身不改：進出地圖靠重新部署。

6. **燈光**（`scripts/lights.py`，`lights=True`）：
   - 遊戲自己的太陽和天空照戶外，不搬 CS2 的太陽，也不搬烘焙光照，地圖會跟著遊戲的時間變化。
   - CS2 室內大多靠光照貼圖的反彈光；編譯後的實體資料只剩 30 盞燈（純烘焙的燈被刪了）。改用遊戲原生的燈 unit（照抄 `content/env_ship/shiplight`，清掉船的引用）放在印模裡：
     - CS2 的燈實體裡在屋頂下的那些（dust2 19 盞），照位置、顏色搬過來；亮度 = 流明 / π × 3，範圍至少照得到正下方的地板（離地高度 × 2.5，最少 8 m）。只照 CS2 的範圍時，隧道吊燈只亮上半部。
     - 補光取代反彈光：每 4 m 一格，地板上方 20 m 內第一個面朝下，而且往 16 個方向、30° 仰角看有 75% 被地圖擋住，才放一盞暖色燈（dust2 104 盞）。只看「上方有東西」會在拱門、天橋底下放燈，室外到處是小光源。補光不跟時間變化。
   - 燈的座標：glTF (x, y, z) = CS2 (y, z, x) × 0.0254。
   - 金屬度：一律用預設 `metal=False`（HQ-v4 的外觀，使用者接受）。`metal=True` 是被否決的 HQ-v5 實驗，室外和遠景太黑；上海 v1 誤開後也一樣，v2 改回。新地圖不要開。
7. **放大印模佔地**（TCS，2026-12-05 實測成功）：
   - TCS 印模的佔地是一組圓（地形整平、外圍道具讓開的範圍），由 `local.darkfluid-port` 在載入時用 2024 年的圓建立，完全平坦只有約 140 m 見方。
   - `local.darkfluid-port` 1.3.1：mod 資料夾有 `tcs_area.txt`（每行 `circle x y r`，印模座標）就改用這些圓，兩個 TCS 印模共用。刪掉檔案恢復原狀。
   - 公開版載入器：`mods/stamp-loader`（`local.stamp-loader` 2.0.0），從 darkfluid-port 1.3.2 抽出、改成設定檔驅動，不限任務類型；附帶的 `stamps.txt` 是 TCS 預設，取代 darkfluid-port；`tcs_area.txt` 放在它的資料夾。已編譯，還沒實機驗證。
   - dust2 用 `tcs_area_dust2.txt`：35 個 40 m 圓，蓋住地圖、平台和外圍 15 m。地點項目的半徑不動（改大會讓 SpreadLocations 失敗）。
   - 連線時所有玩家都要用同一份 mod 和 `tcs_area.txt`。

## 城市印模（2026-12-04 起，2026-12-05 實測成功）

把地圖放進光能族城市任務「擊落母艦」（TAKE DOWN OVERSHIP，#148）的大炮印模，測試城市印模能不能用來移植地圖。第一張是 de_mirage。腳本是 `scripts/build_city_stamp.py`，細節在 NOTES.md「城市印模」。

- **印模：** 城市版的大炮印模有兩個，`c7ce516136b0e10f` 和 `5a54edf794bde5ed`，城市任務會從中抽一個，所以兩個都改。
  - 每個印模的 bundle 就是它的資源包（`f3a97a38f6fa1fc4`、`afa33110dba14c29`）。
  - 新資源放進那個 bundle 的 `.patch_0`，兩份內容一樣。
- **地塊只有 64 × 64 m。** 城市地面確實平，但印模只佔一個地塊，四周是城市自己的建築和道路。mirage 約 150 × 150 m，會蓋到旁邊的街區。
  - 解法（2026-12-05 實測成功）：code mod `local.city-stamp-lot`（`mods/city-stamp-lot/`）在載入後把記憶體裡 `generated_stamp_settings` 這兩個印模的佔地矩形改大。那個檔案是加密的 DL 檔，HellForge 補丁改不到。
  - 半寬寫在 `lot.txt`（`half 110` = 220 × 220 m）。取地圖半徑加約 34 m：156 m 時城市建築已讓開，但外圍興趣點的樹還會伸進來。
  - 0.1.0 的全記憶體掃描要 1～2 分鐘，太早進城市任務會在產生地圖時崩潰。0.2.0 先做快速查找（紀錄在 64 KB 邊界後 0x3F64），載入後幾秒內就改好；房主仍以日誌 `mod-local.city-stamp-lot.log` 出現「half size 32.0 -> 110.0」為準再開任務。
  - 不需要 darkfluid-port。
- **不改印模設定：** 擺放不增、不刪、不重排，S0 紀錄的編號都還有效，所以不必改共用的 `9ba626afa44a3aa3.patch_0`。
  - 這個包可以跟 TCS 地圖包、暗流體資源包同時啟用。
  - 我們的 unit 蓋掉 default 圖層裡沒有 S0 紀錄、沒有連結的擺放；不要的擺放沉到地下 1000 m。
- **任務邏輯：** 大炮、兩個鎖、地下的曲柄、控制台、目標標記和大炮底下的 kill volume 整組搬到地圖外圍的一塊平地上。
  - 「取得存取碼」等步驟目標在城市別處。撤離點由城市地圖自己放。
- **貼圖：** 從 mirage 開始帶完整 mip，檔頭仍是不串流的 `44dae7fc 0 ffffffff`。
- **開任務：** 房主 F11，光能族星球，任務組 17 或 18，自定義任務選 #148。

## 各類印模的佔地（2026-12-05 分析，只做了資料分析）

細節、欄位表、代表性印模鍵在 NOTES.md「印模佔地（登記面積）總整理」。工具 `analysis/stamp_footprints.py`。

- **兩份資料，分開看：**
  - 佔地 = `generated_stamp_settings` 的圓（h+0x00）和矩形（h+0x10）：地形整平、其他東西讓開的範圍。檔案是 4096 格的雜湊表（每格 0x70：鍵 + 0x68 的紀錄，格號 = 鍵 & 0xFFF），整個檔載入在 64 KB 對齊的位址，紀錄位址 = 基底 + 檔案位移。
  - 登記 = `generated_location_groups` 的地點項目：+0xD8 外接半徑（載入時由佔地算出，SpreadLocations 用它排間距）、+0x134/+0x138 子區、+0x148 淨空、+0x190 地圖類型（0 野外、2 殖民地、3 城市、5 工廠）、+0x60 難度。
- **規則：佔地可以放大，外接半徑不要改。** TCS 的 35 個圓、城市 220 m 的矩形都沒動半徑，實測正常；半徑改成 143～187 m 會一直重新產生。
- **主線、步驟、支線、POI 不在登記裡分**，是任務列的目標槽決定要哪種目標類型，再從登記裡挑符合這張地圖的印模。步驟也各自佔一個印模。

| 地圖 | 佔地形狀 | 典型大小 | 改法 | 狀態 |
|---|---|---|---|---|
| 野外（目標、據點、POI、撤離） | 1～18 個圓 | 目標外接中位 47 m（最大 220）、POI 4～53 m、補給箱 2～4 m | 換登記的形狀（`tcs_area.txt` 做法）或改共用紀錄的圓 | TCS 實測成功 |
| 城市地塊 | 1 個矩形 | 64 × 64 m | 改共用紀錄的矩形（`local.city-stamp-lot`） | 220 m 實測成功 |
| 城市其他、外緣 | 矩形 | 32～144 m | 同上 | 未測 |
| 殖民地內 / 外 | 32 m 格線的矩形 | 64～128 m / 30～160 m | 同上 | 未測 |
| 工廠（只有機器人） | 1 個矩形 | 22～132 m | 同上 | 未測 |

- **限制：** 佔地越大，其他印模越難放，全部放不下時地圖一直重新產生；改動要在第一次產生地圖之前完成；連線時每個玩家都自己產生地圖，所以都要用同一份 mod 和設定。

## 新增一張地圖

1. 用 Source2Viewer 匯出到 `extracted_<名稱>/glb` 和 `extracted_<名稱>/physglb`；要燈的話再匯出實體資料到 `extracted_<名稱>/ents`。
2. 在 `scripts/remake.py` 的 `MAPS` 加一筆設定：
   - 必填：資料夾、unit 名稱、貼圖前綴（tag）、不搬的碰撞網格、不畫的材質。
   - 視需要：抬高高度（讓最低的可走地面貼地）、貼圖上限、平台位置、`cutout`、`tint`、`lights`。
   - 地圖比 140 m 大時，照 `tcs_area_dust2.txt` 的做法產生一份圓，放進 TCS 載入器（`local.darkfluid-port` 或 `local.stamp-loader`）的資料夾，改名 `tcs_area.txt`。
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
| 蟲子穿牆 | 方塊碰撞時敵人尋路不看碰撞 | 改用三角網格碰撞後蟲子會照碰撞走，地圖不必再抬高 |
| 門走不過去 | 1 m 方塊近似碰撞 | 改用三角網格碰撞 |
| 沒有撤離點 | 降落點擺放跟著 default 圖層被刪 | 保留 S0 第 5 類紀錄指定的擺放 |
| 補給戰備球在地圖上一直彈 | 碰撞用 default 材質，沒有 hellpod 導航網格 | 依群組名用 concrete、stone、metal、wood、gravel |
| 屋頂丟不了補給（軌道可以） | 走不上去的屋頂沒有 hellpod 導航網格，原版也一樣 | 不用修 |
| 鐵絲網、鐵窗不見或是實心 | 靶場材質沒有透明裁切 | 用樹葉材質 2d75cc65（`cutout=True`） |
| 布料、物件顏色不對（灰色） | 沒套 baseColorFactor | 色調烘進貼圖（`tint=True`） |
| 室內全黑 | CS2 室內靠烘焙光照 | 遊戲原生燈 unit（`lights=True`） |
| 吊燈只照亮隧道上半部 | 照抄 CS2 的燈範圍，光到不了地板 | 範圍至少是離地高度 × 2.5 |
| 室外很多小光源 | 補光只看「上方有東西」，拱門、天橋底下也放 | 天空遮蔽判斷（16 方向 30°，75%） |
| 地圖外圍的樹、坡伸進地圖 | 印模佔地（TCS 的圓、城市的矩形）比地圖小 | TCS：`tcs_area.txt`；城市：`local.city-stamp-lot` |
| 開機崩潰（exe+0x5670b4） | 串流檔頭 `92b03b8c 1 3` 配單一 mip | 不串流檔頭加完整 mip |

## 檔案

| 檔案 | 用途 |
|---|---|
| `scripts/remake.py` | 各地圖設定、外觀、材質、碰撞三角形 |
| `scripts/build_tcs_iceworld.py` | 改寫 TCS 印模、產生地圖包 |
| `scripts/build_city_stamp.py` | 改寫城市大炮印模、產生地圖包（`stamp="city"` 的地圖） |
| `scripts/cms.py`、`scripts/cms_decode.py` | 三角網格碰撞的編碼器、解碼器 |
| `scripts/physics_writer.py`、`scripts/havok_tag.py` | physics 資源包裝、Havok tagfile |
| `scripts/lights.py` | 室內燈和補光的燈 unit 與擺放 |
| `tcs_area_dust2.txt` | dust2 用的 TCS 印模佔地圓（放進 TCS 載入器資料夾改名 `tcs_area.txt`） |
| `scripts/package.py` | 打包發佈資料夾和 zip |
| `../analysis/stamp_footprints.py` | 各類印模的佔地和登記（`summary` 印總表，給鍵印單一印模） |
| `../analysis/stamp_names_25480438.txt` | 印模鍵 → 名稱（115 個） |
| `samples/7d0c4ee7abd87998.physics` | 網格碰撞的範本（遊戲原檔） |
