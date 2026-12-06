# fy_iceworld → HD2 印模：格式筆記與進度

遊戲 build 25480438（HellForgev5 的遊戲副本 `F:\Game\A\HD2\HellForgev5\game\data`）。`extracted/` 與 `build/` 是轉出的地圖資源，屬工作坊作者，不要放進公開庫。

## 來源

- 地圖：`F:\Game\Steam\steamapps\common\Counter-Strike Global Offensive\game\csgo\maps\fy_iceworld.vpk`（15 MB，2026-03-14）
  - **注意（2026-12-03 發現）：這不是使用者要的那張。** 使用者要的是創意工坊 3232823461「fy_iceworld remake」，檔案在 `F:\Game\Steam\steamapps\workshop\content\730\3232823461\`：`_dir.vpk` 加 `_000`～`_003`，約 510 MB。目前 extracted/ 和 build/ 全部是從上面那個 15 MB 的檔案轉出來的。
- 工具：Source2Viewer CLI 21.2（`tools/source2viewer-21.2/`，zip SHA-256 `baf2c34a…41ba`，與 GitHub 公布值相同）
- `extracted/glb/…/world.glb`：外觀（79 個網格、8 種材質）；`extracted/physglb/…/world_physics_physics.glb`：碰撞
- 單位已是公尺（1 CS 單位 = 2.54 cm）。地圖 39 × 49 m，牆高 4.88 m。

## remake（創意工坊 3232823461，`scripts/remake.py`，目前的 MAP）

- 解包：
  - 工作坊 `_dir.vpk` → `extracted_remake/raw`，裡面還有一層 `maps/fy_iceworld_remake.vpk`，再解一次。
  - 全部重新打成 `extracted_remake/src/combined.vpk`（Source2Viewer 只有從單一 vpk 匯出時才找得到 worldnodes）。
  - 指令：`Source2Viewer-CLI -i combined.vpk -f maps/fy_iceworld_remake/world.vwrld_c --game steam:730/game/csgo --gltf_export_format glb --gltf_export_materials -o glb`。
  - 碰撞另外匯出：`-f maps/fy_iceworld_remake/world_physics.vmdl_c`，得到 world_physics_physics.glb。
- 規模：
  - 外觀 249 萬面、156 組（每組 < 65536 個頂點）、53 個材質槽（45 種），貼圖多為 4K。
  - 碰撞的 physics_group 是 208 萬面的三角網格，另有岩石、車子、木箱等小組。
- 碰撞（`remake.py`）：
  - 地形三角網格改成高度柱：1 m 格子、0.5 m 高度級距，相鄰同高的格子合併。9239 格 → 1021 個方塊。
  - 小組每個連通塊做凸包，失敗時用外框方塊。
  - playerclip 和 sky 不搬。
- 外觀：numpy 版（`glb_np.py`），每組一個網格組，用 u16 索引，不加反面。貼圖縮到 1024。
- 第八版（22:46 安裝）：
  - 碰撞 1057 個 actor，分成 133 個 unit。
  - 外觀 GPU 資料 85 MB，整包 264 MB。
- 第八版實測（2026-12-03 晚）：
  - 貼圖正常（CS 原貼圖），但比 CS 平、糊。
  - 地圖懸空，完全沒有碰撞。
  - 懸空小物件又出現。
  - 主線目標有 UI，但找不到實體。
  - 樹片（tree cards）不透明。
- 原因：
  - 懸空：地圖以碰撞最低點為 z 0，但主地面比最低點高 2.9 m。
  - 小物件：TCS-B 的實體池有 172 筆（筆數在檔頭 u32 第 27 個），程式卻拿下一個檔頭位移當表尾，只沉下 35 筆。
  - 目標：電池筒、底座、按鈕、蟲卵都跟著邏輯圖層沉到 −1000 m。
  - 關卡連結表（檔頭 u32 第 50 個；每筆擺放一個位移，指向 {數量, 擺放編號…}）存的是舊編號，重排後全部指錯。TCS-A 的連結：
    - 控制器 #1600 → 按鈕 1606、1623、1622 和 #364（default 圖層的 976f9fad，已刪）。
    - 每個按鈕 → 控制器、電池柱、底座。
    - 電池柱 #1596 → #364。
  - 碰撞：actor 掛在新增的節點上。遊戲自己的 5ae9 actor 是「名字 = 既有節點 4362dbe0、掛在根節點 4a182741」。艦橋測試成功的也是既有名字加根節點。
    - 靶場 mod 的 actor 名字不在 unit 裡也有碰撞，但它的節點是既有節點。
- 第九版的修正：
  - 主地面（柱高眾數）放在 z +0.2。柱狀方塊從 −2 m 起。
  - 實體池照第 27 個欄位的筆數下沉。
  - 連結表依新編號改寫，連到已刪擺放的就拿掉。
  - 電池柱、底座和它的按鈕一起平移到地圖範圍外（外推最短距離，邊界留 5 m），z 設為 0。蟲卵逐個外推。
  - 控制器（dda9610e、5d9c76c5、54464fa4）留在原位，其餘邏輯照舊下沉。
  - 碰撞 unit 是基底方塊的原樣複本，每個 3 個 actor：名字分別是 4362dbe0、7f30e61c、4a182741，都掛在根節點。
  - 有透明度的材質先不畫（樹片、灌木、杉樹枝、光束、snow01 貼花層）。
  - 顏色貼圖 2048，法線貼圖 1024：BC3 線性，alpha 固定 151，同母材質預設值。網格沒有切線，效果未知。
  - 23:18 安裝，未測。整包 362 MB。
  - 碰撞 1108 個 actor，分成 370 個 unit。
  - 外觀 240 萬面、38 種材質。
  - TCS-A 501 筆、TCS-B 437 筆擺放。
- 第九版實測（2026-12-04）：
  - 懸空小物件還在，仍然沒有碰撞，找不到電池筒和按鈕，部分蟲卵出現在地表。
  - darkfluid-port 紀錄：兩個目標都由遊戲開啟。目標 0 有 3 個按鈕，目標 1 有 20 個蟲卵。
- 原因（碰撞）：
  - 印模的 package（`271dd102d25ce55c` TCS-A、`e3319b35c54297f8` TCS-B，在 d87885 裡）是遊戲載入的資源清單：16 B 標頭，+8 是筆數，接著是依 (類型, 名稱) 排序的 {u64 類型, u64 名稱}。
  - 我們加的資源都不在清單裡。unit 還是畫得出來，但 physics 只靠名稱跟 unit 配對、不是相依資源，所以從來沒被載入。
- TCS-B 的電池底座（b3781b94 ×3）在 default 圖層，第八、九版跟著裝飾一起被刪了。
- `54464fa4` 在 default 圖層出現很多次，是一般道具，不是控制器。
- 第十版（12:10 安裝，未測）：
  - 新加的資源全部列進兩個 package：TCS-A 910 → 1765 筆，TCS-B 1070 → 1921 筆。
  - 實體池直接刪除：檔頭第 27 欄改成 0，實體分組表（第 37 欄：u32 k，k 筆 {圖層, 起, 迄}）的範圍清空。
  - 使用者要求刪乾淨。邏輯擺放只留 3 組電池柱＋底座＋按鈕和 2 個控制器（dda9610e、5d9c76c5），其餘連同蟲卵全部刪除；印模基底照舊沉到地下。
  - 3 組電池排在地圖南端雪地上：電池柱在 y −78、x = −16 / −4 / 8，z +0.2，按鈕在前方 8 m。
  - 兩個印模的擺放各剩 383 筆。
- 第十版實測：
  - 移植地圖仍然沒有碰撞；電池倉（遊戲 unit）有碰撞。
  - 按鈕卡在電池倉模型裡：電池倉 87dad37d 直徑約 21 m。
  - 蟲卵目標 0/0，仍是啟用狀態。
  - 有懸空的 TCS 蒸汽。另有一棵孢子樹，可能是星球生成的。
- 特效表：檔頭第 18 欄是數量，第 19 欄是 56 B 紀錄，第 34 欄是分組。
  - TCS-B 有 45 個蒸汽特效，TCS-A 沒有。
  - TCS-B 的第 12 欄（+0x30）指的是特效表，不是實體池；實體池在第 28 欄。TCS-A 這兩欄剛好相同，所以之前沒發現。
- 第十一版（12:24 安裝）：
  - 特效表清空。留 1 顆蟲卵，放在 (−2, −60)。
  - 電池倉在 y −100，x = −28、−2、24；按鈕在倉的北方 14 m（y −86）。
  - 碰撞對照組放在 y −72，由西到東：
    - V1：新的紅色方塊 unit，碰撞在 unit 原點。
    - V2：同樣的方塊，但 unit 放在印模原點、方塊在 70 m 外，跟地圖碰撞的配置相同。
    - V3：遊戲按鈕 unit 和它的 physics 原樣複製，只改名字。
    - V4：同 V1，但碰撞過濾改用靶場的 a0d00a12。
- 第十一版實測：
  - V3、V4 擋得住人，V1、V2 擋不住。**碰撞過濾 f786f2a5 在任務地圖擋不住玩家（艦橋上卻可以），要用 a0d00a12。**
  - 任務可以完成，但沒有撤離點。
  - 孢子樹還在，上面有任務標記。
- 撤離點：
  - S0 第 5 類紀錄（unit 前綴 7d8876ea）就是降落點。它掛在擺放 15e08c8f0cdd1e08 上：TCS-A #1091、TCS-B #1109，都在 default 圖層。
  - S0 第 13 類是兩個目標（4bac90c3 關閉、178183c8 蟲卵）。
- 第二實體池：
  - 數量在檔頭第 29 欄（TCS-A 2、TCS-B 4），分組在第 38 欄。
  - 設定的 S5 prefab 清單 = 實體池加上第二實體池（TCS-A 159 = 157 + 2）。
- 第十二版（遊戲關閉後由背景迴圈自動安裝）：
  - 地圖碰撞改用 a0d00a12。每個碰撞 unit 放在自己形狀的中心，形狀用 unit 本地座標。
  - 降落點保留，移到 (−2, −140, 0)，在電池倉南邊。
  - 第二實體池清空。
  - 測試物拿掉（`TESTS = False`）。
- 第十二版實測：
  - 地圖碰撞有效，撤離點出現，任務可以完成。
  - 地圖上到處是半透明紫色方塊。原因：基底 5ae9 kill volume 的 1 m 方塊在任務裡會畫出來，之前全疊在地底原點才看不到。
  - 碰撞跟外觀對不上，有些路上有空氣牆。原因：柱子從地面填到該格最高的面，屋簷、棚子底下也被填滿。
  - 地圖外生成的蟲子能走進地圖。
- 第十三版（12:50 安裝）：
  - 碰撞 unit 放在 z −30，形狀往上補 30 m。
  - 每格的取樣高度遇到超過 1.8 m 的空隙就分層：最下層從地底填起，上層做成 0.3 m 厚的板。
  - 高度級距改成 0.25 m。
  - 1939 個方塊加上小件凸塊，共 1975 個 actor，分成 659 個 unit。
- 第十三版實測：紫色方塊沒了，但蟲子完全無視地圖碰撞。
- 碰撞過濾名稱（murmur64 高 32 位）：
  - f2760503 default、a0d00a12 terrain、04a8fbf9 destructible、bd8bfbfe foliage、e76094db debris。
  - f786f2a5 還不知道名字。
  - 注意：十六進位位元組傾印是小端序，「030576f2」其實是 0xf2760503。
- 兩個 TCS package 的靜態形狀統計：
  - 最多是 actor 旗標 0x31 + 形狀種類 0x1904 + default（325 個）。
  - 其次是 0x11 + 0x1004 + default（223 個）。
  - 種類欄位的高位元跟 actor 旗標的 0x10、0x20 位元一起出現。
  - 靶場的寫法（旗標 1、種類 4、terrain）只用在艦上，不必讓敵人尋路。
- 第十四版（12:58 安裝）：地圖碰撞改成旗標 0x31、種類 0x1904、過濾 default、材質 stone。
  - 實測：載入任務時崩潰（session 3d3d32c3）。`exe+0xd827de` 讀 0x10400000048，拿 u16 0xffff 當編號去查一張每筆 0x70 B 的表。
  - 原因：遊戲裡旗標 0x11、0x31 和種類高位元只出現在一個 actor 帶多個形狀（複合）的時候，沒有單一形狀的例子。
  - 所有遊戲 physics 的 MR、VR 段都是空的（16 B、12 B）。
- 第十五版（13:03 安裝）：
  - 旗標 1、種類 4、過濾 default、材質 stone，跟遊戲的單一形狀道具一樣。
  - 用來測試 default 過濾會不會擋玩家、會不會讓蟲子避開。
  - 實測：能進任務，玩家擋得住，蟲子還是穿牆。敵人尋路不看這些碰撞，換過濾沒用。
- 第十六版（13:08 安裝）：
  - 使用者決定把地圖抬高。`remake.MAP_LIFT = 10`：主要雪地在 z 10.2，地圖最低點在 7.3。
  - 碰撞柱照舊從 −2 m 填起，地圖底下是實心的。
  - 蟲卵跟著抬到 z 10.2。電池倉、按鈕、撤離點留在地面（z 0）。
- 第十六版實測：抬高 10 m 夠用（蟲子上不來）。使用者要求把任務和撤離點放到跟地圖同高的平台上。
- 第十七版（13:18 安裝，打包成 `dist/IceWorld-Remake-v1.zip`）：
  - 任務平台是一個實心方塊（`platform_unit`），位於地圖南邊。範圍是 x 置中 ±46 m，y 從 y0 − 86 到 y0 + 1，頂面在 z 10.2。
  - 平台上有 3 座電池艙（間距 26 m），按鈕在各自朝地圖那一側 14 m。另有 1 顆蟲卵和撤離點。
  - 位置由 `set_layout()` 依地圖外框（`remake.footprint()`）決定。
  - 平台用地圖材質，每 4 m 重複一次貼圖。
  - 尚未實測。
- 打包：`scripts/package.py <remake|old|dust2> <名稱>` → `dist/<名稱>/` 和 zip。
  - 內容：DarkFluid v1.3 的 `local.darkfluid-port`、`build/tcs-<map>-keeplogic`（裝成 `mods/zz.iceworld-tcs`）、`房主專用/host-ops-test-0.3.0-test26.zip`，以及安裝說明。
  - 轉出的地圖屬原作者，dist 不上 GitHub。

## 多張地圖（`remake.configure(key)`）

- `remake.MAPS` 每張地圖一筆設定：
  - 匯出資料夾。
  - unit 名稱。
  - 貼圖、材質名稱前綴（tag）。
  - 用高度分層的碰撞網格（terrain）。其他網格做凸塊。
  - 不搬的網格、不畫的材質。
  - 平台高度（`platform_rise`）、平台伸進地圖的距離（`platform_overlap`）、額外坡道（`ramps`）。
- 建置：`python -I build_tcs_iceworld.py <map>` → `build/tcs-<map>-keeplogic`。舊的 `ice_shapes` / `bim.build` 路線不再用。
- 舊版 fy_iceworld（`old`，CS2 遊戲資料夾的 maps/fy_iceworld.vpk）：
  - 碰撞只有 physics_group_brick（484 面）一組，整組走分層方塊，得到 179 個方塊、60 個 unit。
  - 8 種材質全畫（沒有透明面），GPU 資料 0.4 MB，整包 48 MB（`dist/IceWorld-Original-v1.zip`）。
  - 地圖四周是 4.9 m 的牆，而且牆只是一個面，沒有厚度。
  - 南北兩端中間各有一條 2 m 寬的斜坡：靠牆處 4.7 m，往內降到 3.4 m 後就是斷崖。地面上沒有路能上去。
  - 平台頂跟牆頂同高（10.2 + 4.9 m），北緣停在牆面外 5 cm，不伸進地圖，以免在地圖裡多出一道邊。
  - 曾加一條坡道（x −1..1，y −19.6..−12，從地面升到 3.45 m，接上原有斜坡下端），讓玩家能走回平台。使用者不要：跳進地圖的玩家可以重新部署到平台上。已拿掉。
  - 尚未實測。
- 坡道功能保留在程式裡（`ramps`、`box_mesh(slope=...)`），目前沒有地圖使用。坡道座標用地圖自己的座標（未置中，x 東、y 北、z 上），由 `remake.to_stamp()` 換算成印模座標。格式是 `(x0, x1, y0, y1, z_low, z_high, "-y" | "+y")`，最後一項表示高的那端在哪一側。
- 每張地圖也可以各自設定抬高（`lift`）、貼圖上限（`tex_max`、`nrm_max`）和平台中心 x（`platform_x`）。
- `terrain="all"`：所有沒排除的碰撞網格合成一份三角形，一起分層。如果每組分開分層，單獨在某格上方的遮棚會被當成地面，從地底一路填滿。

## de_dust2（`dust2`，CS2 遊戲資料夾的 maps/de_dust2.vpk）

- 匯出：`extracted_dust2/src/de_dust2.vpk`，指令同 remake（world.vwrld_c、world_physics.vmdl_c），單一 vpk 就找得到 worldnodes。
  - 外觀 454 萬面、3604 組，713 個材質槽（275 種）。
  - 碰撞 39 組：concrete 29 萬面，另有木頭、金屬、岩石等。
- 座標：physics glb 節點矩陣把 Source (x, y, z) 轉成 glTF (y, z, x) × 0.0254。所以地圖座標是 (y, −x, z) × 0.0254。
  - T 出生點約在 (−21, 10..29, 3)，CT 出生點約在 (53..63, −10..−4, −3)。實體來自 `entities/default_ents.vents_c`（用 `-d` 反編譯）。
- 分析：把分層碰撞格從 T 出生點做洪水填充（相鄰格高低差 ≤ 0.75 m，頭頂空間 ≥ 1.8 m）。
  - 可走區域約 4800 格，四周被建築圍住，碰不到地圖邊緣。
  - 最好的出口在 T 出生點南邊：y −12..−11 有一道 1 m 厚、2.9 m 高的牆。牆外是一條 8 m 寬的路（x −26..−19），往南接到外圍沙地（z −0.8）。沙地一直延伸到地圖南緣，範圍 x −32..5。
- 設定：
  - 碰撞全部合成一份分層，排除 playerclip、grenadeclip 和 sky：42 萬面 → 2.8 萬格 → 4812 個方塊，約 1604 個 unit。
  - 主地面是沙地 −0.8 m。玩家能到的最低處是 −4.6 m，所以抬高改成 14 m。
  - 不畫的材質：所有 BLEND 材質（貼花、招牌、灰塵、光束），以及需要透明裁切的植物、卡片、鐵窗、鐵絲網。
  - 貼圖：顏色最大 1024，法線最大 512。
  - 平台：中心 x −13.5，頂面跟沙地同高，材質 hr_dust_sand_02。
  - 地圖不改：原本打算在那道牆兩側各加一條坡道，使用者不要。平台和地圖裡面不相通，玩家直接部署進地圖，撤離時重新部署到平台。
- 第一版（13:37 建置，安裝到 `mods/zz.iceworld-tcs`，打包成 `dist/Dust2-v1.zip`，200 MB）：
  - 外觀：432 萬面、412 萬頂點、3310 組、238 種材質，GPU 資料 197 MB。整包約 590 MB。
  - 碰撞：1604 個 unit，每個最多 3 個 actor。關卡擺放 1620 個；兩個 stamp package 各多出約 3870 項。
  - `remake.materials()` 改成同名材質只做一次（dust2 有 713 個材質槽，只有 275 種）。
  - 實測（session ee2bf48d）：開機載入時就崩潰，還沒進艦船。
    - 崩潰點 `exe+0x6a9c1d`：對一個空的 D3D12 資源呼叫 `GetDesc`（vtable +0x50）。
    - 前一步 `exe+0x6a72bc` 呼叫 `d3d12device->CreatePlacedResource` 失敗。遊戲只記一行「Failed d3d12 call」，然後繼續往下跑。
    - 最可能的原因：外觀只有一個 unit，頂點緩衝 165 MB，放不進堆積。remake 的 85 MB 可以正常載入。
    - exe 有加殼，反組譯要用 `analysis/image/helldivers2-25480438.bin`。
- 第二版（13:46）：外觀拆成多個 unit（`remake.visual_units`）。
  - 每個最多 120 萬頂點、64 種材質，同材質的組排在一起。
  - 第一個沿用 NAME，其餘叫 `NAME_part<k>`，都放在印模原點。
  - dust2 拆成 5 個，GPU 資料 3–57 MB。remake 和 old 不受影響，仍是單一 unit。
  - 尚未實測。

## 碰撞

`scripts/components.py` 把碰撞拆成 44 塊：brick 組 16 方塊 + 8 斜放長方體 + 9 開放網格；playerclip 10 塊、sky 1 塊（**都不搬**，不放空氣牆）。

`scripts/build_iceworld_collision.py` → `build/fy_iceworld_collision.physics`：107 個靜態凸包 actor（24 個封閉形狀照抄，83 片開放面往實心那側加厚，深度取同一外殼的反向面、上限 0.5 m）。座標換算 glTF (x, y, z) → HD2 (x, −z, y)，地圖置中、地板 z = 0。`scripts/verify_collision.py` 檢查：每個原始面的背面都是實心；正面被擋的只剩 CS 原檔內部的面或封閉空腔。

## physics 資源格式（Stingray 包裝）

| 位置 | 內容 |
|---|---|
| 0x00 | u64 `0x5F7203C8F280DAB8`（physics 魔數） |
| 0x08 | u64 資源名稱雜湊；0x10 u32 檔案總長 |
| 0x20 | 名稱字串的最後 23 字元 + NUL |
| 0x38, 0x40 | u64 名稱雜湊 ×2 |
| 0x48 | `PR  `：u32 AR 位移（0x60）、MR 位移、VR 位移 |
| 0x60 | `AR  `：u32 actor 數、每個 actor 的 u32 位移（相對 AR），補齊 16 |
| actor +0x00 | u32 節點雜湊、u32 actor 範本、u32 節點雜湊、u32（單形狀靜態多為 1） |
| actor +0x14 | 0xFF × 28；+0x38 u32 形狀數、+0x3C u32 0x40 |
| 形狀 +0x40 | u32 種類（0 球、1 方塊、2 膠囊、3 網格、4 凸包）、u32 物理材質、u32 碰撞過濾、u32 節點雜湊 |
| 形狀 +0x50 | 4×4 矩陣；+0xC8 u32 SH 區段長、+0xCC u32 0x90 |
| `SH  ` | u32 0、u32 0x20、u32 TAG0 長、u64 雜湊、u32 種類；TAG0 從 SH+0x20 開始 |
| 結尾 | `MR  ` + 12 個 0、`VR  ` + 8 個 0 |

已認出的 32 位雜湊（murmur64 高 32 位）：actor 範本 `072ce5ba` static、`3995d055` dynamic、`937a5a10` keyframed；物理材質 metal、default、stone、concrete、metal_thin、flesh；碰撞過濾 default、destructible、foliage、terrain、roof、water、debris。靜態道具最常用的過濾 `f786f2a5` 名稱未知（目前採用它）。

## Havok tagfile（`scripts/havok_tag.py`）

- SDKV `20190100`，hknp。區段頭為大端 u32（bit 30 = 葉節點）+ 4 字元標籤。
- TBDY 的兩個非標準處：成員旗標含 0x80 時多一個 packed 值；對齊值的高位是旗標（0x4010、0x3008），取低 8 位。
- 遊戲裡全部 physics 讀入再寫回逐位元組一致。
- hknpConvexHull：面逆時針、faceLinks 指向反向邊（鄰面、在鄰面的角序）、vertexEdges 每頂點一條出邊、minHalfAngle = 最小二面角的一半 / 90° × 255。
- hkHalf16 = float 的高 16 位；hkPackedVector3 = 3 個 int16 + 縮放 float 的高 16 位，值 = (m << 16) × 縮放。
- convex radius 遊戲一律 0.015，方塊頂點就在外框上（不內縮）。

`scripts/physics_writer.py` 以 5d0ada6adbd9b025 第一個凸包為範本：TYPE 照抄、DATA/ITEM/PTCH 重寫。用範本自己的頂點重產，版面配置（位移、數量、大小）與原檔完全相同。

## 遊戲內碰撞測試（艦橋）

unit 和 physics 用相同的資源名稱配對；actor `+0x08` 一定是 unit 裡的節點，`+0x00` 只是 actor 名字。`scripts/build_bridge_test.py` 把測試形狀掛到銀河戰爭桌（`3b9bcf29e38da0a6`，資源包 `fc5b6bff0db90aab`，節點 `4a182741`）上，保留桌子原本的 actor。

- `small`：牆（x 4～4.3）、台階（x −5～−4，高 0.8）、斜坡（y 4～7，升到 1.5）、懸空板（y −7～−5，離地 1.2）、fy_iceworld 棧板（x 5～7.5、y 5～5.7）。已裝在 `mods/zz.iceworld-collision-test`。
- `full`：整張 fy_iceworld 碰撞以桌子為中心（`build/bridge-test-full/`，未安裝）。
- 第一次（`small`）實測什麼都沒出現：補丁有部署（雜湊一致），但新 actor 的名字不在桌子 unit 的名稱清單裡（原本的 actor `e44ce051`、節點 `4a182741` 都在），推測 unit 只建立它列出的 actor。
- 多形狀 actor 不是逐個 SH：只有最後一個形狀項帶 SH，裡面是包住全部子形狀的 compound / LOD；種類字的高位元組是子形狀序號（0x1803、0x806、0x904、0x7）。
- 第二次（`swap`，已安裝）：actor 0 = 桌子原紀錄，只換 Havok 形狀成「桌子 + 往 +y 延伸 3.2 m 的斜坡」；actor 1 = 新紀錄，名字借用 unit 清單裡的 `a3d491d1`，帶 +x 4 m 的牆。
- **2026-12-03 實測：斜坡和牆都有碰撞。** 結論：`physics_writer` 產生的凸包形狀與 actor 紀錄遊戲都接受；新 actor 只要名字在 unit 的名稱清單裡就會建立。fy_iceworld 要用自己的 unit，清單裡放進每個 actor 的名字。
- 座標是桌子的本地座標，地板假設在 z = −0.58（桌子碰撞的底）。

## unit 節點

- unit 的 `TransformInfo` 就是節點表（HD2SDK）：u32 數量 + 12 位元組、區域變換 64 × n、世界矩陣 64 × n、(u16 1, u16 父節點) × n、u32 名稱雜湊 × n。
- `scripts/unit_nodes.py` 在節點表尾端追加節點（單位變換、掛在根節點下），後面區段整段往後挪並更新檔頭位移；其他區段逐位元組不變。
- 第三次測試（`fullunit`）：戰爭桌 unit 20 → 127 個節點，physics 108 個 actor（桌子 + fy_iceworld 107 塊），地圖中心對準桌子、地板在 z = −0.58。補丁同時含 unit 與 physics。**載入艦船時崩潰**：`helldivers2.exe+0x3542d1` 讀 0x8（函式 0x353f40 的迴圈用索引查一個空的指標陣列），兩次都一樣。
- 遊戲裡單一 physics 資源最多 66 個 actor（`960b48a421a3faaa`）；節點數 127 不算多（101 個 unit 超過 127）。geometry group 只存網格，不含節點資料。
- 第四次測試（`fullunit60`，已安裝）：只取最靠近桌子的 60 塊（共 61 個 actor、80 個節點），用來判斷是不是 actor 數量上限。
- 83 片加厚的面本來就各自是凸面，同平面合併壓不下來；若真有上限，要改用複合形狀或拆成多個 unit。

## 印模關卡檔（TCS）

TCS 兩個印模在 darkfluid 資源包的 `d87885c7eaace597` 內：TCS-A `465af3d39ab42964`（1626 筆擺放）、TCS-B `004f0e2fc6bcdb32`（1699 筆）。

- 檔頭 u32 +0x04 = +0x08 = 擺放數；擺放表從 0x100 開始，結尾 = 檔頭 u32 +0x10。
- 每筆 96 位元組：+0x00 16 B 識別碼、+0x10 u64 unit、+0x18 u64（幾乎都是 0）、+0x20 位置 ×3、+0x2C 四元數 (x, y, z, w)、+0x3C 縮放 ×3、+0x48 2 × u32 0、+0x50 第二個四元數（像地形傾斜）。
- 擺放表後面有好幾段長度約為「擺放數 × 4」的陣列（推測是逐筆的旗標或索引），所以先不改筆數。
- 檔頭 +0x30 指向另一張實體表（0x9d = 157 筆，有識別碼與變換，推測是生怪點和目標標記），目前沒有動。

第五次測試（`build_tcs_iceworld.py sink`，裝在 `mods/zz.iceworld-tcs`）：
- 新 unit `content/iceworld/fy_iceworld`（`9de4f1e92cb90cfd`）：複製小道具 `5ae9a9da3521e252`（非複合 unit），再加入 107 個節點。
- 同名 physics 帶 107 個 actor。
- 兩個 TCS 印模的第 0 筆擺放改成 fy_iceworld，放在印模原點；其他擺放全部往下移 1000 m。
- 這個資源包是 zz.darkfluid-resources 的完整替代品，兩者只能啟用一個。
- `count1` 變體會把擺放表砍成 1 筆，保留作為下一步。
- 第一次進遊戲（21:09 那一局）：沒有主線點，也沒有地圖。
  - 原因：`local.darkfluid-port` 是停用的。印模是靠這個 DLL 加進任務的。
  - zz.iceworld-tcs 本身有載入。
- 第二次進遊戲（21:15，啟用 darkfluid-port）：載入時崩潰。
  - 崩潰點：`helldivers2.exe+0x12679cc` 從位址 0 複製 0x1E0 位元組，堆疊裡有 NVIDIA 驅動。
  - 原因：新 unit 只帶了 main 資料。基底道具的網格緩衝在它自己的 .gpu_resources 裡（552 B），沒有一起帶上。
  - 已修正為連同 stream/gpu 一起複製。
- 第三次進遊戲（補上 GPU 資料後）：
  - 沒有崩潰，主線點有出現，原本的基礎模型都不見了，印模所在地變成平地。
  - 箱子、管道、塔架等小物件懸空生成，fy_iceworld 看不到。fy_iceworld 看不到是預期中的：目前只有碰撞，外觀只有一個小道具。
  - 懸空的小物件來自檔頭 +0x30 的實體池：每筆 72 B（16 B 識別碼、位置、四元數、縮放、上方向），類型存在別處。TCS-A 有 159 筆、TCS-B 有 35 筆。
  - 現在實體池也一起往下移 1000 m。
- 分組表與圖層表（真正刪除擺放要改這兩張）：
  - 檔頭 u32 第 33 個（+0x84）指向擺放分組表：u32 k，接 k 筆 {圖層雜湊, 起, 迄}，是擺放編號的區間，最後一筆的「迄」= 擺放數。
  - 第 46 個（+0xB8）指向圖層表：u32 m，接 m 個雜湊、m 個筆數、m 個起點。
  - 實體池另有自己的分組（TCS-A 在 0x2d1c4：cd121f4b [0, 0x96)、a52e60a6 [0x96, 0x9d)）。
  - 擺放表後面還有幾段「每筆擺放一個 u32 位移」的陣列，0 表示沒有附加資料；編號 0 都是 0。
- `remove` 變體（目前預設）：
  - 擺放數改成 1，第 0 筆是 fy_iceworld，其餘紀錄清零。
  - 分組表改成 default 圖層（`cd121f4b`）= [0, 1)，其他組為空；圖層表照著改。
  - 實體池仍是往下移 1000 m。

- 第四次進遊戲（`remove` 加上網格，21:52）：
  - 印模有生成：TCS 目標 `0a7bf185`，兩個候選印模。
  - 但看不到主線點，也看不到任何模型。沒有標記就找不到印模在哪。
  - 判斷：任務目標靠擺放表裡的目標 unit。`remove` 把它們刪了。
- 實體池每筆 +8 是 prefab 資源。TCS-A 的 66 種 prefab 全是道具（箱子、販賣機、工具架），沒有任務邏輯。
- 擺放表的 5 個非 default 圖層（TCS-A）：
  - `a52e60a6`（60 筆，含 `07880a0e`「enemy_encounter」）
  - `65fc975e`（20 個 port 的 `480445a33039ce5e`，帶狀態機，應是目標物）
  - `ccd9093a`（19 個 `be100e13`）
  - `a95f07ab`（30 筆雜項，含 port unit）
  - `a0d00a12`（1 個 `4da3`，1.2 MB、沒有網格、帶 physics）
- 逐筆擺放的陣列在檔頭 u32 第 4、50、51、52 個欄位（各 n 個 u32，存資料位移或 0）。
- `keeplogic` 變體（目前預設）：
  - 真正刪掉 default 圖層。fy_iceworld 補進 default 圖層的位置。
  - 其他圖層保留，但往下移 1000 m。
  - 擺放表、4 個陣列、分組表、圖層表依新順序重排。
  - TCS-A 1626 → 131 筆，TCS-B 1699 → 67 筆。

- 第五次進遊戲（`keeplogic`）：
  - 看得到 fy_iceworld 的網格，套的是蟲巢材質。
  - 沒有碰撞，小物件還是懸空。
- 印模生成設定（9ba626 的 `b8fd4d2c…/81059864…`，見 analysis/port_lgs.py）：
  - S0 紀錄用擺放的絕對編號掛在擺放上（+0 的低 16 位；+8 是圖層，+0xC 是 unit 雜湊前綴）。
  - `(+2 == 4)` 的紀錄在 +0x14 帶一個雜湊，推測是生成組，也就是懸空道具的來源。
- 靶場 mod（`reference/firing-range-1.2.9`）：
  - 用 Lua `World.spawn_unit` 生成自製 unit。
  - 67 個 physics 每個都只有 1 個靜態方塊 actor，碰撞過濾是 `a0d00a12`，actor 名字不在 unit 裡。
  - 有 46 個自製材質、88 張自製貼圖，可作為材質和貼圖的範本。
- 第六版（未測）：
  - S0 紀錄依新編號重寫，刪掉已移除擺放的紀錄和生成組。TCS-A 866 → 79 筆，TCS-B 655 → 38 筆。
  - 碰撞拆成 14 個隱形 unit（基底方塊的複本），每個 ≤ 8 個 actor。
  - 外觀 unit 不帶 physics。

## 自製材質與貼圖（`iceworld_materials.py`，仿靶場 mod）

- 貼圖資源：
  - main = 0xC0 的 Stingray 標頭（`fce7da44`, 0, `ffffffff`, 其餘 0），接 DX10 DDS 標頭（148 B）。
  - 像素放 .gpu_resources，只有 1 層 mip。
  - 顏色貼圖用 BC3 sRGB（DXGI 78），法線用 BC3 線性（77）。
- 材質：
  - 複製靶場 `0a1066776d814182`，+0x18 指向母材質 `dfbaf36114e49b30`。
  - 7 個貼圖槽：槽 id 在 +0x88，u64 貼圖在 +0xA4；槽 0 是法線，槽 2 是顏色。
  - 母材質自己的槽都是 1×1 預設貼圖。
- 搭配這個材質的頂點格式（靶場 unit）：顏色 RGBA8、位置 f32×3、法線 0x1e、uv0～2 f32×2，共 44 B。
- 第七版（22:33 安裝，未測）：
  - CS 的 8 種材質各自配上 CS 原本的顏色貼圖（512～2048，BC3 sRGB）。
  - 母材質和它的 1×1 貼圖一起放進資源包。
  - 網格改用 44 B 頂點格式。CS 的法線貼圖還沒接。

## 外觀網格（`build_iceworld_mesh.py`）

- 基底 `5ae9a9da3521e252` 其實是 1 m 的隱形方塊：CustomizationInfo 帶有字串 `invisible`，網格旗標是 5。
- unit 結構：
  - 3 個節點：根 → `7f30e61c`（繞 x 轉 +90°，網格空間 y 朝上，換到世界是 (x, −z, y)）→ `4362dbe0`（網格節點）。
  - StreamInfo、MeshInfo、Materials 的欄位寫在腳本的 docstring 裡。
- 法線格式 0x1E：bit 0–9 和 10–19 是八面體編碼的 x、y（unorm10）。
- 網格組 = {材質序號, 頂點起點, 頂點數, 索引起點, 索引數, 0}，索引是相對於該組頂點起點（從 1d36c90ab1900636 確認）。
- 沒有 LOD 清單的可見道具，網格旗標是 0x3 或 0x1。
- world.glb 的 8 種 CS 材質各成一組，每個三角面都加反面。總共 15582 個頂點、18340 個三角面，索引用 u16。
- 材質暫時全部用 `58310e307e9fcdcc`（TCS 道具 1d36c90ab1900636 和 9371f2156d478fdc 的主材質，頂點格式相同），外觀未知。

- darkfluid-port 給 TCS 三個候選印模，權重依清單順序為 10、8、6：TCS-A、TCS-B，以及沒有關卡檔的 `a04d0a19`（只有紀錄）。抽到第三個時不會出現 fy_iceworld。

## 尚未做

1. 進遊戲驗證碰撞（測試包已裝，等實測結果）。
2. 外觀網格做成 unit（HD2SDK）。注意 CS 外牆只有內側有渲染面，HD2 裡從地圖外面看會透明，要補外側面。
3. 印模關卡檔的擺放表解析、放入地圖與電池筒按鈕。
4. 讓任務抽到這個印模。

## 三角網格碰撞（`scripts/cms.py`，2026-12-04 起三張圖都用）

- 方塊碰撞的極限：dust2 用 1 m 格子時，門會被吃掉。改用 0.5 m 格子要 1 萬個方塊，0.25 m 要 2.1 萬個，混合格也要 1.8 萬個。使用者決定改用跟 CS2 一致的碰撞。
- 遊戲裡有 146 個 `hknpCompressedMeshShape`。其中 43 個資源只有「單一 actor、單一網格形狀」：actor 旗標 1、種類 3、static 範本。
  - 範本 `samples/7d0c4ee7abd87998.physics`：材質 default，過濾 terrain（a0d00a12）。
- 格式（`cms_decode.py` 在遊戲資料上逐項驗證過；`cms.py` 開頭有完整說明）：
  - 網格分成多個區段（section）。每段最多 127 個基本形、255 個頂點。
  - 頂點有兩種。一種是區段自己的 packed u32（11/11/10 位元，用 codecParms 的起點和步長還原）。另一種是全網格共用的 shared u64（21/21/22 位元，相對整體 domain），經由 u16 的 sharedVerticesIndex 取用。
  - 基本形：4 個 u8 索引；三角形是 a b c c，四邊形是 a b c d。
  - 兩層包圍盒樹：區段之間用 5 bytes 的節點，區段內用 4 bytes 的節點。
    - 子盒相對父盒的解碼結果：每軸一個 byte，高 4 位 h、低 4 位 l。min = pmin + h²/226 × 範圍，max = pmax − l²/226 × 範圍。
    - 節點深度優先排列。內部節點記錄左子樹的葉數 n，右子節點在「自己位置 + 2n」。
    - 5 bytes 節點：hiData 的 0x80 表示內部節點。4 bytes 節點：data = n<<1|1（內部）或 基本形<<1（葉）。
    - 區段的 leafIndex = 它在 5 bytes 樹裡的葉節點位置。
  - shape key = 區段<<8 | 基本形<<1 | 四邊形的第幾個三角形。
  - SIMD 樹：4 叉；0 號是空節點，根是 1 號。葉節點存基本形的 shape key，空格填 0xffffffff，空格的盒子是反向的 FLT_MAX。
  - connectivity 留空，triangleIsInterior 全 0（遊戲範本也幾乎全 0）。
  - 陣列欄位 = u64 項目編號 + 8 bytes 0；指標 = u64 項目編號；空陣列 = 0，而且不寫 patch。
- 來回驗證（`build/cms/roundtrip.py`）：舊版 484 面全部解回、包圍盒都包得住（只差 float32 誤差，編碼時另外往外留 0.1 mm）。
- 建置：`remake.collision_meshes()` 取 SKIP 以外所有碰撞網格。
  - 先去掉退化三角形，再依空間切成每塊 ≤ 2 萬面的網格形狀，每個碰撞 unit 掛 3 塊。
  - 碰撞 unit 一樣沉到 −30 m，形狀往上補 30 m；過濾用 default。
  - `build_tcs_iceworld.COLLISION = "boxes"` 可以切回方塊。
- 舊版 fy_iceworld 第二版（14:04 安裝，`dist/IceWorld-Original-v2.zip`）：484 面 → 1 個網格形狀、1 個 unit，原本是 179 個方塊、60 個 unit。尚未實測。
- remake 第二版（14:07 建置，`dist/IceWorld-Remake-v2.zip`）：
  - 碰撞 208 萬面 → 128 個網格形狀、43 個 unit（方塊版是 659 個 unit）。
  - 外觀也拆成 2 個 unit。
  - d878 主檔 131 MB，碰撞每面約 60 bytes。
  - 沒有裝進 mods（避免新地圖包預設啟用、跟其他包衝突）。
- dust2 第三版（14:08 建置，`dist/Dust2-v2.zip`）：
  - 碰撞 42 萬面 → 32 個網格形狀、11 個 unit（方塊版是 1604 個 unit）。
  - 遊戲關閉後由背景迴圈裝進 `mods/zz.dust2-tcs`。
- 實測（2026-12-04）：三張圖都完美，碰撞跟外觀一致，門、樓梯都過得去。

## 地圖改回貼地（v3，2026-12-04）

- 使用者實測發現：改成三角網格碰撞（v2）之後，從地裡鑽出來的蟲子會照地圖的碰撞正常尋路，不再穿牆。測試 12–15 蟲子穿牆，是方塊碰撞那時候的事。所以地圖不必再抬高 10–14 m。
- 「貼地」的意思：最低的可走地面落在印模地面（z 0）上。地圖本身不改，所以不能讓星球地形把比主地面低的地方填掉。數據在 lift 0（主地面 z 0.2）下量：
  - old：最低點就是主地面，lift 0。
  - remake：中間一條淺溝和幾個小坑比主地面低 0.5–2 m，最低的朝上碰撞面在 z −2.04；外觀最低到 −2.7（埋在地下看不到）。lift 2.1，主地面離地 2.3 m。
  - dust2：中段（中路、下層通道一帶）比主地面低 2–4.5 m，最低的可見地面在 z −4.46；碰撞最低 −7.1 是地圖底下看不到的殘面。lift 4.5，主地面離地 4.7 m。
- `remake.MAP_LIFT` 的預設值改成 0，每張圖在 MAPS 裡各自設定 `lift`。平台跟著 FLOOR_LIFT 一起降低，平台方塊仍然從地面蓋到頂。
- 安裝說明改寫：不再說「蟲子尋路不認碰撞」，改寫主地面離地多高，以及平台頂離地多高。
- 建置（19:23–19:30）三張都 read back OK。平台頂離地：old 5.1 m、remake 2.3 m、dust2 4.7 m。
- 打包成 `dist/IceWorld-Original-v3.zip`、`IceWorld-Remake-v3.zip`、`Dust2-v3.zip`。old 和 dust2 在 19:31 裝進 `mods/zz.iceworld-vanilla-tcs`、`mods/zz.dust2-tcs`（遊戲沒在執行，逐檔比對一致）；remake 沒裝。
- 待實測：低處有沒有被地形填掉、蟲子行為、平台高度。

## 戰備球在地圖上一直彈（v4，2026-12-04）

- 別人測 dust2-v2 回報：戰備球丟到地圖上會一直彈，黏不住；丟在外面的原生地形上正常。
- 原因推測：網格碰撞全部用物理材質 `default`（f2760503）。遊戲自己的靜態網格 actor 統計（static 範本、種類 3）多半用 metal（e3d18ca2）、stone（69bf6007）、concrete（1a870cfc）、gravel（ddece412）、wood（53006340），過濾多是 default 或 f786f2a5。
- 改法：`remake.collision_meshes()` 先依 CS2 碰撞群組名稱對應材質，同一種材質的三角形再做空間切塊（`HD2_MATERIALS`）。
  - wood → wood。
  - metal、chainlink、rubber、computer → metal。
  - rock、brick、pottery、tile → stone。
  - dirt、sand → gravel。
  - 其他（concrete、glass、carpet、plastic，以及 remake 的主群組 physics_group）→ concrete。
- 碰撞過濾維持 default（f2760503）。
- 同一批回報：降落艙（絕地倉）在地圖上面能自由移動。使用者說這是好的，要保留；換材質後要確認沒有因此失去。
- 使用者的目標：在移植地圖上做什麼都要跟原生地圖一樣正常（戰備球、降落、射擊、載具等），之後的測試清單要涵蓋這些。
- 使用者要求這次只重建 dust2（Dust2-v4）。old、remake 的 build 資料夾可能被中斷的建置改到一半，下次要重建再打包。
- 待實測：戰備球在各種材質上都黏得住；降落艙仍能在地圖上自由移動；腳步聲和彈著效果是否跟著材質改變。
- 建置（19:53）：dust2 41.9 萬面，依材質分成 concrete 29.8 萬、wood 5.6 萬、metal 3.0 萬、stone 1.8 萬、gravel 1.7 萬面，共 24 個網格形狀、8 個碰撞 unit；read back OK。打包成 `dist/Dust2-v4.zip`，裝進 `mods/zz.dust2-tcs`（逐檔比對一致）。裝好的包裡 24 個網格 actor 的材質字都確認是對應的材質。

## 戰備球為什麼彈：降落艙導航網格（2026-12-04 反組譯）

- CowboyBingus 的 Better Stratagem Bounce（Havoc 的 `vanillaplus/03-BetterStratagemBounce.lua`）不改程式碼，只改資料：
  - 對象是戰備設定（game.dll 的設定緩衝，每筆 400 B，共 149 筆）。
  - 它把 103 筆紀錄 `+0x170` 那個位元組的 0x02 位元清掉。
  - 「能放在高山上」是同一個效果：清掉這個位元後，球不再檢查導航網格。
- 遊戲檢查這個位元的地方：game.dll `0x6a3f00` 一帶（球落地的處理）。
  1. 先檢查落點表面法線 z ≥ 0.7（`0x6a3fe7`，坡度約 45° 以內）。這一步不受這個位元影響，所以太陡的地方一定會彈。
  2. 位元 0x02 有設時，呼叫 `0x9305c0`。它用 agent 類型 `0x49b287d9`（= `hellpod`）查詢最近的導航點，搜尋參數是 0.5 和 15.0：
     - 找不到：回傳 0，球繼續彈。
     - 找到、水平距離 ≤ 0.1 m：回傳 2，球黏住。
     - 找到但比較遠：回傳 1；如果另一個欄位（`+0xcc`）> 0，就呼叫 `0x69fcb0` 把球移到那個導航點。
  3. 另外，`+0x3c == 2` 的戰備還有一道檢查（`0x92a390`，參數 0.75、雜湊 0x393d9518），還沒查。
- 結論：要讓戰備球照原版的規則黏在移植地圖上，地圖的地面必須有 **hellpod 這一層的導航網格**。蟲子會照網格碰撞走，代表敵人那幾層的導航網格有吃到我們的碰撞，但 hellpod 這層顯然沒有。
- 導航網格是自家系統，在關卡產生時建立。執行檔裡的步驟名稱：
  - `setup_navmeshgrid` / `NavmeshGridInitialize`
  - `TerrainNavmesh`、`merge_stamp_heights`
  - `setup_navmesh_geometry` / `Setup Navmesh Geometry`（工作在 game.dll `0xf62900`，實際計算交給引擎 API）
  - 另有 `navmeshseedpoint`（NavmeshseedpointComponent，從種子點擴散）、`NavmeshGenerationInfo`。
- 推測（待驗證）：hellpod 這層可能只由地形高度圖，加上帶有某種標記的「導航幾何」組成，並從種子點擴散；屋頂和高山不在裡面。
- **實測（2026-12-04）：Dust2-v4 戰備球正常了。** 所以換物理材質（default → concrete/stone/metal/wood/gravel）有效：降落艙導航網格只吃特定物理材質的碰撞，`default` 不在裡面。上面「大概不會影響」的推測是錯的。
  - 注意：v2 → v4 同時改了高度（抬 14 m → 4.5 m）和材質。v3（4.5 m、default）的戰備球沒測過，所以嚴格說還不能排除高度的影響；但材質是最可能的原因。
  - 規則：移植地圖的碰撞一律用遊戲靜態建築用的物理材質，不要用 default。old 和 remake 也要照這樣重建。

## 城市印模：光能族城市「擊落母艦」的大炮（de_mirage，2026-12-04）

想法：城市任務的地面比較平、比較大，如果城市印模能用，更大的地圖就移植到城市印模。這一節是第一次測試。腳本 `scripts/build_city_stamp.py`，設定 `remake.MAPS["mirage"]`（`stamp="city"`）。

### 找印模

- 光能族的城市任務組是 17 HOLD CITY、18 RECLAIM CITY、22 CITY VOID。「大炮」是任務 #148 TAKE DOWN OVERSHIP：
  - 主目標：目標表（game.dll `0x32EF870`，每列 0xA0）第 82 列 `ce493e55`，實體在列的 `+0x18`：`d2089937…`。
  - 步驟目標（class 1）：RETRIEVE ACCESS CODES（實體 `089d35db…`）、ESTABLISH COMMUNICATION UPLINK、SECURE BLACK BOX。它們有自己的印模，放在城市別處。
  - 非城市版是 #147、#161（同一個主目標）。
- **印模設定的目標類型不是目標表列號。** 類型是設定自己的列舉（大致照實體路徑排序）。對法：S0 的目標插槽紀錄（`+2` 含 8）`+4` 是類型、`+0xC` 是實體雜湊的高 32 位。TCS 的「列號 + 2」只是巧合。擊落母艦 = 類型 156，取得存取碼 = 類型 38。
- 列出類型 156 的 8 個印模，其中 4 個有關卡檔和登記（`generated_location_groups`）：

| 印模（關卡） | bundle | 佔地 | 登記 | 用途 |
|---|---|---|---|---|
| `712c83a1741306b8` | `31d6f6dc64028ad0` | 96 × 96 m 矩形 | u8 255、subregion 0/24、guard 0、tag 1 | 一般地圖 |
| `f7a284ca93149c87` | `0a78144788501d75` | 9 個圓 | u8 6、guard 34 | 一般地圖的空地版 |
| `c7ce516136b0e10f` | `f3a97a38f6fa1fc4` | 64 × 64 m，中心 (−9.9, −0.2) | u8 255、subregion 8/8、guard 34、tag 2 | **城市** |
| `5a54edf794bde5ed` | `afa33110dba14c29` | 64 × 64 m，中心 (0.6, −1.1) | 同上 | **城市** |

- 判斷城市版的依據：
  - 登記 `+0x12C`（第一個 subregion 欄位）非 0 的印模，幾乎都是城市據點：機器人城市目標用 8、9，光能族城市用 7、8、24。
  - guard force 34 只出現在光能族的目標上。
  - 這兩個只差擺放細節，城市任務會從中抽一個，所以兩個都改。
- 佔地：`generated_stamp_settings.dl_bin`（單一 LDLD 實例，資料從 0x18 開始）以印模鍵找到紀錄，鍵後 `+0x00` 是圓陣列（每個 20 B），`+0x10` 是矩形陣列：{中心 x, y, 半寬, 半高, 0, 1.0, …}。城市印模只有一個矩形，沒有圓。
- 現行資料（slim）每個印模的 bundle 就是它的資源包，裡面沒有 package 資源。新資源直接放進該 bundle 的 `.patch_0`，遊戲載入印模時就會一起載入。

### 印模內容（c7ce、5a54）

- 擺放 161 / 214 筆。圖層：`363a8d23`（6 筆小道具，只有 c7ce）、`cd121f4b`（default）、`a0d00a12`（1 筆印模地形貼片，unit + 空 physics + 自己的材質）、`163d94c5`（遊樂場和大炮，只有 c7ce）。
- 沒有降落點（S0 第 5 類）。城市地圖的撤離點是地圖自己放的。
- 大炮組（S0 紀錄）：
  - 第 1 類：大炮 `se_orbital_cannon`、兩個 `se_orbital_cannon_lock`、地下 7.5 m 的兩個曲柄（`b18c84d2…`、`c6f7a29c…`）、控制台 `3468f975…`（離大炮約 28 m，高 3 m）。
  - 第 13 類：目標標記 `02006d9b…`（類型 156，在大炮上方 8 m）。
  - 第 4 類：大炮底下 −3.7 m 的 `kill_volume`，帶一個生成組 `7f27f46a`。
  - 第 0 類：8 棵大炮灌木。第 2 類：遊樂場、圍欄等。第 18 類：圍欄。
- 連結：控制台 → 大炮、兩個鎖；大炮 → 控制台、目標標記、兩個曲柄；遊樂場和灌木都連到大炮。
- 實體池 38 / 27 筆，沒有第二實體池，沒有粒子。

### 改法（跟 TCS 不同）

- **擺放不增、不刪、不重排。** 這樣 S0 紀錄的擺放編號都還有效，不必改共用的印模設定（`9ba626afa44a3aa3.patch_0`）。所以這個包不跟 TCS 地圖包、`zz.darkfluid-resources` 衝突，可以同時啟用。
- 我們的 unit（外觀 5 個、碰撞若干）蓋掉 default 圖層裡「沒有 S0 紀錄、沒有連結、沒有逐筆資料」的擺放。c7ce 有 33 筆這種擺放，5a54 有 94 筆。
- 大炮組（S0 第 1、4、13 類）整組平移到地圖東南角的空地，抬到空地的地板高度。控制台離大炮超過 20 m，所以改放在大炮南邊 16 m。
- 其他擺放全部下沉 1000 m：遊樂場、圍欄、箱子、灌木，以及印模地形貼片。實體池清空。
- 地圖中心放在地塊中心。

### de_mirage

- 來源：CS2 的 `maps/de_mirage.vpk`（176 MB），單一 vpk 就找得到 worldnodes。匯出到 `extracted_mirage/glb`（322 MB）和 `extracted_mirage/physglb`。
- 外觀 129 萬面、153 萬頂點、3541 組、377 種材質（82 個 BLEND、21 個 MASK）。
- 碰撞 41 組。不搬 playerclip、grenadeclip、playerclip 梯子、sky。其餘 12.3 萬面 → 12 個網格形狀。
- 範圍 150 × 152 m，遠大於城市地塊的 64 × 64 m（一般地圖的 712c 也只有 96 × 96 m）。
- 高度：
  - 主地面（柱頂眾數）在最低碰撞面上方 4.5 m。
  - 最低的可見地面是西南角一塊 10 × 12 m 的院子，在主地面下 4.5 m。其他低處（−1.5～−1 m）有 4800 m²。
  - `lift 4.35`：那塊院子落在 z 0.05，主地面離地 4.55 m。
- 大炮空地：東南角 x 43..75、y −76..−33（印模座標，地圖置中），平坦，地板 z 4.52，頭頂沒有東西。在 CS 裡被一個大 playerclip 方塊蓋住，是地圖外的區域。大炮放在 (59, −50)。
- 不畫的材質：
  - 所有 BLEND 材質（貼花、玻璃、海報）。
  - 需要透明裁切的植物、樹、圍籬、欄杆、鐵門、梯子橫桿、牆洞。
  - `cloth01`、`lamp_diffuse`、`lampholder2a`、`plasticcrate01a` 雖然是 MASK，但大部分不透明，照畫。
- 貼圖：顏色最大 1024、法線最大 512。從這張開始帶完整 mip（`iceworld_materials.FULL_MIPS`）。檔頭不串流（`44dae7fc 0 ffffffff`），跟靶場 mod 的 `7ac0a9ca7c966370` 一樣。

## 透明裁切材質（鐵絲網、植物、鐵窗）：候選母材質（2026-12-04）

- 使用者截圖：dust2 的鐵絲網沒畫出來。`dust_chainlink_fence_wire_001` 在 skip_visual 裡，但它的碰撞（physics_group_chainlink → metal）有搬，所以那裡是一道看不見的牆。
- 名稱來源：FileDiver `hashes/hashes.txt`、hd2_sun `sdk/hashlists/shadervariables.txt`（參數的 32 位雜湊）。
- 掃過 2029 個母材質（+0x18 父材質為 0）後的候選：
  - `content/art_shared/base_shaders/props/prop_fence`（b02112c669ac26c5）：程序化鐵絲網，參數 FenceSize、FenceOffset、Thickness、Rotation45deg、TextureMap…。子材質例如 habs 的 `fence_01`。可以直接用來畫鐵絲網，不需要 CS2 的貼圖。
  - 植物母材質（有 OpacityThreshold）：
    - `2d75cc65d25ef565`（68 個子材質）：貼圖欄位 Tex2、Tex0、Tex1（Tex1 = 法線）。例子 plantationbox_6m_01_foliage：Tex2 是 BC7（fmt 98），Tex0 是 BC3 線性（77），Tex1 是 BC5（83）。
    - `49a661628044c9bc`（298 個子材質）等：Tex0～Tex4 加風化貼圖。
  - `ec555165044bb60a`：貼花母材質（NormalXyAoRoughMap、OpacityClipMap、BaseColorMetalMap…，例如艦橋地板的貼花）。可以拿來做 dust2 的招牌和污漬（BLEND 材質），但只能疊在其他表面上，畫不出懸空的鐵絲網。
- 還沒確認：植物和 prop_fence 母材質要求的頂點格式（風動畫的頂點色、UV 數量等）。我們的網格用的是靶場的格式（顏色、位置、法線、3 組 UV），格式不合可能畫錯，甚至崩潰。下一步先找用這些材質的遊戲 unit，看它們的頂點格式。

### 第一版（2026-12-04 建置，`dist/Mirage-City-v1.zip`，145 MB）

- `python -I build_city_stamp.py mirage` → `build/city-mirage/`：`f3a97a38f6fa1fc4.patch_0`、`afa33110dba14c29.patch_0`。
  - 每個 609 項資源：關卡 1、外觀 unit 5、碰撞 unit 4 + physics 4、材質 262、貼圖 333。
  - main 7 MB、GPU 196 MB。最後一行 `read back OK`。
- 外觀拆成 5 個 unit：35.8 萬、26.7 萬、31.9 萬、40.5 萬、0.7 萬頂點，各 ≤ 64 種材質，GPU 0–18 MB。
- 碰撞 12 個網格形狀，用 `cms_decode` 解回 123,493 面，跟建置數字一致。
- 大炮組搬到：c7ce (49.1, −50.2)、5a54 (59.6, −51.1)，地板 z 4.52。控制台改放在大炮南邊 16 m，高度照原本離地 3 m。
- 下沉：c7ce 144 筆、5a54 197 筆。實體池清空：38 / 27 筆。
- 20:05 遊戲關閉後由背景迴圈裝進 `mods/zz.mirage-city`，逐檔比對一致。
- 實測：房主 F11，光能族星球，任務組 17 或 18，自定義任務 #148。要看的項目：
  - 進得了任務、開機和載入不崩潰。
  - 地圖有沒有出現在大炮地塊上，外觀、貼圖正常（貼圖第一次帶完整 mip）。
  - 碰撞正常。城市自己的建築、道路跟地圖重疊得多嚴重。
  - 大炮在東南角空地上，能輸入存取碼、發射，任務能完成。kill volume 跟大炮的相對位置沒變。
  - 有沒有原本印模的東西殘留（遊樂場、灌木、懸空道具）。
  - 撤離正常。
  - 如果看到的大炮地塊沒有地圖，代表抽到別的印模（城市任務應該只會用 c7ce、5a54），記下來。

## Dust2 原解析度 + 透明裁切（dust2hq，2026-12-04）

- 使用者要求：dust2 用最高畫質、原解析度的全部貼圖，而且鐵絲網要保持透明、照原樣移植。
- `remake.MAPS["dust2hq"]` = dust2 加上：
  - `tex_max` / `nrm_max` 8192：貼圖不縮。CS2 的貼圖最大 2048；顏色 212 張、法線 149 張，BC3 加完整 mip 約 0.9 GB（原本 1024/512 時約 0.3 GB）。
  - `cutout=True`、`skip_visual={"black_simple"}`。BLEND 材質仍然由 skip_blend 排除。
  - 地圖包資料夾一樣是 `zz.dust2-tcs`，發佈名稱 Dust2-HQ-v1。
- 透明裁切（glTF 的 MASK 材質：鐵絲網、門窗鐵條、植物、天線和衛星碟卡片、生鏽鐵板、泥磚過渡層）：
  - 用遊戲的植物材質 plantationbox_6m_01_foliage（86e404abeb7af428）。它的母材質是 `2d75cc65d25ef565`，參數有 OpacityThreshold 等。
  - 用這個母材質的遊戲 unit 頂點格式是「顏色、位置、法線、UV（f16）」，跟我們的靶場格式只差 UV 精度。
  - 3 個貼圖欄位（id 在 +0x88，u64 在 +0x94）：
    - Tex2：資料圖，原本是 BC7。R 255、G 約 200、B 像 AO、A 是透明遮罩。
    - Tex0：顏色，BC3 UNORM 77，A 是透明遮罩。
    - Tex1：法線，BC5。
  - 我們的寫法（`remake.cutout_material`）：
    - Tex0 放 CS2 的顏色貼圖，alpha 依該材質的 alphaCutoff（glTF 預設 0.5）二值化成 0/255，寫成 77。
    - Tex2 放 R 255、G 200、B 255，alpha 用同一個遮罩，也寫成 BC3 77。
    - Tex1 放 CS2 的法線貼圖；沒有的話用 4×4 的平法線。
    - 母材質 2d75cc65（主檔 768 B、GPU 資料 1.5 MB）一起放進地圖包。
  - 待實測：會不會崩潰、透明是否正確、顏色是否偏亮或偏暗（Tex0 是 UNORM，存的是 sRGB 值）、植物光照（法線上拉、次表面）看起來怎樣。
- 建置（20:13）：read back OK，876 個資源，外觀 5 個 unit，GPU 資料共 1.36 GB。
  - glTF 裡 MASK 的材質有 27 種。除了原本不畫的那些，還有屋簷飾條、遮陽布、木天花板、窗框、燈籠、破損建築這類。以前它們用一般材質不透明地畫，現在也改成透明裁切（照 CS2 原樣）。
  - 打包成 `dist/Dust2-HQ-v1.zip`（496 MB），裝進 `mods/zz.dust2-tcs`（取代 v4，逐檔比對一致）。

### 第一版實測（2026-12-04 晚）與擴大地塊

- 實測：任務 #148 能進，地圖有出現在城市裡，HUD 顯示「击沉统御舰」和兩個「取回访问代码」。所以城市印模可以拿來移植地圖。
- 問題：城市自己的建築跟地圖重疊（截圖：城市的灰色建築穿進 mirage 的巷子）。原因是印模登記的地塊只有 64 × 64 m，城市只在這個範圍內不蓋東西。
- 地塊紀錄：`generated_stamp_settings` 是加密的 DL 檔（`data/game/*.dl_bin`），HellForge 的補丁改不到，只能在載入後改記憶體。
  - 記憶體裡的形狀紀錄：印模鍵，接著是 {指標, 數量} 的表頭（檔案裡是位移，載入後是絕對指標）。
  - 表頭 `+0x10` 是矩形陣列，每筆 0x1C：{中心 x、中心 y、半寬、半深、f32 0、f32 1、u32 1}。
  - c7ce：(−9.90, −0.19, 32, 32)。5a54：(0.60, −1.10, 32, 32)。
- 新 mod `local.city-stamp-lot`（原始碼在 `mods/city-stamp-lot/`）：
  - 遊戲載入資料後，背景執行緒掃描記憶體找這兩筆紀錄，核對中心和半寬，再把半寬改成 `lot.txt` 的 `half`（預設 78，也就是 156 × 156 m，蓋得住 mirage 的 150 × 152 m）。
  - 每 15 秒檢查一次。紀錄搬走了就重新掃描。
  - 不改其他東西；構建不是 25480438 就什麼都不做。
- 這是實驗。可能的結果：
  - 城市在更大的範圍內不蓋建築和道路（想要的結果）。
  - 城市照舊蓋，只是印模周圍空出來的地變大或沒變。
  - 城市放不下這麼大的印模，任務產生失敗或一直重新產生。這時把 `lot.txt` 改小（例如 `half 48`），或停用這個 mod。
- 要看 mod 的日誌：`logs/sessions/<id>/mod-local.city-stamp-lot.log`，應該有兩行「lot rectangle at …: half size 32.0 -> 78.0」。

### 地塊 156 m 的實測（2026-12-04 20:26，session 4721c630）

- mod 日誌：20:27:51 兩筆紀錄都改成半寬 78（掃描花了 107 秒）。遊戲結束時（20:32:46）紀錄被釋放，所以日誌寫「moved」。
- 截圖：城市建築不再穿進地圖。但地圖裡出現雪地杉樹，來自地圖外圍的興趣點（POI）。
  - 推測：產生器只檢查 POI 的中心在不在印模矩形外，POI 自己的道具（樹）還會往內伸約 30 m。
- 改成半寬 110（220 × 220 m）。mirage 的範圍是中心 ±76 m，留約 34 m 給周圍 POI 自己的範圍。`lot.txt` 和原始碼預設值都改了。
- 注意：掃描要 1～2 分鐘。房主要等日誌出現「half size 32.0 -> 110.0」再開任務，否則產生器用的還是 64 m 的地塊。

### 地塊 220 m 的實測（2026-12-05）：成功

- 使用者實測：印模登記的地塊有效，「完美」。城市建築和外圍興趣點的樹都不再出現在 mirage 範圍內，任務照常產生。
- 結論：
  - 城市印模可以放大地圖。地塊大小要在記憶體裡改 `generated_stamp_settings` 的矩形（`local.city-stamp-lot`），任務產生器會照新的矩形空出城市建築、道路和 POI。
  - 半寬 = 地圖半徑 + 約 34 m（給外圍 POI 自己往內伸的道具）。mirage 中心 ±76 m → 半寬 110。
  - 220 × 220 m 的地塊沒有讓城市任務產生失敗。
- 換別張大地圖時：改 `lot.txt` 的 `half`（16～200）。兩個城市大炮印模用同一個值。

### 太早進任務會崩潰；mod 0.2.0 改成幾秒內就改好（2026-12-05）

- 使用者問「兩個 gameplay mod 是不是必須同時啟用」：停用 darkfluid-port 的兩場（session 7225dbde、7a5d02a4）都在載入城市任務時崩潰。
  - 崩潰都在關卡產生的 SpawnLevelLayers 階段（引擎日誌 `executing_generation_pass`），位址不同：exe+0xcb304c、exe+0xd11376。
  - 兩場都是開遊戲後約 1～1.5 分鐘就進任務：7a5d 產生地圖時掃描還在跑（沒寫任何東西）；7225 在產生途中（14:54:02 開始）於 14:54:18 改了地塊，2 秒後崩潰。
  - 有開 darkfluid-port 的四場都在地塊改好之後才產生地圖，或沒開地塊 mod（64 m 地塊），都正常。
  - 所以兩個 mod 不必同時開。原因是時間：地塊 mod 的全記憶體掃描要 50～120 秒，跟關卡產生撞在一起。
- 0.2.0：先做 60 秒的快速查找，找不到才用全掃描。
  - 三場找到紀錄的 session，c7ce 的矩形都在某個 64 KB 邊界之後 0x3F64，5a54 的矩形在它之後 0x104B8。
  - 快速查找只讀每個 64 KB 的那一點，要兩個矩形都對（中心、半寬、0、1.0、1）才算數，幾毫秒就完成。
  - 日誌會寫「fast lookup N: 2 of 2 lot records found (… s after load)」。如果寫的是「found by the full scan」，代表快速查找沒找到，在那之前開的任務用的還是 64 m 地塊。
- 0.2.0 實測（2026-12-05 15:50、15:52，session b92c6b73、2031fd6d，沒開 darkfluid-port）：快速查找在載入後 12 秒、9 秒找到兩筆紀錄（每次查找約 170 ms；載入後前幾秒資料還沒在記憶體裡），位置照樣是 64 KB 邊界後 0x3F64。進 #148 沒有崩潰，使用者確認沒問題。

## Dust2-HQ-v1 實測（2026-12-05）

- 鐵絲網透明正常。
- 屋頂丟補給會彈，軌道類戰備可以用。
  - 屋頂的碰撞材質：高出主地面 3 m 以上的平面約 3.9 萬 m²，95% 是 physics_group_concrete → concrete，跟地面一樣。所以不是材質的問題。
  - 補給、支援武器這類用降落艙投放的戰備，戰備設定 +0x170 有 0x02 位元，要求落點 0.1 m 內有 hellpod 導航網格。軌道和飛鷹沒有這個位元，不查導航網格。
  - 推測屋頂沒有 hellpod 導航網格的原因是連通性（導航網格從種子點擴散，走不上去的屋頂不在裡面）或淨空，不是材質。原版遊戲的屋頂和高山也是這樣，Bingus 的 Better Stratagem Bounce 就是為此清掉 0x02。
- A 包箱子的布是灰色，CS2 是藍色。原因：glTF 的 baseColorFactor 沒套用。
  - 713 個材質槽裡有 478 個不是白色。畫出來的有 637 種「貼圖 × 色調」組合，用到 229 張貼圖。
  - 布料例子：dust_shipping_crate_tarp_02 有 6 種色調，例如 (0.451, 0.863, 1)。
  - 把色調烘進貼圖要多 449 張：原解析度多 0.96 GB，上限 1024 多 0.55 GB。
- B 通和 CT 室內全黑。glTF 的 KHR_lights_punctual 只有一盞燈（light_environment，太陽）。CS2 室內靠烘焙光照，燈的實體沒有匯出。要從地圖的實體資料（entities 的 vents_c）取出燈，再用遊戲原生的燈 unit 放進印模，才能照原樣補光。

## Dust2-HQ-v2：色調烘進貼圖（2026-12-05）

- `remake.py`：`tint=True` 時，每個材質槽用「名稱#rrggbb」當鍵（白色就只有名稱）。顏色貼圖在線性空間乘上 baseColorFactor，再轉回 sRGB。法線貼圖按名稱共用。
- 網格依材質槽索引（`glb_np` 的 `material_index`）分組，同一張貼圖的不同色調變成不同 HD2 材質。
- 結果：435 個帶色調的材質，例如 A 包布料 dust_shipping_crate_tarp_02#73dcff（0.451, 0.863, 1）。壓縮檔 830 MB（v1 496 MB），建置資料夾 2.2 GB。
- 還沒用到：部分 primitive 的 COLOR_0 頂點色。

## Dust2-HQ-v3：室內燈（2026-12-05，`scripts/lights.py`）

- CS2 的實體資料 `extracted_dust2/ents/.../default_ents.vents`：25 light_rect、4 light_barn、2 light_omni2、1 light_environment（太陽）。CS2 室內大多靠光照貼圖的反彈光，燈本身很少。
- 座標：Source2Viewer 的 glTF (x, y, z) = CS2 的 (y, z, x) × 0.0254。太陽節點的位置完全吻合，出生點都在地板上方 0.48 m。
- 燈的 unit：照抄 `content/env_ship/shiplight`（976 B，沒有網格和 GPU 資料，一個根節點，一盞點光源）。
  - 它 +0x10 引用整艘船的 geometry_group（GPU 200 MB），+0x18 引用材質 core/units/light，兩個都清成 0。任務地圖的燈具 unit（例如 habs_lamp_wall_01）這兩欄本來就是 0。
  - 燈的紀錄格式見 `lights.py` 檔頭（HD2SDK 的 Light，112 B）。顏色欄就是亮度：任務地圖燈具 395～2900（範圍 10～12 m），船內天花板燈 82（4.5 m）。
- 搬哪些燈：
  - CS2 的燈：上方 15 m 內有碰撞面才算室內，搬 19 盞。露天的 11 盞（CS2 模擬陽光反彈的補光板，和 27 m 高、30667 流明的天空補光）不搬，這部分交給遊戲自己的太陽。
  - 顏色 = CS2 顏色（sRGB 轉線性）× 流明 / π；範圍 = CS2 range × 0.0254，上限 25 m。都做成點光源、不投影。
  - 補光：取代光照貼圖的反彈光。每 5 m 一格，地板（朝上的面）上方 2～8 m 有天花板（朝下的面）就放一盞，離地 2.4 m，暖色 (1, 0.8, 0.58) × 80，範圍 8 m。dust2 約一百多盞。
  - 上限原本是 12 m，會算進 CT 東邊一個 12 m 高的封閉空間，改成 8 m。
- 限制：補光不跟時間變化，夜晚也一樣亮。亮度是估的，等實測再調（`CS2_SCALE`、`FILL_CD`）。

### HQ-v3 實測與 HQ-v4（2026-12-05）

- 使用者實測 v3：A 包的布變藍色（色調正確）。室內還是太暗，燈只照亮隧道的上半部。
- 原因一：下隧道兩盞 light_barn 離地 5 m，CS2 範圍只有 5.2 m，光到不了地板。CS2 靠烘焙反彈光補下半部。
  - v4：範圍至少是離地高度的 2.5 倍、最少 8 m（`REACH`、`RANGE_MIN`）。CS2 燈亮度 ×3（`CS2_SCALE`）。
- 原因二：v3 的補光要求地板上方 2～8 m 內有朝下的碰撞面。隧道內側的天花板很多沒有碰撞，樓梯上方第一個面是 10 m 高的屋頂底面，所以大多沒放到。
  - 改成上方 20 m 內第一個面朝下就算（`FILL_COVER`）。試過「任何面都算」，會在主地面放 257 盞，都在建築實體裡（實體底面沒封，第一個面是朝上的屋頂）。
  - 補光每 4 m 一盞，亮度 200（v3 是 80），範圍 9 m，共 377 盞。上隧道、樓梯、下隧道、CT 附近 6 m 內各有 5～7 盞。
- 使用者再回報（v3）：地圖室外有很多小光源。v3 的補光只要求「上方有面」，拱門、天橋、屋簷底下這些室外的地方也放了燈；v4 草稿放寬到 20 m 會更多，所以停掉重做。
  - 加上天空遮蔽判斷（`sky_blocked`）：從地板上方 1.5 m 往 16 個方向、30° 仰角射線，30 m 內有 75% 撞進地圖實體才算室內。射線點所在那一欄，上方第一個面朝上就是在實體裡（牆是垂直面，直線查不到，靠實體判斷）。
  - 各地點的遮蔽比例（30°）：隧道、樓梯、CT 附近 0.88～1.0；A 大、Catwalk、A 小、中門、A 點 0.06～0.62。45° 和 60° 分得比較差。
  - 上隧道靠 T 那段只有 0.38～0.75，大多不放補光；那裡有 CS2 自己的一盞燈。
  - 補光 377 → 約 104 盞。

### HQ-v5：全金屬問題與只用 CS2 的燈（2026-12-05）

- 使用者實測 v4：隧道亮了，但希望是 CS2 原本燈泡的照明，不要平均分佈的補光。
- CS2 編譯時把純烘焙的燈從實體資料刪掉，只剩 30 盞。地圖包裡有烘焙光照貼圖（lightmaps/directional_irradiance），但太陽和燈混在一起，不用。
- 燈具模型（外觀網格的材質名）：dust_hanging_light_02 吊燈 27 個，只有 4 個是 `_on`（亮著的燈泡，帶自發光遮罩，g_flSelfIllumBrightness 2.975），剛好對上 CS2 留下的 4 盞 light_barn；其他是 `_off`，在 CS2 裡也不亮。路燈、燈籠、燈柱都在室外。
- **重大發現：整張地圖被畫成全金屬。**
  - 母材質的顏色槽是 BaseColorMetalMap，A = 金屬度；法線槽是 NormalXyAoRoughMap（x、y、AO、粗糙度）。槽名查自 HD2SDK 的 `hashlists/shadervariables.txt`（每行「名稱 0x雜湊」）。
  - 我們直接用 CS2 顏色貼圖的 alpha，274 張裡 230 張是 255，所以全都是金屬。遊戲自己的貼圖：種植箱 0、販賣機平均 28、母材質預設 0。
  - 金屬沒有漫反射，燈打上去只剩高光，室內特別暗；戶外靠太陽直射和天空反射才勉強正常。
  - 修法（`metal=True`，`remake.with_metal`）：顏色 alpha = glTF metallicRoughnessTexture 的 B × metallicFactor（dust2 全是 0）；法線 alpha 保留 CS2 的粗糙度（CS2 粗糙度放在法線貼圖 alpha，glTF 的 MR 貼圖 G 是 0），不再固定 151。
  - （刪除舊結論：「其他已發佈地圖也要重建」不成立。使用者實測後決定維持 v4，見本節最後一行。）
- 燈：關掉補光格子（`FILL = False`），只放 CS2 屋頂下的 19 盞燈，範圍照 v4（至少照到地板），亮度 ×2。
- 還沒做：亮著的燈泡本身發光（要換有自發光槽的母材質，候選 d3701fc725106c09：NormalXyAoRoughMap、EmissiveFStop10IntensityMap、BaseColorMetalMap）。
- 使用者實測 v5（2026-12-05）：室外太黑，v4 已經夠用。v5 先不用，裝回 Dust2-HQ-v4（16:19）。燈光調整暫停。
- **結論（2026-12-06 更新）：新地圖一律 `metal=False`，不要開 `metal=True`。** 程式裡的 `with_metal` 只是被否決的實驗。上海 v1 誤開後，實機遠景和背光面也一樣太黑。

## TCS 印模佔地放大測試（2026-12-05）

- 目的：跟城市印模的地塊一樣，讓 TCS 印模登記的佔地蓋住整張 dust2，地形整平、外圍道具不伸進地圖。
- TCS 的佔地是圓：暗流體 mod 的 `MakeShape` 在執行時用 2024 年的圓建立印模的佔地紀錄（TCS-A `kC8` 10 個、TCS-B `kC9` 8 個），完全平坦的範圍約 140 m 見方。dust2 是 180 × 211 m，南邊還有平台到 y −192。
- `local.darkfluid-port` 1.3.1：mod 資料夾有 `tcs_area.txt`（每行 `circle x y r`，印模座標，公尺）時，兩個 TCS 印模都改用檔案裡的圓；沒有檔案就照舊。日誌會寫「tcs area: N circles from …」和「shape: Deactivate TCS site A …: N circles」。
- dust2 的檔案 `iceworld/tcs_area_dust2.txt`：35 個 40 m 圓，圓心在地圖和平台外擴 15 m 的範圍內，整體 x −142～134、y −246～150，地圖外 30 m 內覆蓋 95%。
- 沒動的：地點項目的半徑（+0xD8，維持範本值；以前改成 143～187 m 會讓 SpreadLocations 失敗）、TCS 的 24 m 間距。
- 可能的結果：地形整平範圍變大（想要的）；任務放不下一直重新產生（把圓縮小或刪掉 `tcs_area.txt`）。
- 連線：客機產生地形時也要用同一份 mod 和 `tcs_area.txt`，否則地形可能不一致。1.3.0 備份在 `iceworld/backup/local.darkfluid-port-1.3.0`。
- **實測（2026-12-05）：地形整平了。** 用 `tcs_area_dust2.txt`（35 個 40 m 圓）時 dust2 四周的地形整平，任務照常產生。

## 印模佔地（登記面積）總整理：怎麼改各類印模（2026-12-05，構建 25480438）

只做了資料分析，還沒有實機測試新的類別。工具：`analysis/stamp_footprints.py`（`summary` 印總表，給印模鍵印形狀、記憶體位移和登記）。名稱表：`analysis/stamp_names_25480438.txt`（115 個，FileDiver 雜湊表加前綴猜名）。資料來源：darkfluid-port 0.9.0 解密的現行 dl_bin，在 `F:\Game\A\HD2\A\0\hd2_old\20240601\dec\current\`。

### 名詞

- **佔地（形狀）**：`generated_stamp_settings` 裡印模的圓和矩形。決定地形整平的範圍，以及其他印模、城市街區、區域散佈物要讓開的範圍。
- **登記**：`generated_location_groups` 裡的地點項目（LocationStampInfo）。決定這個印模能出現在哪種地圖、哪個子區、離別人多遠，也就是 SpreadLocations 放不放得下。
- 兩者分開。佔地可以改得比登記半徑大很多（TCS 35 個圓、城市矩形 220 m 都成功）；登記半徑改大會放不下。

### 1. 佔地紀錄：`generated_stamp_settings.dl_bin`

- 單一 LDLD 實例，型別 StampHashMap（`b4572de7`），資料從 0x18 開始，開頭是 {位移 0x10, 數量 0x1000}。
- 這是 4096 格的雜湊表，每格 0x70：u64 印模鍵 + Stamp（0x68）。
  - 格號 = 鍵 & 0xFFF，衝突時往後找下一格（線性探測），空格的鍵是 0。
  - 現行用了 2530 格；其中 847 個有登記。
- Stamp 欄位（欄位名取自 FileDiver `datalibrary/zone_settings.go`，h = 鍵後 8 位元組）：

| 位移 | 陣列 | 每筆 | 內容 | 用到的印模數 |
|---|---|---|---|---|
| h+0x00 | 佔地圓 StampCircle | 0x14 | 中心 x、y，半徑，整平強度（f32，都是 1.0），是否整平（u8） | 1904 |
| h+0x10 | 佔地矩形 StampRectangle | 0x1C | 中心 x、y，半寬、半深，旋轉（弧度，登記過的都是 0），整平強度，是否整平 | 720 |
| h+0x20 | 入口 StampEntry | 0xC | 種類（stop、connection、junction）、方向、衛星種類、接哪條路 | 361 |
| h+0x30 | 路 StampSpline | 0x20 | 種類（小徑、超級地球、蟲族、機器人、光能族道路）、Vec2 折線、兩端入口 | 361 |
| h+0x40 | 延伸 StampExtension | 0x38 | 自己的圓和矩形、圖層、種類（expand / location）、生成權重 | 3（都沒登記） |
| h+0x50 | 代理 StampProxy | 0x30 | unit、旋轉、位置、縮放：隱形碰撞（ICBM 的 7 個空氣牆） | 58 |
| h+0x60 | u8 旋轉類型 | | 1：1961 個（野外的圓形印模）；2：369 個（城市、殖民地、工廠的矩形地塊）；其他 4、7、10、12… | |
| h+0x61 | u8 旗標 | | 107 個是 1 | |

- **記憶體**：整個解密檔（含 0x18 的檔頭）載入在 64 KB 對齊的位址，位移換成絕對指標。所以任何紀錄的位址 = 基底 + 檔案位移。
  - c7ce 的矩形在檔案 +0x73F64（64 KB 邊界後 0x3F64），5a54 的在 +0x8441C（差 0x104B8），跟 `local.city-stamp-lot` 0.2.0 在記憶體裡量到的完全一樣。
  - 所以找到一筆已知紀錄就能算出基底，再用「格號 = 鍵 & 0xFFF」直接找任何印模，不必全記憶體掃描。
- **更正**：之前記成「形狀紀錄 0xE0、h+0x68 是子關卡清單、h+0x80～+0xCF 五個清單、h+0xD0 u32」是錯的。紀錄只有 0x68，h+0x68 起是雜湊表的下一格（下一個印模的鍵和它的圓陣列）。
  - darkfluid-port 的 `MakeShape` 複製 0xD8 位元組，只是把鄰格的資料多帶進自己的副本，然後清掉，沒有影響。
  - 0.6.2 地圖一直重新產生，是因為清掉了 h+0x60 的旋轉類型。

### 2. 登記：`generated_location_groups.dl_bin`

- 14 個 LevelGenerationLocation 實例（0x38：id、u32、f32 0、u32 4、u32 6、f32 90、f32 130、最多放幾個（999 或 1）、LocationFlags、+0x28 分組陣列）→ 分組（0x18：id、+8 LocationStampInfo 陣列）→ 地點項目（0x1C8）。
- 各實例的用途（依名稱和內容判斷）：

| 實例 | 分組 / 項目 | 用途 | 佔地 |
|---|---|---|---|
| `f28cfc63` | 9 / 539 | 任務目標（主線、步驟、支線都在這裡）。分組依陣營：`13deaf52` 通用（ICBM、升旗、防守、軍事上傳）、`c9e7a89b` 鑽探、`1b00145d` `bd7c08ab` `a50869da` 蟲族、`e3ca9c16` `30a399a8` `ecc96d9b` 機器人、`8e6fac4f` 光能族 | 見總表 |
| `495d456d` | 11 / 136 | 敵方據點（蟲巢、機器人工廠、光能族據點），guard 16～38 | 12～138 m |
| `832b6beb` | 58 / 58 | 興趣點（POI，`gen_exploration_*`）。每個 POI 自己一組，一張地圖每種最多一個 | 4～53 m |
| `65bf7446` | 1 / 35 | 補給箱（`gen_cache_ammo_*`） | 半徑 2～4 m 的一個圓 |
| `6791752a` | 9 / 45 | 撤離點：野外 `gen_extraction_*` `se_extraction_*`、各星球地貌版、城市 `city_extraction_*`、殖民地 `colony_extraction_*`、工廠 | 13～100 m |
| `417ca3d9` | 1 / 5 | 熔岩地的過橋（`magma_crossing_*`） | 12～32 m |
| `11c5e9a9` | 1 / 1 | 一個 253 m 的特殊印模（guard 14，4 個圓，最大 187 m） | |
| 其他 7 個 | 各 0～21 項 | `e97abf26` `a7463c95` `e6f9311b` `3823ed6d`：最多放 1 個的特殊地點；`a29b3765`（21 項）、`af13d778`、`54d7d238`（空）：用途未知 | 17～66 m |

- 衛星（`generated_satellite_groups`，LocationStampInfo + 0x20）由登記 +0x100 的清單帶出來，放在地點周圍。
- 區域散佈（`generated_zone_data` ZoneSettings +0x10 的 StampGroup）：石頭、殘骸、城市街區等，按格子（6～56 m）填滿地圖，會避開已放的印模佔地。不經 SpreadLocations。

#### 地點項目的欄位（記憶體位移，鍵在 +8；`analysis/location_groups.py` 以鍵為 0，要減 8）

| 位移 | 欄位 | 現行值 | 作用 |
|---|---|---|---|
| +0x00 | Stamp 指標 | 檔案裡空，載入後指向雜湊表那一格 | 這筆登記用的佔地。換掉它只影響這筆登記（MakeShape 的做法） |
| +0x60 | 難度位元（u16） | 多數 0x3FE（1～9 級） | 位元 n = 第 n 級可用。缺 10、11 級時那兩級放不出來，地圖一直重新產生（darkfluid 0.5.9） |
| +0xC0 | MissionLocationTag[] | 1、2、(1,2,4)、3、5、(2,13) | 跟任務的地圖設定比對。同一個任務的城市版和野外版常常不同（c7ce 是 2，712c 是 1），所以不是「主線 / 支線」 |
| +0xD8 | 外接半徑 | 檔案 0；記憶體 = 佔地對印模原點的外接半徑 | **SpreadLocations 用來排間距**。ICBM 49.7、TCS+ 186.5、鑽探 51.8 / 84.6，跟 mod 日誌一致 |
| +0xDC / +0xE4 | 中心、半徑 | 檔案 0；記憶體 (0,0)、同 +0xD8 | 同上 |
| +0xE8 | 陣營位元 | 1 蟲、2 機器人、4 光能族、15 全部 | |
| +0x100 | 衛星分組 id[] | | 帶出周圍的小印模 |
| +0x134 / +0x138 | 子區類型 ×2 | 0、7～10、18、19、24 | 第一欄非 0 = 必須放在那種子區裡（城市地塊 7～10、殖民地 24）；第二欄配 +0x148 |
| +0x148 | 子區淨空距離 | 0、10～16、32、48、128 | 0xF2BA70：子區不允許這個項目時，要離它 ≥ 這個值 + 子區大小。2024 年暗流體 200 m 在標準地圖放不下 |
| +0x15F | 守軍類型 | 0、3～40 | 決定周圍的敵人；光能族 31～38 |
| +0x160 | 旗標 | 0x410、0x430、0x434、0x470… | |
| +0x190 | 地圖類型旗標 | 0 野外、2 殖民地、3 城市、5 工廠（只有機器人）、1 防守任務 | 對應區域設定 ZoneSettings +0x210 的允許清單：區域旗標 1（一般地形，ZoneTag 1）、2（殖民地，ZoneTag 2）、3（城市，ZoneTag 3）、5（工廠，ZoneTag 4） |

- 名稱說明：LocationFlag、SubRegionType 的值名在 FileDiver 只有長度。2、3、5 的意思是從實際內容對出來的（`colony_*`、`city_*`、只有機器人），可信度高；子區 24 = 殖民地、7～10 = 城市地塊等級是推論。
  - 更正「城市印模」一節：「機器人城市目標用子區 8、9」那些其實是 +0x190 = 5 的工廠印模。機器人在城市地圖（3）的目標多半是子區 0/7（城市外緣）。
- **「主線 / 步驟 / 支線 / POI」不在登記裡。** 任務列每個目標槽有 class（0 主線、1 步驟、2 支線、3 POI）和目標類型；候選印模是印模設定 S1 表裡列了這個類型的印模；再從登記裡挑出符合這張地圖（+0x190、子區、陣營、難度）的。這個構建裡步驟也各自佔一個印模（darkfluid 0.9.4 實測）。
  - 例：「取得存取碼」（類型 38）有 10 個印模：野外 `869d1968d2a50cf8`（2 個 35 m 圓）、殖民地 `1c4b9dbc63c28707`（96 × 96 m 矩形）、城市 `fbb4f96e28b710b9`（4 個矩形，最大 56 × 68 m）。

### 3. 總表：類別 × 地圖類型

數字是 `stamp_footprints.py summary` 的結果。「外接」= 登記半徑 +0xD8，min～中位～max。

| 類別 | 地圖 | 形狀 | 典型大小 | 改法 | 風險 |
|---|---|---|---|---|---|
| 主線、支線、步驟目標 | 野外（+0x190 = 0） | 1～18 個圓（323/350 只用圓） | 外接 4～47～220 m；圓半徑 2～99 m | 換登記的形狀指標（MakeShape、`tcs_area.txt`），或改共用紀錄的圓 | TCS 35 個圓已實測成功；外接半徑不能改大；放大後周圍其他印模放得下的位置變少 |
| 同上 | 殖民地內（2，子區 24/24） | 1 個矩形，32 m 格線 | 64×64～128×128，外接 68～113 m | 改共用紀錄的矩形（city-stamp-lot 做法） | 未測；殖民地圍牆和街區可能被推開或放不下 |
| 同上 | 殖民地外（2，子區 0/24，淨空 16） | 1～3 個矩形 | 30×30～64×160，外接 21～68～165 m | 同上 | 未測；淨空 16 m 是離殖民地的距離，矩形放大後可能碰到殖民地 |
| 同上 | 城市地塊（3，子區 7～10） | 1 個矩形 | 64×64（c7ce、5a54、城市撤離） | `local.city-stamp-lot` | **220 m 實測成功**；半寬 = 地圖半徑 + 34 m |
| 同上 | 城市內一般（3，子區 0/0） | 多半 1 個矩形 | 32×32～140×140（擊殺群 `il_killhorde_city_01` 140×140） | 同上 | 未測 |
| 同上 | 城市外緣（3，子區 0/7，淨空 16） | 矩形，少數加圓 | 56×56～144×150（城市防守 `se_defend_horde_city_*`） | 同上 | 未測 |
| 同上 | 工廠（5，只有機器人，子區 7～10） | 1 個矩形 | 22×38～132×132，外接 8～51～93 m | 同上 | 未測；工廠任務只有機器人 |
| 防守任務 | 野外（1） | 4～7 個圓 | 外接 107～131 m，圓半徑 20～95 m | 同野外 | 已經很大，再放大容易放不下 |
| 敵方據點 | 野外 | 1～8 個圓（78/80） | 外接 12～35～125 m；蟲巢子區 0/19、淨空 10～12 m | 同野外 | 一張地圖有很多據點，改共用紀錄會影響每一個 |
| 敵方據點 | 殖民地外 / 城市 / 工廠 | 矩形 | 32×32～96×96，殖民地最大 137.6 m | 同矩形 | 同上 |
| 興趣點（POI） | 野外 | 1～5 個圓 | 外接 4～28～53 m | 同野外 | 每個 POI 自己一組，一張地圖放很多個；放大會擠掉其他 POI |
| 補給箱 | 野外 | 1 個圓 | 半徑 2～4 m | 不值得改 | |
| 撤離點 | 野外 | 1～7 個圓 | 外接 13～49～100 m | 同野外 | 撤離由地圖自己放，放不下時整張地圖重新產生 |
| 撤離點 | 城市 / 殖民地 / 工廠 | 64×64 矩形 / 32 m 格矩形 / 1～3 個圓（淨空 128） | 外接 45 / 68～93 / 40～52 m | 同上 | 同上 |

### 4. 代表性印模鍵與數值

| 類別 | 地圖 | 鍵 | 名稱 | 佔地 | 外接 |
|---|---|---|---|---|---|
| 主線 | 野外 | `413c46c846ca6482` | gen_prime_launch_icbm_01 | 圓 (4,−5) r39、(−15,15) r28；7 個代理 | 49.7 |
| 主線 | 野外 | `bad5217538d72158` | gen_prime_raise_flag_01 | 2 個圓 r26～30 | 38.3 |
| 主線 | 野外 | `ae345c87ac24630f` / `b0b4c38ebce49fda` | gen_prime_prospecting_drill_01 / 02 | 6 / 5 個圓 r13～27 | 51.8 / 84.6 |
| 主線 | 野外（小地圖） | `e5507fb92bd845a6` | TCS+ 站（類型 25） | 12 個圓 r27～74 | 186.5 |
| 主線 | 野外 | `ff25384c493d228f` | 類型 25 的另一版 | 13 個圓 r12～99 | 220.0 |
| 主線 | 野外 | `712c83a1741306b8` / `f7a284ca93149c87` | 擊落母艦（類型 156）殖民地版 / 野外版 | 96×96 在 (32,32) / 9 個圓 | 113.1 / 75.7 |
| 主線 | 城市地塊 | `c7ce516136b0e10f` / `5a54edf794bde5ed` | 擊落母艦城市版 | 64×64 在 (−9.9,−0.2) / (0.6,−1.1) | 52.8 / 46.5 |
| 主線 | 城市 | `d2f8df201b42d908` | il_killhorde_city_01 | 140×140 | 99.0 |
| 主線 | 城市 | `b56780e8790c927f` | il_reclaim_location_city_01 | 72×72 | 50.9 |
| 主線 | 工廠 | `e74a9a91cf637bce` | （類型 113） | 132×132 | 93.3 |
| 主線 | 防守 | `4c05e22cd4ee1678` | se_defend_horde_02 | 5 個圓 r47～95 | 131.3 |
| 步驟 | 野外 / 殖民地 / 城市 | `869d1968d2a50cf8` / `1c4b9dbc63c28707` / `fbb4f96e28b710b9` | 取得存取碼（類型 38） | 2 圓 r35 / 96×96 / 4 個矩形 | 52.9 / 113.1 / 44.1 |
| 支線 | 野外 | `5729bc90ed8438e7` | gen_tac_sam_site_01 | 3 個圓 r12～18 | 31.4 |
| 支線 | 野外 | `716d6de62f20ff46` | gen_sub_military_uplink_01 | 4 個圓 r11～27 | 36.3 |
| 支線 | 野外 | `932d9860bd78c90c` | gen_tac_radar_wagon_01 | 1 個圓 r5 | 4.7 |
| 支線 | 殖民地外 | `7658d4d8f209738f` | colony_tac_sam_site_02 | 64×64 在 (−16,16) | 67.9 |
| 支線 | 城市外緣 | `71f563b965aa8d13` | city_tac_seaf_artillery_01 | 64×64 | 45.3 |
| 據點 | 野外 | `b6e268d1fd988aab` / `0f8d3e58b8c16516` | 蟲巢（guard 16 / 18） | 1 圓 r19 / 5 圓 r15～38 | 22.0 / 57.6 |
| 據點 | 殖民地外 | `c5e2e9067376c138` | 機器人（guard 24） | 64×96 + 64×64 | 137.6 |
| 據點 | 城市地塊 | `205c4a7805e12596` | 光能族（guard 32） | 64×64 | 45.3 |
| 據點 | 工廠 | `15500f99c346ec9f` | 機器人（guard 24） | 68×68 | 48.1 |
| POI | 野外 | `62e2fe7c88fe61ce` / `7b0abc5495ea14ab` | gen_exploration_bunker_01 / habs_04 | 3 個圓 r11～12 / r17～31 | 17.7 / 49.8 |
| 補給箱 | 野外 | `b4ef8e44c9dbc54a` | gen_cache_ammo_4m_01 | 1 個圓 r4 | 4.0 |
| 撤離 | 野外 | `ebaefa35380ebb74` / `598680f9617b2079` | gen_extraction_01 / gen_extraction_horde_01 | 1 圓 r32 / 4 圓 r44～57 | 32 / 100.1 |
| 撤離 | 城市 / 殖民地 | `c90d12a7066e1392` / `52aed306622ab5bb` | city_extraction_01 / colony_extraction_02 | 64×64 / 3 個矩形 | 45.3 / 93.3 |

### 5. 改大的方法

**A. 改共用的佔地紀錄（`local.city-stamp-lot` 的做法）**

- 在雜湊表那一格原地改：矩形的半寬半深、圓的半徑和位置。
- 要加圓或矩形：配一塊新記憶體放新陣列，把 {指標, 數量} 改過去（MakeShape 也是這樣做）。
- 影響每一個用到這個印模的地方（所有登記、衛星）。
- 找紀錄：用一筆已知紀錄算出 64 KB 對齊的基底，再用「格號 = 鍵 & 0xFFF」往後找鍵，幾毫秒就好（city-stamp-lot 0.2.0 的快速查找就是這個原理的特例）。
- 時機：資料載入後、第一次產生地圖前。產生途中改會崩潰（2026-12-05，SpawnLevelLayers）。

**B. 換登記的形狀指標（`local.darkfluid-port` 的 `MakeShape`、`tcs_area.txt`）**

- 地點項目 +0x00 改指向自己做的 Stamp 副本，只影響這筆登記，同一個印模別處的用法不變。
- 需要能走到地點項目：darkfluid-port 是在產生流程的 pass 裡找 holder（+0x38 集合、+0xBC 數量，集合 +0x28 分組、+0x30 數量）。
- 外接半徑（+0xD8～+0xE7）照舊或自己設定。暗流體的 TCS 項目用 ICBM 的 49.7 m，佔地卻是 35 個圓（圓心範圍約 280 × 400 m），實測正常。

**通用的做法（還沒寫）**：一個 code mod 讀 `footprint.txt`，每行 `rect <鍵> <第幾個> cx cy 半寬 半深` 或 `circles <鍵>` 接著幾行 `circle x y r`，用 A 的方式改共用紀錄。城市、殖民地、工廠的矩形和野外的圓都能用同一支。要不要寫等使用者決定。

**不要做**

- 不要改 +0xD8 外接半徑：143～187 m 在標準地圖兩個大印模時 SpreadLocations 每次都失敗。TCS+ 站 186.5 m 能放，是因為它是小地圖上唯一的主角。
- 不要清 h+0x60 旋轉類型（0.6.2：所有印模都放不下）。
- 不要隨意改 +0x134/+0x138/+0x148/+0x190：這些決定能不能出現在這種地圖。暗流體 2024 年的淨空 200 m 就是放不下的原因之一。

**外接半徑是什麼時候算的（推論，未直接驗證）**：檔案裡是 0，記憶體裡等於佔地的外接半徑，所以是遊戲載入時算的。city-stamp-lot 把矩形改成 220 m 後（外接會變 163 m）任務照常產生，TCS 用 49.7 m 的半徑配幾百公尺的佔地也正常，所以應該不是每次產生地圖時重算。要確定的話，在城市任務載入後讀 c7ce 登記的 +0xD8（52.8 = 沒重算）。

### 6. 限制

- **地圖大小**：佔地越大，同一張地圖上其他印模（其他目標、據點、POI、撤離點）能放的位置越少。全部放不下時 SpreadLocations 設失敗旗標（gen+0x19B0EA），整張地圖重新產生，可能一直重來。
  - 實測過的上限：TCS 小地圖上 35 個 40 m 圓（圓心範圍約 280 × 400 m）、城市 220 × 220 m 矩形，都正常。
  - 野外標準地圖上放大大型主線印模還沒測。
- **間距**：SpreadLocations 只看外接半徑，佔地放大後別的印模可能被排在近處，然後被放大的佔地擋掉（POI、街區會讓開），或者整平時互相重疊。城市的例子：POI 會讓到矩形外，但 POI 自己的道具還會往內伸約 30 m，所以矩形要比地圖大 34 m。
- **一直重新產生**：先縮小佔地，或拿掉修改（刪 `tcs_area.txt`、`lot.txt` 改回 32），確認是佔地造成的。darkfluid-port 的 SpreadDetour 日誌會寫「placement failed 0 -> 1」。
- **連線**：作戰只同步任務設定 id 和種子，每台機器都自己產生地圖。所以所有玩家都要用同一份 mod 和同一份設定（`lot.txt`、`tcs_area.txt`），否則客機的地形、建築跟房主不一樣，位置會對不上。地圖包本身也是每個人都要裝。

### 7. 要實機驗證的項目（做之前先問使用者）

1. 外接半徑會不會重算：城市任務載入後讀 c7ce 登記 +0xD8。
2. 殖民地、工廠的矩形改大：選一個 64×64 的地塊改成 128×128，看殖民地圍牆、工廠建築怎麼讓。
3. 野外標準地圖的主線印模（例如 ICBM 的兩個圓）放大到 100 m 左右，看會不會一直重新產生。
4. 子區 24 = 殖民地、7～10 = 城市地塊等級，用實機截圖對照。

## BF4 上海之圍 C 點大樓（2026-12-05 起）

- 來源：BF4（`F:\Game\Steam\steamapps\common\Battlefield 4`，構建 179547）的 `MP_Siege`。擷取工具 Frosty Editor 1.0.6.3（`tools/frosty-1.0.6.3/`，官方 GitHub release，zip 95,709,035 B，SHA-256 `6eca779a…9106f8`）。
- 資源在 `levels/mp/mp_siege/objects/mp_siege_skyscraper/`：
  - `mp_siege_skyscraper_foundation_Mesh`（RigidMeshAsset）：只是一圈薄基座，不是大樓下半段。
  - `mp_siege_skyscraper_upper_animation_Mesh`（SkinnedMeshAsset，骨架 `MP_Siege_Skyscraper_Upper_Skeleton`，倒塌動畫 `..._Upper_animset`）：整棟大樓。中段的斜線是 Levolution 斷開的位置。
  - `..._Foundation_Physics_...`（HavokAsset）、`SS_Interior_01`（ShaderGraph）。
  - 同層還有 `BD_LedScreen`（大螢幕）、`SkyscraperSpotlights_01`、`BD_MP_Siege_RooftopCluster_01`。
- 匯出：Frosty → Export → OBJ，Skeleton 選 Upper_Skeleton，ExportSingleLod 勾選，單位是公尺、Y 朝上。檔案 `extracted_bf4/mp_siege_skyscraper_upper_animation_Mesh.obj`（2.4 MB）。
- 上半段的內容（骨架初始姿勢 = 站著的大樓）：
  - 2 萬頂點、1.18 萬面、11 個材質。面數很少，負擔主要會在貼圖。
  - 範圍 x −60.8～33.9、y 12.9～216.1、z −34.0～35.1：寬 95 m、深 69 m、高 203 m。底部（y 16～48）約 66 × 58 m，中心約在 (−6, 0)。越往上越往 −x 偏。
  - 每層都有樓板（`ilp_concrete`，水平面共 13 萬 m²，每層約 1500～2400 m²），窗戶後面不是空的；但看不出樓梯或電梯井，BF4 裡這些樓層本來就進不去。
  - 頂樓 y 198～216 有木地板、地磚、白色混凝土、壁板：這是 C 點所在的頂層，BF4 裡搭電梯上去的地方。
  - y 12.9 以下沒有東西，一樓大廳和電梯應該在別的資源（`Architecture`、`MP_Siege_Clusters`）。
- 使用者指出 `Objects/MP_Siege_SkyScraper` 那個網格沒有一樓柱子。查 Frosty 快取（`tools/frosty-1.0.6.3/FrostyEditor/FrostyEditor/Caches/bf4.cache`，用 grep 找資源路徑）後發現真正的大樓在 `Levels/MP/MP_Siege/Architecture/MP_Siege_Skyscraper_01/`：
  - 網格：`mp_siege_skyscraper_bottom_mesh`、`_middle_mesh`（另有 `_middle_animation_mesh` 配 `Middle_Skeleton`、倒塌後的 `_middle_ruin_mesh`）、`_top_mesh`、`_01_pillar_mesh`、`_01_pillar_cluster_01_mesh`、`_01_entrance_mesh`、`_01_entrance_windows_mesh`、`_01_top_glassfloor(_cluster)_mesh`、`skyscraperawning_01_mesh`、`_windowboard_01_mesh`，以及頂樓酒吧的天花板 `SkybarCeilingTiles_*`。
  - 預製物（擺放位置）：`PF_SiegeSkyscraperBottom_01`、`PF_SkyScraperPillars_01`、`PF_Siege_SkyScraper_Middle_Animation`；電梯是 `Levels/MP/MP_Siege/Prefabs/PF_Skyscraper_Elevators`，按鈕在 `PlaceHolders/ElevatorButton_*`。
  - 外牆大螢幕的材質：`Shaders/SS_ExteriorGlass_01_ScreenMovieTexture`、`_BlueScreen`、`_BrokenMovieTexture`（以後放 Bad Apple 的位置）。
  - `Objects/MP_Siege_SkyScraper` 的 upper_animation 推測是倒塌動畫用的低面數版本。
- 指令匯出（2026-12-05）：`scripts/frosty_export.cs` 編成 `FrostyExport.exe`，放在 Frosty 資料夾裡（編譯指令寫在檔頭）。只讀遊戲，不寫遊戲資料夾。用法：
  - `list <前綴>`：列出 ebx 的名稱和類型。
  - `export <輸出資料夾> <ebx>[|骨架] ...`：每個網格輸出一個 OBJ，取 LOD0。
  - `prefab <ebx> ...`：列出每個有 transform 的物件，包含放了什麼、位置和三軸；靜態模型群組會列出每個成員的實例。
  - `who <ebx> ...`：從快取的相依清單反查哪些資源引用它。
  - 無介面執行要兩件事：先建立一個 WPF `Application`，因為外掛圖示用 pack:// URI；`FrostyTaskWindow` 用 `GetUninitializedObject` 建立。
  - 22 個網格輸出在 `extracted_bf4/`。
- 擺放關係，座標都在 `Prefabs/PF_Skyscraper_Setpiece` 的座標系裡。這個預製件放在關卡圖層 `gen4_content/layer0_base4_gen4` 的 (224.410, 62.842, −266.881)，沒有旋轉：
  - `Skyscraper_Base_Upper` (−5.462, 1.042, −0.008) 裡有：
    - Middle (−19.840, 0, 5.120)
    - Top (−19.846, 214.215, 5.122)
    - 62 片頂樓酒吧天花板，y 219.336
    - 酒吧家具、TV 和燈光
  - `PF_SiegeSkyscraperBottom_01` (−6.246, 3.829, −3.031) 裡有 Bottom (−19.065, −2.549, 8.151)，加上地毯和沙發。
  - Entrance 和 Entrance_Windows 在 (−25.312, 1.264, 5.120)。
  - **一樓柱子** `PF_SkyScraperPillars_01` (−35.221, −0.640, −24.152)：8 根 `_01_Pillar` 加 4 根 `_01_Pillar_Destruction`。後者炸掉後換成 `_Pillar_Cluster_01` 碎塊。柱子每根 3.8 m 見方、16.1 m 高。
  - 遮雨棚 ×2、WindowBoard ×1。
  - `PF_Skyscraper_Elevators` 放 6 部 `Objects/Props/Elevator_02/PF_Elevator_03_Teleport`。**BF4 的電梯本身就是傳送**，跟我們打算用的做法一樣。
  - 外牆螢幕 `VideoScreen_Skyscraper_S512_01` 放在關卡圖層，是周圍其他大樓的螢幕，不是這棟的。
  - 倒塌用的 `Objects/MP_Siege_SkyScraper` 那組（upper_animation、foundation）擺在 `PF_Skyscraper_Animation` (−28.707, 1.167, 5.114)。這組不用。
- 組合：`python -I scripts/assemble_bf4_tower.py extracted_bf4 extracted_bf4/assembled/siege_tower_assembled.obj`。
  - 共 84 塊、約 2.4 萬面。
  - 已重新置中：大樓中心在 x = z = 0，大廳地面（預製件 y 1.0）在 y = 0。
  - 範圍 x −46～46、y −8～224、z −34.5～35（含遮雨棚）。大樓本體約 72 × 69 m。
  - 三視圖 `extracted_bf4/assembled/siege_tower_views.png`：各塊對得上；柱子剛好在外牆一圈上；Top 接在 Middle 上面（y 約 211）。
  - 假設的部分：頂樓玻璃地板放在 Top 原點、foundation 放在 Bottom 原點（範圍和外牆吻合）。`_02` 天花板和可破壞柱子沒有匯出，用 `_01` 和一般柱子代替。
  - 還沒做：電梯車廂和按鈕的網格、酒吧家具。
- 貼圖（2026-12-05）：
  - **在哪裡**：
    - BF4 的網格本身不帶貼圖清單，貼圖在關卡的 MeshVariationDatabase。這棟用 `Levels/MP/MP_Siege/Gen4_content/MeshVariationDb_Win32`；`CONTENT` 那份只有 foundation。
    - 每個網格每個材質一組 Diffuse / Normal / SpecSmooth。鉻材質叫 `TextureDiffuse`；foundation 是 `Negative*`（地磚）/`Positive*`（水）兩層混合。
  - **指令**：
    - `FrostyExport materials` 列網格的分段（就是 OBJ 的 usemtl 名稱）和材質序號。
    - `mvdb` 列每個材質的貼圖。
    - `texture <資料夾> png <貼圖 ebx>...` 輸出圖檔，用 Frosty 的 `TexturePlugin.TextureExporter`。
  - **輸出**：`extracted_bf4/textures/`，59 張 PNG，152 MB，大多 2048²，`T_ConcreteTile_02_N/_S` 是 4096²。
    - 法線是 BC5（NormalDXN），只有 XY 兩個通道。
    - 同資料夾的 `mesh_materials.txt`、`mesh_variation_textures.txt` 是上面兩個指令的輸出，組合腳本靠這兩個檔對貼圖。
  - **自訂 ShaderGraph 材質**（`SS_*`）在資料庫裡沒有貼圖：貼圖編在著色器裡，ebx 也沒有相依可查。
    - 用名稱對 `Architecture/MP_Siege_Skyscraper_01/Textures` 的圖：外牆玻璃 → `T_ExteriorGlass_01/02`，大廳玻璃 → `T_ExteriorGlass_02`。
    - 柱子只有 `T_SkyscraperPillar_M/N/S`，沒有顏色圖：M 是遮罩，顏色應該來自著色器參數。
  - **還沒有顏色圖的 10 個材質**：
    - 柱子、頂樓玻璃地板。
    - 一樓燈（自發光）、木牆和頂樓木板（`SS_Wallpaper_01_Masked`）。
    - 中段樓板（`SS_Interior_01`）。
    - 頂樓白混凝土和兩種壁板（`SS_MP_Siege_Panels_Mask_*`）。
    - 這些原本在 MTL 裡是灰色。
  - **補上的代用貼圖**（`assemble_bf4_tower.py` 的 `SUBSTITUTE`，MTL 註明 guessed）：
    - 柱子：`T_SkyscraperPillar_M` 其實是幾乎單色的深石板灰 (64, 69, 78)，當顏色圖用。
    - 木牆、頂樓木板（`SS_Wallpaper_01_Masked`）：網格材質帶的向量 BGColor (0.038, 0.009, 0.009)、Pattern (0.060, 0.017, 0.017) 是線性色，換算成單色深紅 (58, 26, 26)，寫成 `solid_wallpaper.png`。
    - 一樓燈（`ObjectPreset_Emissive`）：EmissiveColor (10, 15, 20) → 冷白 (215, 232, 255)，寫成 `solid_light.png`。
    - 沒有任何參數的：頂樓白混凝土和中段樓板用 `T_Concrete_Generic_02`，兩種壁板用 `T_WallPanels_01`，頂樓玻璃地板用 `T_ExteriorGlass_01`。
    - 現在 46 個材質都有顏色圖，其中 15 個是猜的或代用的。
  - **組合腳本**：現在會一起寫 `siege_tower_assembled.mtl`。材質名稱是「網格名.分段名」，`map_Kd` 指向 `../textures/`，法線和 SpecSmooth 寫在註解。
  - **檢查**：`assembled/siege_tower_textured.png` 是每個三角形取 UV 中心顏色的平塗預覽。外牆玻璃、大廳窗框、柱子、遮雨棚都在對的位置，UV 沒有錯位。
- 佔地估算（2026-12-05，未實測）：
  - **組好的大樓**（大樓中心在原點，大廳地面 y = 0）：
    - 地面那一層（y 0～20）是 x ±46.3、z −34～34.5，含兩側遮雨棚。不含遮雨棚是 73 × 70 m。
    - y 20 以上都在 x −38～42、z ±35.2 以內，越高越不往外凸。
    - 頂樓屋頂 64 × 60 m，高 224 m。
    - 地面下有 bottom 到 −7.9 m 和柱腳到 −1.6 m。城市地形整平後會埋在地下，除非那是能走的地下層，還沒查。
  - **規則**（mirage 220 m 實測）：地塊半寬 = 內容離地塊中心最遠的距離 + 34 m。POI 會讓到矩形外，但它的樹會往內伸約 30 m。`local.city-stamp-lot` 的 `lot.txt` 只有一個 `half`，地塊是正方形。
  - **方案 A（建議）：大炮放地上**：
    - 大炮組照 mirage 的做法整組移到大樓旁的空地。大炮空地約 30 × 40 m，控制台在大炮南邊 16 m。
    - 放在遮雨棚外（+x 側）：內容 x −46～81、z ±35。內容中心要放在地塊中心，所以大樓在地塊座標 x −17。
    - 半寬 63.7 + 34 ≈ 98：`half 98`，196 × 196 m，比實測過的 220 m 小。
  - **方案 B：大炮放頂樓屋頂**：
    - 內容只有大樓，半寬 46.3 + 34 ≈ 81：`half 81`，162 × 162 m。
    - 但上去要靠電梯傳送 mod，每個人都要裝；沒裝的人上不去。
  - **兩個方案都要實機確認的**：
    - （不用考慮）母艦：使用者確認母艦在遊戲邊界外，跟大樓不會碰到，只要管印模佔地。
    - 224 m 高的 unit 會不會被距離或包圍盒裁掉、陰影對不對。
    - 大廳的出入口：BF4 大廳玻璃是可破壞的。HD2 碰撞如果照外觀網格做，大廳就進不去。入口窗戶（`entrance_windows`）不做碰撞，就能從玻璃牆走進大廳搭電梯。
  - **座標**：印模座標是水平 x、y，BF4 的 z 換成印模的 y，方向跟 mirage 一樣在 `build_city_stamp.py` 處理。
- **城市印模建置（2026-12-05，方案 B：大炮放屋頂；已建好，未安裝、未實測）**：
  - **glb**：`python -I scripts/build_siege_glb.py`（預設讀 `extracted_bf4/assembled/`，寫到 `extracted_bf4/`）。
    - 外觀 `extracted_bf4/glb/maps/mp_siege_tower/world.glb`：84 個物件 × 材質共 177 個 primitive、31,066 面、46 個材質、41 張圖（uri 相對路徑），1 MiB。每個 primitive 都有 UV 和法線，最大 4,506 頂點。座標跟 OBJ 一樣（Y 朝上，範圍 x ±46.3、y −7.9～224.3、z ±35.2）。
    - 顏色圖 46 張直接複製；法線 34 張從 BC5（只有 XY）重建 Z 存成 `*_normal.png`（檔名要含小寫 normal，`remake.materials` 只收這種）；9 張平面預設法線（`NormalmapDefault_N`、`DefaultNormal_N`）不用，材質用父代的。
    - 碰撞 `extracted_bf4/physglb/maps/mp_siege_tower/world_physics_physics.glb`：83 個 node（每個 OBJ 物件一個，三角照抄），30,758 面，44 MiB。`entrance_windows`（大廳玻璃）不做，所以大廈進得去。node 名稱用 `physics_group_concrete / metal / wood / glass`，`remake.hd2_material` 靠名稱對 HD2 物理材質（glass 沒有對應，變 concrete）。
    - BF4 和 glTF 的左右手：還沒確認。招牌文字（`T_WoodPatternChinese_01` 的窗板）會不會左右相反，要看遊戲裡的樣子。
  - **`remake.MAPS["siege"]`**：`root="extracted_bf4"`、`map="mp_siege_tower"`、`name="content/bf4/mp_siege_tower"`、`tag="bf4_mp_siege"`、`terrain="all"`、`lift=0`、`tex_max=2048`、`nrm_max=1024`、`stamp="city"`、`cannon_at=(-1.0, -12.0)`，沒有 skip。
    - 新設定 **`floor_z`**：直接指定地面高度（glTF y，這裡是大廳地面 0）。`remake.frame()` 有 `floor_z` 就不再用「最常見的柱頂」當地面（這棟會選到 220 m 的屋頂，整棟往下沉）。`to_hd2` 後大廳地面在 z 0.2（FLOOR_LIFT）。
    - 座標：中心 (−0.02, −0.37)，範圍 x ±46.25、y ±34.83。HD2 (x, y) = (glTF x, −glTF z)，所以 glTF 的 +z 是 HD2 的南邊（y 負）。
  - **屋頂量測**（`remake.layers()` 的最高層，HD2 座標）：
    - 南半 (y −29～−10)：平的屋頂 z 220.5，x −25～29。這是 `m_Skyscraper_ConcreteTile_01`。
    - 北半 (y −9～+9)：x −25～9 是 skybar 內部（210～215，低 5～10 m），x 9～29 是 215 的平台。
    - 更北 (y 10～29)：z 220.9 的平台（女兒牆內圈）。
    - 屋頂南緣 y −28.5。控制台在大炮南邊 16 m，所以大炮放 (−1, −12)：`floor_at` 220.70，控制台 (−1, −28) 220.70，都還在屋頂上。
  - **建置**：`python -I scripts/build_city_stamp.py siege` → `build/city-siege/`（24 秒，`read back OK`）。日誌 `build/siege_glb.log`、`build/siege_build.log`。
    - 碰撞：83 個 mesh、30,703 面（55 個退化面丟掉）→ 3 個 mesh shape（concrete 12,003、metal 8,250、wood 10,450 面），1 個碰撞 unit。
    - 外觀：1 個 unit、46 個材質、GPU 2 MiB。貼圖 2048（部分 1024），法線 1024。
    - 兩個 patch 各 138 個資源：主檔 2 MiB、GPU 208 MiB。比 mirage（196 MiB）大一點，因為貼圖用原尺寸。
    - c7ce：8 個炮組移到 (−10.9, −12.2, 220.7)，2 個我們的，151 個下沉。5a54：(−0.4, −13.1, 220.7)，204 個下沉。
    - 炮組裡的兩個鎖（`b18c84d2`、`c6f7a29c`）落在炮北邊 5 m、z 213（炮地下 7.6 m）。mirage 也是埋在地下 7.6 m，所以照 mirage 的做法沒動；但這裡那個位置是 skybar 的室內（y −7），不是實心地下。實測要留意。
    - 讀回 pack 檢查過：視覺 unit 的 MeshInfo 包圍盒 (−46.25, −7.74, −34.83)～(34.83, 46.25, 224.54)、半徑 226.86，涵蓋整棟（遊戲會不會另外按距離裁掉，只能實測）。碰撞 unit 3 個 actor（kind 3 mesh，材質 concrete / metal / wood，filter `f2760503`）。兩個 level 裡我們的放置：視覺在地塊中心 z 0、碰撞 z −30（`COL_SINK`）、炮組 z 219～229。
  - **安裝前要知道的**：
    - 遊戲 mods 裡已有 `zz.mirage-city`（`build/city-mirage` 的複本）。兩個 pack 改寫同樣的 c7ce / 5a54 level，**不能同時裝**：裝 siege 前要把 `zz.mirage-city` 拿掉。
    - `local.city-stamp-lot/lot.txt` 現在是 `half 110`（mirage 用）。siege 只要 `half 81`，但 110 也能用（多清周圍城市）；改 81 的話 mirage 會放不下。兩個印模共用這個值。
  - **已安裝（2026-12-05 20:53，未實測）**：`build/city-siege/` 複製到 `F:\Game\A\HD2\HellForgev5\mods\zz.siege-city\`（6 個檔，雜湊核對過），資料夾沒有 `hellforge-mod.json`，啟動器會把它當成資料包 `pack.zz-siege-city`。
    - 啟動器的 mod 清單在每個 session 的 `logs/sessions/<id>/session-mods.json`（`pack.*` 是資料包，`loader=False`；有 DLL 的才是 `loader=True`）。12-05 20:21 那次 `zz.mirage-city` 和 `local.city-stamp-lot` 都**沒啟用**（17:53 那次還有），所以 mirage 資料夾留著沒動，直接裝 siege。
    - 要啟用 siege：在 HellForge 啟動器的 Mods 清單勾 `zz.siege-city`（和 `local.city-stamp-lot`）；**不要同時勾 `zz.mirage-city`**。
  - **還沒做**：安裝、進遊戲實測（要先問使用者）。要確認：224 m 的 unit 會不會被裁掉、增援能不能落在屋頂、大廳進不進得去、招牌左右、炮組在屋頂上能不能操作。

## 11 級野外地塊放大（2026-12-06）

### 本輪範圍與狀態

- 只改登記佔地的輸入檔，並加唯讀量測。不設計目標，不強制任務組。
- 原始碼升到 local.darkfluid-port 1.3.2。MakeShape、PlaceItems、ObjectivesDetour 與 1.3.1 完全相同。
- +0xD8 外接半徑仍用 ICBM 範本的約 49.7 m。+0x60 難度位元、TCS 的 24 m 間距、h+0x60 旋轉類型都不改。
- 1.3.1 的 circle 行仍可用。新增的 # tcs source/lot/platform 註解只供記錄，不會加入矩形或改形狀。
- 沒加 square 語法。統一由 Python 產生 circle，避免 C/Python 兩套算法不一致。
- 建置成功：使用安裝內既有 CLI、SDK 20、Zig。將 SDK/工具複製到工作區 iceworld/build/tcs-area-1.3.2，再建置其中的 mod；沒有下載。
- 建置輸出：iceworld/build/tcs-area-1.3.2/mod/darkfluid_port.dll，183,808 bytes。CLI 原始輸出在同層的 build-cli.log。
- 離線測試 8 項通過。涵蓋四份實際檔案、float32 讀回、偏移中心、極小地塊的大座標精度、平台、隨機尺寸、非法值、CLI。
- **尚未安裝。** 本工作階段只允許寫工作區，不能寫 F 槽安裝目錄。F 槽仍是 1.3.1，tcs_area.txt 仍是原本 dust2 的 35 圓。四份新檔只在工作區與離線建置資料夾。
- 安裝前的程序檢查沒有 helldivers2.exe。1.3.1 已備份到 iceworld/backup/local.darkfluid-port-1.3.1/；既有備份不覆寫。
- iceworld/tcs_area_dust2.txt 與安裝中的 tcs_area.txt 均未改，SHA-256：6a661a3065df43358b816dd8b69b1a6acddc25fb962857288642b9ce3bd74a14。
- 沒改 hellforge-mods.json、其他 mod、遊戲檔案。沒裝 Complex Operations。沒啟動遊戲，未做實機或多人驗證。

### 佔地檔與產生方式

- 工具：iceworld/scripts/make_tcs_area.py。僅 Python 3 標準庫。
- 每個小矩形用外接圓蓋住。圓心先轉成檔案小數與 float32，再用四角最遠距離加約 1 mm 餘裕決定半徑。
- 四角都在圓內，整個矩形就都在圓內。覆蓋率是幾何證明，不是取樣推估。
- 最多 64 圓，每圓 0 < r < 400 m。超出預算、非有限值、反向矩形會拒絕，不寫不完整檔。
- --center X Y 偏移方形中心。--platform XMIN YMIN XMAX YMAX 是印模絕對座標，不隨中心自動平移。
- 平台完全在方形內就不另加圓。否則兩塊共用 64 圓預算。
- 四份交付檔都要求保留既有 dust2 南側平台：原範圍 x -86..6、y -192..-105，四邊加原測試的 15 m，得到 x -101..21、y -207..-90。只保護既有平台地形，不移動物件、不改目標。
- 220/400 m 檔含這塊額外平台。600/900 m 方形已包住它，不需額外圓。220 m 若只做純方形，會蓋不到 y=-192 的平台，不能把平台問題誤認為方形放不下。

| 檔案（iceworld/） | 方形邊長 | 圓數 / 格子 | 方形及平台覆蓋 | 最大外溢 m | 圓聯集外框 xmin,ymin,xmax,ymax（m） |
|---|---:|---|---:|---:|---|
| tcs_area_lot110.txt | 220 m | 64；方形 7×7、平台 5×3 | 100% | ≤10.803003 | -116.510714, -210.503000, 116.510714, 116.510714 |
| tcs_area_lot200.txt | 400 m | 64；方形 7×7、平台 3×5 | 100% | ≤11.836575 | -211.836575, -218.761003, 211.836575, 211.836575 |
| tcs_area_lot300.txt | 600 m | 64；8×8 | 100% | 15.535000 | -315.535000, -315.535000, 315.535000, 315.535000 |
| tcs_area_lot450.txt | 900 m | 64；8×8 | 100% | 23.301003 | -473.301003, -473.301003, 473.301003, 473.301003 |

- 外溢是離要求形狀的最大歐氏距離。單一方形是精確值；方形加平台列的是各自矩形外溢的最大值，作為聯集的保守上界。
- 若只以主方形為準，不把保留平台算入目標，220 m 檔最大外溢約 100.503000 m，400 m 檔約 18.761003 m。這是既有平台向南伸出，不是主方形覆蓋不足。
- 900 m 的主方形半寬 450 m，對約 830 m 地圖每側留 35 m，符合「最遠內容 +34 m」的起點。這不是遊戲已放得下的證明。

重產全部檔案：

```powershell
110,200,300,450 | ForEach-Object {
    python -I iceworld/scripts/make_tcs_area.py --half $_ --platform -101 -207 21 -90 --output "iceworld/tcs_area_lot$_.txt"
}
python -I iceworld/scripts/test_make_tcs_area.py
```

自訂偏移與平台，例如：

```text
python -I iceworld/scripts/make_tcs_area.py --half 450 --center 20 -30 --platform -101 -207 21 -90 --output iceworld/build/tcs_area_custom.txt
```

### 安裝（2026-12-06 18:48 已裝好）

- **已安裝 1.3.2**：在 Claude 這邊執行腳本。第一次執行時，Windows PowerShell 5.1 把沒有 BOM 的 UTF-8 manifest 當成 ANSI 讀，中文亂碼，ConvertFrom-Json 失敗。這一步在任何複製之前就停了，沒有改到東西。腳本的兩處 Get-Content 加上 -Encoding UTF8 之後重跑成功。HellForge CLI 建出 179 KB 的 DLL（temp/mod-builds/local.darkfluid-port/27bf962088f715f9），裡面有 1.3.2 的日誌字串。tcs_area.txt 仍是 dust2 的 35 個圓，四份 lot 檔放在旁邊，還沒換上。
- 腳本：iceworld/scripts/install_tcs_area_132.ps1。
- 腳本在備份、寫入與 CLI 建置前都檢查遊戲已關閉。有程序或查詢失敗就停止，不終止遊戲。
- 只複製專案 src、1.3.2 manifest、四份 inactive 佔地檔到指定 local.darkfluid-port。保留 tcs_area.txt，複製前後與建置後檢查雜湊。
- 若 1.3.1 備份尚不存在才建立。已是其他版本就拒絕冒充 1.3.1 備份。
- 本機 CLI 在單獨的專案路徑建置時回報「The mod SDK was not found above ...」，不是 C 編譯失敗；把既有 SDK/工具複製到工作區建置根目錄後，CLI 已建置成功。
- 在有安裝目錄寫入權限的 PowerShell 執行：powershell -NoProfile -File iceworld/scripts/install_tcs_area_132.ps1。
- 安裝腳本最後使用：F:/Game/A/HD2/HellForgev5/app/cli/HellForge.Cli.exe build-mod --mod F:/Game/A/HD2/HellForgev5/mods/local.darkfluid-port。

### 量測欄位：已靜態核對與候選

- 本機沒有拆分後的 difficulty_maps.c / internals-difficulty.md。改查同構建的離線 game-25480438.bin，以及本機 HellForge 原始碼快照 work/hellforge_upstream_20261025/native/mod-loader/difficulty.c、docs/internals.md。沒有抓遠端檔案。
- **已靜態核對，不等於本版已實機驗證：**
  - pass+0x18 是 lg。pass+0x58 指向 generator。F285B0、F7CC0E/F7CC12 都有直接讀寫證據。
  - gen+0x19B0EA 是失敗旗標，u8。Spread 前後都讀；255 表示未知，不當作成功。
  - lg+0xF954 是 u32 重試次數。F285B4 直接 inc。
  - lg+0xF958 是 u64「第一次失敗流程名稱」指標，**不是另一個計數器**。F285CC 寫入 entry+0x1988 的值。只記錄指標，不解參考它。
  - lg+0xF9 是難度 u8。lg+0xF950 是預覽標記 u8（HellForge 診斷的用法）。
  - [lg+0x2DE0]+0x1D 是 HellForge 診斷讀取的 generator map_type u8。記原始值；尚未把各值與所有地圖類別逐一實測對照，不直接等同登記項目 +0x190 的類型值。
  - lg+0x2D70 / +0x2D74：可玩 / 邊界半徑，乘 1024 才是公尺。
  - lg+0x2D78 / +0x2D7C：fade / disk，乘 1024 才是公尺。不是可玩半徑。
  - lg+0x2D80：scale；+0x2D84 / +0x2D88：產生矩形的 low / high；+0x2D8C：disk+1 公尺，不是可玩半徑。
  - 原始 8 個 u32 都輸出十六進位，避免浮點語義錯判。依本機 HellForge 公式，標準 2x 候選預期：playable 約 778.24、border 952.24、fade 1009.24、disk 1022、disk_plus_1 1023 m。以當場讀值為準，不把公式硬套到所有地圖。
- **擺放記錄已追到，但世界姿態仍是候選：**
  - Spread rcx+0x98 是 location 陣列，[rcx+0xD8] 是數量，stride 0x108。F7C34F、F7C3D8、F7C5E1 有證據。不硬編碼 HellForge 會搬動的 block 陣列位移。
  - location+0x98 是 placement；placement+0x90 是 LocationStampInfo，item+0x08 是鍵。只篩選 TCS-A 465af3d39ab42964、TCS-B 004f0e2fc6bcdb32。
  - placement+0x00/+0x04 是 Spread 寫入的 XY；+0x08 傳給形狀計算當角度。記錄原值、float32 bits、記錄索引與指標。
  - **候選，未實機核實：** XY 的世界單位/軸向、減 (1024,1024) 作中心平移、角度弧度/正負/零向、後續流程是否再改姿態。所有換算行都標 CANDIDATE，沒有輸出 PASS/FAIL。
  - 沒新增位置掛鉤。只在既有 Spread hook 回來後讀結果。失敗或不可讀就記 unavailable，不把殘留記錄當成有效擺放。
  - corner_excess = 四個轉換後角點最遠距離 − 當場可玩半徑。每個宣告方形/平台與整體 circle_aabb 各一行。
  - footprint_excess = 各圓轉換後「圓心距離 + r」最大值 − 可玩半徑。≤0 才代表整個圓聯集在圓形可玩區內，前提仍是候選姿態正確。
  - circle_aabb 包含空白角落，可能比實際聯集更嚴。lot/platform 看要求的地塊；footprint_excess 看圓聯集。這些值都不證明地形已整平或撤離可操作。

### 當場日誌與逐級驗收

- 每次換檔必須完整關閉遊戲，再把指定檔案複製成 local.darkfluid-port/tcs_area.txt，重新啟動。只回艦不會重讀；不可產生途中改記憶體。
- 兩個 TCS 站都套用同一份佔地。所有玩家要用同版本、同一份檔案；本輪先房主測。
- 選 11 級野外關閉 TCS，使用既有 dust2 pack。不要換任務目標或任務組來讓大地塊硬過。
- 每級建議 3～5 個種子。記下 session id、檔名、重試次數、兩站結果；先過一級再換下一級。
- 日誌：F:/Game/A/HD2/HellForgev5/logs/sessions/<id>/game/mod-local.darkfluid-port.log。
- 尋找下列固定前綴（省略處為當場數值）：

```text
1.3.2 (read-only TCS lot measurements:
tcs area active: file=tcs_area.txt source=tcs_area_lot110.txt circles=64 extent xmin/ymin/xmax/ymax=(...) declared_rects=2
shape: Deactivate TCS site A (271dd): 64 circles
shape: Deactivate TCS site B (e3319): 64 circles
tcs measure gen=... spread=...: ... difficulty=11 map_type=... preview=0 ... retry=...->... failed=0->0 ...
tcs radii gen=...: lg+2D70..2D8C raw=...
tcs radii gen=...: readable=1 playable=778.240 border=952.240 ...
tcs pose gen=... key=... ... raw_xy_angle=(...) bits=... CANDIDATE
tcs world gen=... key=...: candidate_xy=(...) distance=... CANDIDATE
tcs fit gen=... key=... bounds=lot: ... corner_excess=... m CANDIDATE
tcs fit gen=... key=... bounds=platform: ... corner_excess=... m CANDIDATE
tcs fit gen=... key=...: footprint_excess=... m CANDIDATE
tcs positions gen=...: matched=... ... NOT final generation/terrain/extraction success
tcs retry gen=... ... retry=...->... failed=...->1 ... (generation NOT accepted)
```

- tcs measure 每個 generation/level/retry 組合一筆，不受舊 spread pass「前 40 次、之後每 25 次」的取樣限制。
- tcs retry 記其他流程發出的重試要求，包含 Spread 之後失敗的流程。它和下一代的 retry 值一起用來辨認持續重生。
- read_mask 前後各一個。bit 1=level、2=generator、4=difficulty、8=map_type、16=radii、32=retry、64=first_failure_ptr、128=failed、256=preview；全可讀為 0x1ff。缺 bit、255、unavailable 或 matched=0 都是未知，不算通過。
- preview=1 是預覽，不是已進入任務。只看失敗旗標 0->0 也不能宣稱整張地圖成功。

| 次序 | 換成 tcs_area.txt 的來源 | 本級通過條件 | 本級失敗或保留 |
|---|---|---|---|
| 1：220 m | tcs_area_lot110.txt | 11 級野外可進入；兩站主方形與既有平台在可玩區；方形與平台下地形整平；既有撤離可用 | 持續重生、平台被地形埋住、地塊越界、撤離不可用 |
| 2：400 m | tcs_area_lot200.txt | 同上，改驗半寬 200 m，平台延伸也要驗 | 不因 220 m 已過就省略兩站或不同種子 |
| 3：600 m | tcs_area_lot300.txt | 同上，改驗半寬 300 m；平台已在方形內 | 單站成功不代表另一站或其他印模未被擋掉 |
| 4：900 m | tcs_area_lot450.txt | 同上，改驗半寬 450 m；量測上海約 830 m + 邊緣餘裕的地塊可行性 | 放不下就回退 600 m，保留失敗 session，不改 +0xD8 或任務組 |

- 持續 failed=0->1、tcs retry 上升且始終無法進入，是產生失敗。單次重試後成功進入，記次數，不直接當成無限重生。
- 姿態核實後，兩站 lot/platform 的 corner_excess ≤0 才是角點在可玩半徑內；footprint_excess ≤0 是較完整的整個佔地檢查。
- 姿態未核實前，負值只能作候選線索。必須遊戲內量兩站相對地圖中心的位置/朝向和邊界，不能只憑候選負值宣稱通過；正值也先排除座標假設錯誤。
- 地形整平與撤離可用目前沒有可靜態確認的完成欄位。本輪不新增未驗證掛鉤；必須實機目視與實際撤離操作，跟對應 session 日誌一起記錄。撤離原有遊戲日誌只能作輔助，沒有新行就不代表不可用。
- 回退：關遊戲，把原本 tcs_area_dust2.txt 複製回 tcs_area.txt。不要在本輪刪除或切換其他 mod。

### 實測結果（2026-12-06）

- **220 m（session c0cad807）**：1.3.2 有載入，`source=tcs_area_lot110.txt circles=64`。11 級野外第一次就產生成功（retry 0->0、failed 0->0），可玩半徑 778.24 m。整平範圍跟 dust2 吻合（220 m 本來就跟 dust2 差不多大）。
- **900 m（session aee53a6e）：成功。**
  - `source=tcs_area_lot450.txt`，難度 11，第一次就產生成功，沒有任何重生。
  - TCS 印模 raw (1024,1024) = 世界中心。地塊四角最遠 636.4 m，可玩半徑 778.24 m，還有 141.8 m 餘裕。
  - 使用者截圖：戰況板上印模在地圖正中央；站在 dust2 邊緣看出去，整平的平地一直延伸到地平線附近，POI「特殊地點」在 446 m 外，第二目標「徹底摧毀變異巢穴」也正常出現。
  - 撤離點是印模自帶的（平台上），不受佔地放大影響。
- 同一個 session 每次都會先產生兩張別的地圖：map_type 2 / 661.5 m / scale 1.7，以及 map_type 0 / 223.7 m（matched=0），之後才是任務本身。推測是預覽或星球資料，跟 TCS 無關。
- 結論：11 級野外 TCS 任務的印模固定放在地圖中心（兩個種子都是），900 m 見方的地塊放得下。上海（約 830 m）可以走這條路線，不需要 Complex Operations。
- 還沒驗證：多個種子都在中心（目前 2 次）、撤離實際操作、怪物在大平地的生成和尋路。

## GMod 上海之圍（gm_bf4shanghai，2026-12-06）

### 範圍與交付

- 來源是本機 Workshop 3814870430 的 `gmpublisher.gma`。原地圖 wsxfk1918；重新上傳 Nanawoakari。Battlefield 4 素材 © EA/DICE。**僅供私人測試，禁止再散布或上傳。**
- 不下載、不寫入 F 槽、不安裝、不執行遊戲。Claude 接手驗收與安裝。沒有更換既有地圖輸出，也沒有改 +0xD8、目標結構或任務組。
- 前段新增 `scripts/gmod_source.py`、`gmod_glb.py`、`gmod_shanghai.py`。後段沿用 `remake.py`、`build_tcs_iceworld.py`、`cms.py`、`package.py`。上海專用分支不改舊地圖材質對應。
- 資產只放在忽略目錄 `extracted_shanghai/`、`build/`、`dist/`。程式與文件不含原始資產。`iceworld/.gitignore` 已列出這些目錄。
- 交付 `dist/Shanghai-v1.zip`。只有 `zz.shanghai-tcs` 的六個資源檔、獨立佔地檔、驗證 JSON、130 筆門／按鈕 TSV、安裝說明。**不附其他版本的 darkfluid-port，也不附 host-ops。**

### 前段格式與重跑

- GMA v3：2950 個檔案。串流抽取並核對各檔 CRC32；完成清單可續跑。拒絕絕對路徑和跳出目錄的路徑。原 GMA 不變，抽出的內容從不執行。
- VPK v1/v2：讀 preload、內嵌資料與分段 archive，核對 CRC。只讀取 GMod／Source 基礎內容，不解開到遊戲資料夾。
- BSP v20：頂點、邊、有號 surfedge、面、平面、texinfo／texdata、brush／brushside、model／entity、node／leaf、displacement、sprp game lump、pakfile ZIP。支援 lump LZMA。此圖 2862 實體、1049 brush models、8056 brushes、5425 static props、161 displacements。
- 道具：MDL／VVD／VTX 的 LOD0、body parts、bodygroups、skin 材質；PHY 的 VPHY／IVPS convex ledge tree。此 GMA 的 MDL 44／48／49 分別 2／213／225 個。使用靜態生成位姿，不搬骨架動畫與遊戲邏輯。
- VTF：最大 mip；按 7.x header 與 resource offset 取資料。支援 DXT1／3／5、BGRA8888、BGR888、RGBA8888、I8／IA88 等。原包 530 張：DXT5 316、DXT1 191、BGRA8888 22、BGR888 1；版本 7.0／7.1／7.2／7.4／7.5。
- VMT：KeyValues、patch include／replace／insert、basetexture、bumpmap／normalmap、translucent／alphatest、surfaceprop。WorldVertexTransition 按 displacement vertex alpha 烘兩張基底，44 塊；不是把第二層直接丟掉。
- 查找順序：BSP pakfile → GMA → GMod／Source loose files → 8 個已掛載 VPK。成功來源記在 `report.json`；負查找清單包含候選路徑，不等於全部是實際缺件。
- 中間格式與 Source2Viewer 相同：外觀 `glb/maps/gm_bf4shanghai/world.glb`，碰撞 `physglb/maps/gm_bf4shanghai/world_physics_physics.glb`。軸向 Source `(x,y,z)` → glTF `(x,z,-y)*0.0254`，後段再轉 HD2 `(x,-z,y)`。索引拆成 u16；Source 順時針面轉成 glTF 正確朝向。
- PNG 與模型 prototype 重用。轉換記錄程式／BSP／door_skip 指紋。`gmod_cache.py` 只替上海快取 CMS 產物，包含內容雜湊與損壞檢查。中斷後不必重做已完成的貼圖與碰撞壓縮。
- 本圖特例：brushside 的 dispinfo 全為 0，不能把它當成「有 displacement」而刪光 brush。disptri tag 有 0／2／6，不能只收 tag & 1。face plane 已定向，不能再用 side 反一次法線。

在 `iceworld/` 執行；只用 Python 標準庫、numpy、Pillow、lz4：

```text
python -I scripts/gmod_shanghai.py extract
python -I scripts/gmod_shanghai.py survey
python -I scripts/gmod_shanghai.py convert
python -I scripts/make_tcs_area.py --half 450 --center 0 -43 --output tcs_area_shanghai.txt
python -I scripts/test_gmod_source.py
python -I scripts/build_tcs_iceworld.py shanghai
python -I scripts/verify_shanghai.py
python -I scripts/package.py shanghai Shanghai-v1
```

### 比例證據

- 基礎模型 `props_c17/oildrum001`：VVD 高 45.000001 units，PHY 原始高度 1.143000033 m。相除得到 **0.025400000175 m/unit**；不是由可疑的世界外框猜比例。
- Frosty 原始 BF4 塔身，取高於 30 m 的主體：71.6578 × 69.1592 m，最高點離大廳 224.3351 m。完整 OBJ 的底座／附樓比塔身寬，不能拿完整 bbox 當塔寬。
- GMod C 塔最高 8669 units，主街 192 units；相差 **215.3158 m**。比 BF4 原塔約矮 4%，符合重新搭建的地圖，不強行改全圖比例。
- 實際電梯門高 110 units = **2.794 m**，轎廂約 156 units = 3.9624 m。這張圖的門本來偏大，不能硬套一般 2.0–2.4 m 的門高反推縮放。

### 排除與碰撞

- sky_camera：leaf 7898、area 2、scale 16。以 leaf／brush 關係識別天空 area 2／4，再用空白帶 `z < -2000 units` 排除縮小場景；不把天空乘 16 搬回來。
- 排除天空面 **2708**、天空 brush **153**、天空 prop **122**、天空 displacement **7**。另外排除工具面 **1424**、clip brush **204**、非實心 brush **23**、工具／體積實體 **12**。
- 工具材質含 nodraw、skip、hint、trigger、clip、playerclip、npcclip、invisible、areaportal、occluder、toolsblocklight、skybox。player／monsterclip 不做碰撞，不補空氣牆。
- 世界碰撞只收 CONTENTS_SOLID／WINDOW／GRATE 的實心 brush 面。可玩世界 bbox 為 units `(-16376,-15239,-512)..(15458,11565,8669)`。外側封圖筆刷有 **58** 個面裁切，其中 **15** 個裁空；不產生封口面或新邊界牆。
- brush exact triangles **62178**；保留 displacement **154** 塊、**19712** 面；prop collision **2254189** 面。原始合計 **2336079** 面，後段去掉 **8091** 個退化面，最後 **2327988** 面。
- prop 原型依 PHY convex solids、放置位置／角度／縮放寫入。**32 種模型、898 個實例**沒有 PHY，才改用可見三角網格；完整清單在驗證 JSON。沒有方塊近似。
- **183 個 func_breakable_surf** 只畫玻璃、不做碰撞。**7 個 never-solid func_brush** 不做碰撞。原始 non-solid props **298** 個只畫外觀。
- 水 **866 個可見 brush faces**、**3 個非天空 water brushes**；只畫表面，不做碰撞。水面 Source z=-118 units，印模 z=10.2076 m，離河床約 10.0076 m；沒有游泳／溺水或折射。
- 不搬 127 盞 light、126 盞 light_spot。戶外只靠 HD2 太陽，室內可能偏暗。

| 前段碰撞群組 | 來源 surfaceprop 例 | HD2 物理材質 | 最終面數 | CMS shapes |
|---|---|---|---:|---:|
| physics_concrete | concrete、model、porcelain、未細分表面 | concrete | 820876 | 64 |
| physics_gravel | dirt、sand、grass、mud | gravel | 1005838 | 64 |
| physics_metal | metal、chainlink、grate | metal | 341359 | 32 |
| physics_stone | rock、brick、tile、glass | stone | 104512 | 8 |
| physics_wood | wood | wood | 55403 | 4 |

- 五組實際輸出的材質 hash 都由解碼核對，不是只改群組名稱。上海專用對應避免 gravel／stone 被既有字串規則降回 concrete。沒有使用 HD2 default。

### 門、按鈕與靜態位姿

- **98 門、32 按鈕**逐筆列在 `extracted_shanghai/doors_buttons.tsv`；ZIP 內為 `門與按鈕.tsv`。欄位含 Hammer ID、名稱、Source 原點、生成原點、印模公尺座標、spawnpos、parent、推測用途與 skip。
- 預設 `MAPS["shanghai"]["door_skip"] = set()`。沒有為平台開門，沒有刻意跳過門。要跳過時填 Hammer ID 或 targetname，再轉換／重建。
- **55 門原始開啟、43 門關閉**。保留移動方向、lip 距離、父物件帶來的生成位姿；沒有按鈕事件或升降功能。func_breakable 也不會被打碎。
- 位置指實體原點／樞軸，不一定是門面中心。E 棟上門的樞軸可達印模 z≈335 m，但局部網格帶負偏移，實際門面約 z=150.8–153.6 m；不能用樞軸誤判多出一座高塔。

| 推測控制區域 | 門 | 按鈕 | 名稱／定位方式 |
|---|---:|---:|---|
| B 棟電梯 | 7 | 3 | b_elevator_1；轎廂原點約印模 (161.26,-137.06,19.86) m |
| C 塔六組電梯 | 58 | 20 | c_elevator_1..6；含 5／6 的第二上層呼叫鈕，區域 x=-11.05..33.43、y=-206.93..-159.13 m |
| D 棟電梯 | 9 | 3 | d_ele／d_elevator_1，區域 x=-148.74..-145.33、y=-211.51..-207.31 m |
| E 棟電梯 | 9 | 3 | e_ele／e_elevator_1，區域 x=-159.52..-156.10、y=-116.00..-111.81 m |
| 建築入口／欄門等 | 13 | 3 | 含 c_bldautodr 與三個未命名按鈕；完整位置見 TSV |
| 交通阻擋桿 | 2 | 0 | c_trafficpole，約 (138.10,-239.24,17.50)、(-112.58,-239.25,17.50) m |

### 貼地、平台與佔地

- 座標框架（公尺）為 `cx=-11.658279419, cy=-46.659780474, z0=-13.2048`。Source ×0.0254 後減去此框架；可玩世界置中，不把 3D 天空算進中心。
- 主街 Source z=192 units = 4.8768 m；最低可走河床 z=-512 units = -13.0048 m。**lift=17.8816**，配後段 0.2 m 安全高度，河床在印模 z=0.2 m，主街與平台在 **18.0816 m**。
- 最低乾地約 -216 units，現在在 z=7.7184 m。若忽略河床，lift 可改 10.3632，主街降到 10.5632 m，但河床會埋進地形 7.3184 m；本版不採用。植物根／PHY 最低點 z=-1.8683 m，不把根部當可走地面。
- 平台 **92 × 84 m**：x=-46.0003..45.9997，y=-429.4571..-345.4571，z=18.0816。`platform_x=-11.6586` 是來源公尺，`platform_rise=0`、`platform_overlap=-2`。在南緣外隔 2 m；不加坡道，靠重新部署。
- 平台採本圖 `battlefield/4/mp_shanghai/street/street_cobblestone`，新增在 `PLATFORM_MATERIALS` 尾端。電池列中心約 (0,-360.4571,18.0816)，蟲卵 (-26.0003,-385.4571,18.0816)，撤離點 (7.9997,-401.4571,18.0816)。沿用原有目標結構。
- 外觀水平範圍 x=±404.2921、y=-343.4571..340.4362，約 **808.584 × 683.893 m**。加平台及 35 m 餘裕，至少需要 x=±439.2921、y=-464.4571..375.4362。
- `tcs_area_shanghai.txt`：**900 × 900 m**，中心 **(0,-43)**，範圍 x=±450、y=-493..407；64 圓，半徑 **79.551003 m**。未偏移的 900 m 正方形會少南側餘裕 14.4571 m，所以只移動佔地中心，不移地圖。
- 64 圓按 float32 逐格角點核對，完整覆蓋。正方形最遠角 **667.4946 m**，整個圓聯集最遠 **667.5898 m**，均小於可玩半徑 **778.24 m**；圓聯集仍有 **110.6502 m** 餘裕。半徑均小於 400 m。
- 今天既有 900 m 置中佔地已實測成功、印模在世界 (1024,1024)。**上海內容及 (0,-43) 的新佔地偏移只做離線幾何檢查，還沒進遊戲。**

### 外觀、貼圖與建置數字

- 外觀 **5127220 面、5983922 個放置後頂點、7540 個節點**。493 材質槽含 44 組 WVT 烘焙；同一貼圖可重用。拆成 **9 個 visual units**。

| visual part | 頂點 | 材質 | GPU bytes |
|---|---:|---:|---:|
| 0 | 31690 | 64 | 1551664 |
| 1 | 586505 | 64 | 28904512 |
| 2 | 1147146 | 64 | 57136560 |
| 3 | 35125 | 64 | 1696448 |
| 4 | 1099706 | 64 | 54648048 |
| 5 | 1198928 | 31 | 59334912 |
| 6 | 597966 | 64 | 29386768 |
| 7 | 1048191 | 64 | 49985952 |
| 8 | 238665 | 12 | 11411136 |

- 每個 visual unit ≤120 萬頂點、≤64 材質。visual GPU 合計 **294056000 bytes**。全包 GPU（含貼圖）**772511104 bytes = 0.719457 GiB**，低於約 2.5 GB 預算。六個建置檔合計 **955144436 bytes = 910.897 MiB**。
- 碰撞 **172 shapes、58 units**，每 shape ≤20000 面，每 unit ≤3 actors。後段最後輸出 **`read back OK: 1396+1 resources`**。
- 使用並解碼 **450 張不同 VTF**：顏色 364、法線 86；**107 張縮小**。顏色最大 1024、法線最大 512，完整 mip。另烘 44 組 displacement 混合圖。
- 沒有缺少正在使用的 VMT／顏色貼圖。唯一法線缺件是 `battlefield/4/mp_shanghai/cranes/t_crane_02_d` 的 `$bumpmap` 值為 DEL (0x7F)，已用平法線替代。
- 唯一缺模型為 `models/props_blackmesa/light_lowprofile01.mdl` 缺 VVD，**259 個實例**不畫也不碰撞。已找過 pakfile、GMA、loose GMod／Source、8 個 VPK；不下載替件。
- VPK 清單：garrysmod 的 fallbacks、garrysmod；sourceengine 的 content_cstrike、content_hl2、hl2_misc、hl2_sound_misc、hl2_sound_vo_english、hl2_textures。完整路徑與查找結果在驗證 JSON／report.json。
- `cranes/crane_small.mdl` 原配 PHY checksum 2150284445，MDL checksum 3998749509 不同。保留原包 PHY，沒有偷偷改成外觀或方塊；需實機看起重機碰撞是否吻合。
- 23 個 MASK 材質走透明裁切；**17 個 BLEND 材質只作不透明近似**。水面、玻璃、貼花可能不如 Source。Shader proxy、envmap、光照貼圖與動畫未重現。
- 缺 PHY 的 898 個道具含灌木與紙屑；可見三角形回退會保留卡片的碰撞範圍，透明部分不會自動挖碰撞洞。這部分要實機檢查阻擋，不宣稱已解決。

### 離線驗收與待測

- `scripts/test_gmod_source.py`：**21 項測試通過**。涵蓋 GMA CRC／安全路徑／續跑、VPK v1/v2、VTF header／mip／DXT、KV、座標／u16、brush／displacement、PHY、碰撞快取與材質分流。
- `verify_shanghai.py` 透過 `cms_decode.py` 解回實際輸出 **172** 個 CMS。五組面數、包圍盒、材質 hash 都與 GLB 來源核對；按退化面差額記帳。
- 每 shape 抽 96 個三角形，合計核對 **49536 個頂點**，允許面／頂點重排；最大頂點誤差 **0.002582 m**，低於 0.008 m 容差。逐組來源／解碼 bbox、每個 unit 預算、六檔 SHA256 記在 `build/shanghai_verification.json`。
- 已完成建置、回讀、封裝。沒有安裝或實機測試；不把舊地圖／既有 900 m 成功當成上海通過。
- Claude 安裝時沿用 `local.darkfluid-port 1.3.2`，先備份該資料夾的 `tcs_area.txt`，再以本包佔地檔覆蓋。啟用 skyeshade.hell-forge、local.darkfluid-port、local.host-ops-test、zz.shanghai-tcs；關其他 TCS 包及 zz.darkfluid-resources。11 級野外，F11 任務組 6 → #92。
- 實機核對：第一次生成、900 m 地形整平、街道／河床／隧道／樓梯／屋頂、起重機與灌木碰撞、補給球與降落艙、門生成位姿、三座電池／一顆蟲卵／撤離、多人大廳與中途加入同步。原電梯不會動；回平台要重新部署。
