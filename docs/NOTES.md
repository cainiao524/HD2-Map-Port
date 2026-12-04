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
