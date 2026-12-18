---
name: hd2-map-port
description: Port a map from another game (CS2 / Source 2 so far; GMod and s&box next) into HELLDIVERS 2 as the Deactivate TCS (#92) stamp, or, for maps bigger than that lot, as the Illuminate city Take Down Overship (#148) cannon stamp with an enlarged lot, with the original look, exact triangle-mesh Havok collision, and the objectives and extraction on a platform outside the map. Use when the user wants to bring an external map into HD2, add a map to this pipeline, fix a ported map (collision, crashes, textures, colours, lighting, stratagems, objectives, extraction, city buildings or trees intruding), or package a map release.
---

# HD2 地圖移植

把外部遊戲的地圖原樣放進 HELLDIVERS 2（構建 25480438、HellForge 0.5），取代「關閉 TCS」任務（#92）的印模內容。已完成三張 CS2 地圖：fy_iceworld remake、舊版 fy_iceworld、de_dust2，實測外觀、碰撞、任務、撤離都正常。目標是「在移植地圖上做什麼都跟原生地圖一樣正常」：戰備球、降落艙、敵人尋路、射擊都要能用。

比較大的地圖（de_mirage 150 × 152 m）放進光能族城市「擊落母艦」（#148）的大炮印模，再用 code mod 把印模登記的地塊放大到 220 × 220 m。2026-12-05 實測成功：城市建築和外圍興趣點的樹都讓開，任務照常產生。見下方「城市印模」。

先讀 `docs/PORTING.md`（摘要）。查格式或過去的測試結果時讀 `docs/NOTES.md`。

## 規則

- **回覆一律用繁體中文**；程式碼註解可以用英文。
- **轉出的地圖和遊戲原檔不進 git**：
  - 轉出的地圖屬原作者（Valve、創意工坊作者）。
  - 遊戲原檔包括 `samples/` 的範本、stamp 設定和 `.patch_*`。
  - `.gitignore` 已排除 `extracted*/`、`build/`、`dist/`、`samples/*`、`reference/`。
- **不放空氣牆**：CS 的 playerclip、grenadeclip、sky 不搬。
- **地圖本身不改**：不為了連接平台而加坡道或開門，玩家靠重新部署進出地圖。
- **遊戲的太陽照戶外**：不搬 CS2 的太陽和烘焙光照，室內才補遊戲原生的燈。
- **降落艙能在地圖上自由移動是好的**，要保留。
- **遊戲執行時不能覆蓋 mods 裡的檔案**：用背景迴圈等 `helldivers2.exe` 結束再複製。
- **除非使用者要求，不 commit、不 push。**

## 環境

- Python 3，需要 numpy、Pillow 和 lz4。Pillow 要新到能存 BC3 的 DDS，貼圖壓縮直接用它。
- Source2Viewer CLI 21.2 放在 `tools/source2viewer-21.2/`。
- 環境變數（預設是原作者機器上的路徑）：
  - `HD2_GAME_DATA`：遊戲 data 資料夾。
  - `HD2_DARKFLUID_RESOURCES`：暗流體移植的 `zz.darkfluid-resources`，TCS 印模的 bundle 從這裡取。
  - `HD2_DARKFLUID_PORT_DIR`：`local.darkfluid-port` mod 資料夾（打包時附進 TCS 地圖包）。
  - `HD2_HOST_OPS_ZIP`：房主用的 host-ops-test zip。
  - `HD2_GMOD_GMA`、`HD2_GMOD_DIR`：GMod 地圖的 GMA 檔和 GMod 安裝資料夾（`gmod_shanghai.py`、`verify_shanghai.py`）。
- 範本：`python -I scripts/fetch_samples.py`，從遊戲資料取出到 `samples/`。
- 靶場 mod 1.2.9 的 data 放在 `reference/firing-range-1.2.9/data`，材質和貼圖標頭從這裡仿製。

## 流程

1. **匯出**（Source 2 地圖）：
   - 外觀：`Source2Viewer-CLI -i <map>.vpk -f maps/<map>/world.vwrld_c --game steam:730/game/csgo --gltf_export_format glb --gltf_export_materials -o extracted_<名稱>/glb`
   - 燈的實體：`-f maps/<map>/entities/ -d -o extracted_<名稱>/ents`（反編譯成 `default_ents.vents`）。
   - 碰撞：`-f maps/<map>/world_physics.vmdl_c`，輸出到 `extracted_<名稱>/physglb`。
   - 創意工坊的多檔 vpk 要先解開，再重新打成單一 vpk。Source2Viewer 只有從單一 vpk 匯出時才找得到 worldnodes。
   - 單位已是公尺。軸向 glTF (x, y, z) → HD2 (x, −z, y)。
2. **設定**：在 `scripts/remake.py` 的 `MAPS` 加一筆。
   - 必填：`root`、`map`、`name`、`tag`、`skip`（不搬的碰撞網格）、`skip_visual`。
   - 選填：
     - `skip_blend`：不畫所有 BLEND 材質。
     - `lift`：讓最低的可走地面落在印模地面上（預設 0）。舊版 fy_iceworld 0、remake 2.1、dust2 4.5。
     - `tex_max`、`nrm_max`：顏色和法線貼圖的大小上限。
     - `platform_x`：平台中心 x。
     - `platform_rise`：平台頂比地圖主地面高多少。
     - `platform_overlap`：平台伸進地圖南緣多少。
     - `cutout`：MASK 材質用遊戲的樹葉材質畫成透明裁切（鐵絲網、鐵窗、植物）。
     - `tint`：把 glTF 的 baseColorFactor（CS2 材質色調）烘進顏色貼圖。
     - `lights`：放室內燈和補光（`scripts/lights.py`，需要 `extracted_<名稱>/ents/` 的實體資料）。
     - `metal`：**不要設**（保持預設 False）。見「設計重點」的材質金屬度。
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
   - TCS 印模要靠一個 code mod 載入：`local.darkfluid-port`，或從它抽出、在這個庫公開的 `mods/stamp-loader`（`local.stamp-loader`，見它的 README）。兩個只能開一個。stamp-loader 2.0.0 還沒實機驗證，驗證前照舊用 darkfluid-port。
   - 房主按 F11 開 host-ops-test，選蟲族星球、任務組 6，自定義任務選 #92。
   - 測試清單：
     - 能進任務、外觀和貼圖正常，顏色對（布料、油漆），鐵絲網透明。
     - 室內不全黑，戶外跟著遊戲的太陽。
     - 補給戰備球在地面黏得住；軌道和飛鷹能用。
     - 降落艙能落在地圖上。
     - 玩家擋得住、門和樓梯走得過。
     - 3 座電池艙和 1 顆蟲卵能完成。
     - 撤離點出現，能撤離。
     - 地圖四周地形平整，外圍的樹、坡沒有伸進地圖。
6. **放大 TCS 印模佔地**（地圖比約 140 m 大時；dust2 2026-12-05 實測地形整平）：
   - TCS 的佔地是一組圓，`local.darkfluid-port` 在載入時用 2024 年的圓建立（TCS-A 10 個、TCS-B 8 個）。
   - `local.darkfluid-port` 1.3.1 起，mod 資料夾有 `tcs_area.txt`（每行 `circle x y r`，印模座標，公尺）時兩個 TCS 印模都改用這些圓；刪掉檔案恢復原狀。日誌有「tcs area: N circles」。
   - 圓要蓋住地圖、平台和外圍 15 m 左右。dust2 的範例是 `docs/tcs_area_dust2.txt`（35 個 40 m 圓，圓心限制在目標範圍內，用貪婪法選）。
   - 不要改地點項目的半徑（+0xD8），改大會讓 SpreadLocations 失敗、地圖一直重新產生。
   - 連線時所有玩家要用同一份 mod 和 `tcs_area.txt`。
   - 原始碼：這個庫的 `mods/stamp-loader/src/stamp_loader.c`（`ReadConfig`、`MakeShape`、`AddStamp`），從 darkfluid-port 1.3.2 抽出、改成設定檔驅動。用 stamp-loader 時，`tcs_area.txt` 放在它的資料夾（預設 `stamps.txt` 會讀），或在 `stamps.d\` 放一份設定用 `circles_file` 指定。

## 城市印模（大地圖）

TCS 印模也可以用 `tcs_area.txt` 放大（上面第 6 步）。城市印模是另一條路：光能族城市任務 #148 TAKE DOWN OVERSHIP 的大炮印模。詳細格式見 `docs/NOTES.md`「城市印模」。

1. **設定**：`remake.MAPS` 那一筆加 `stamp="city"` 和 `cannon_at=(x, y)`。
   - `cannon_at` 是大炮組在印模座標的落點，選地圖外圍一塊平地（mirage 用東南角界外的院子 (59, −50)）。
   - `lift` 一樣取「最低的可走地面落在地面上」。
2. **建置**：`python -I scripts/build_city_stamp.py <名稱>`，產出在 `build/city-<名稱>`，最後一行要是 `read back OK`。
   - 改兩個城市大炮印模：`c7ce516136b0e10f`（bundle `f3a97a38f6fa1fc4`）和 `5a54edf794bde5ed`（bundle `afa33110dba14c29`）。城市任務從中抽一個。
   - 擺放不增、不刪、不重排，所以 S0 編號有效，不改共用的 `9ba626afa44a3aa3`（印模設定）。這個包可以跟 TCS 地圖包同時啟用。
   - 我們的 unit 蓋掉 default 圖層裡沒有 S0 紀錄、沒有連結的擺放；大炮、鎖、曲柄、控制台、標記（S0 種類 1、4、13）整組平移；其餘沉到地下 1000 m，實體池清空。
3. **打包**：`python -I scripts/package.py <名稱> <發佈名>`。城市地圖的包不需要 `local.darkfluid-port`。
4. **地塊 mod**：`mods/city-stamp-lot/`（code mod `local.city-stamp-lot`，HellForge SDK 20）。
   - 印模登記的地塊在 `generated_stamp_settings.dl_bin`：加密的 DL 檔，HellForge 補丁改不到。mod 在遊戲載入後掃描記憶體，找到這兩個印模的矩形（鍵後表頭 +0x10，每筆 {cx, cy, 半寬, 半深, 0, 1.0, 1}），核對中心和原本半寬 32，再把半寬改成 `lot.txt` 的 `half`。
   - 半寬 = 地圖半徑 + 約 34 m。只蓋住地圖（mirage 78）時城市建築會讓開，但外圍興趣點自己的樹還會往內伸；110（220 m）實測完美，任務也照常產生。
   - 建置：把資料夾複製到 HellForge 的 `mods/local.city-stamp-lot`，在那裡用 HellForge 建 code mod（`hellforge_mod.h` 由 HellForge SDK 提供，不在庫裡）。
5. **測試**：
   - 啟用地圖包和 `local.city-stamp-lot`；不需要 `local.darkfluid-port`。
   - 房主等 `logs/sessions/<id>/mod-local.city-stamp-lot.log` 出現兩行「half size 32.0 -> 110.0」再開任務。0.2.0 的快速查找（紀錄在 64 KB 邊界後 0x3F64）載入後幾秒就改好。
   - 地塊沒改好就進城市任務，或在產生地圖途中才改（0.1.0 全掃描要 1～2 分鐘），會在 SpawnLevelLayers 崩潰；日誌寫「found by the full scan」時要特別注意。
   - 房主 F11，光能族星球，任務組 17 或 18，自定義任務選 #148。
   - 看：地圖範圍內沒有城市建築、道路、外圍的樹；大炮目標能完成；撤離由城市地圖自己放。

## 換別種印模、放大佔地（2026-12-05 分析，未實測的類別先問使用者）

想用 TCS、城市大炮以外的印模，或放大別種印模的佔地時，先讀 `docs/NOTES.md`「印模佔地（登記面積）總整理」。查單一印模：`python -I analysis/stamp_footprints.py <解密的 dl_bin 資料夾> <鍵>`；總表用 `summary`。

- **佔地**在 `generated_stamp_settings.dl_bin`：4096 格雜湊表，每格 0x70 = 鍵 + Stamp（h+0x00 圓 0x14、h+0x10 矩形 0x1C、h+0x20 入口、h+0x30 路、h+0x40 延伸、h+0x50 代理、h+0x60 旋轉類型）。格號 = 鍵 & 0xFFF，往後探測。整個檔在記憶體裡 64 KB 對齊，紀錄位址 = 基底 + 檔案位移（c7ce 的矩形 +0x73F64）。
- **登記**在 `generated_location_groups.dl_bin` 的地點項目（0x1C8，鍵在 +8）：
  - +0xD8 外接半徑：檔案裡是 0，載入時由佔地算出，SpreadLocations 用它排間距。**不要改**。
  - +0x190 地圖類型：0 野外、2 殖民地、3 城市、5 工廠（只有機器人）。+0x134 子區非 0 = 必須在那種子區裡（城市地塊 7～10、殖民地 24）。+0x148 子區淨空。+0x60 難度位元。
- **主線、步驟、支線、POI** 不在登記裡分：任務列的目標槽選目標類型，印模設定 S1 表列出能出這個類型的印模，再依地圖挑登記。步驟各自佔一個印模。
- **改法**：
  - 改共用紀錄（`local.city-stamp-lot`）：原地改矩形半寬或圓半徑，影響所有用到這個印模的地方。城市、殖民地、工廠的矩形都適用。
  - 換登記的形狀指標（TCS 載入器的 MakeShape 和 `tcs_area.txt`）：只影響這筆登記，適合野外的圓。
  - 通用做法：`mods/stamp-loader` 的設定檔（`stamps.txt`、`stamps.d\*.txt`）可以對任何印模鍵做新登記（`add <範本>`）、改登記欄位、換佔地圓或矩形（`shape item` 只改這筆登記、`shape shared` 改共用紀錄），給自創任務當基底。只有 TCS 的 `add`＋`shape item` 有實測對應；`shape shared` 和其他任務類型都還沒測。
  - 都要在第一次產生地圖之前改完；佔地越大越容易放不下而一直重新產生；連線時所有玩家要同一份 mod 和設定。
- **典型大小**：野外目標 1～18 個圓（外接中位 47 m）、POI 4～53 m、城市地塊 64 × 64 m、殖民地是 32 m 格線的矩形（64～160 m）、工廠 22～132 m 的矩形。

## 設計重點（為什麼這樣做）

- **碰撞**：
  - `cms.py` 把 CS2 的碰撞三角形原樣寫成 `hknpCompressedMeshShape`，格式規則寫在檔頭。
  - 每個網格形狀最多 2 萬面，每個碰撞 unit 掛 3 個 actor：actor 旗標 1、種類 3、static 範本、過濾 default。
  - 方塊近似（`COLLISION = "boxes"`）會把門吃掉，只留作備用。
- **碰撞 unit 沉到地底 30 m**：基底 unit 5ae9 是 kill volume，在任務裡會畫出紫色 1 m 方塊。
- **貼地**：三角網格碰撞時，鑽出來的蟲子會照地圖碰撞尋路（方塊碰撞時不會，當時才把地圖抬高 10–14 m）。
- **物理材質**：依 CS2 碰撞群組名對應 concrete、stone、metal、wood、gravel（`remake.HD2_MATERIALS`）。全用 default 時補給戰備球一直彈：
  - 降落艙投放的戰備（戰備設定 +0x170 位元 0x02）要求落點 0.1 m 內有 hellpod 導航網格；導航網格在載入時由遊戲自己產生，不收 default 材質的碰撞。
  - 走不上去的屋頂沒有 hellpod 導航網格，補給丟不上去，原版也一樣，軌道和飛鷹不受影響。
- **貼圖**：完整 mip，檔頭不串流 `44dae7fc 0 ffffffff`。串流檔頭 `92b03b8c 1 3` 配單一 mip 會開機崩潰（`exe+0x5670b4`）。
- **透明裁切**：遊戲的樹葉母材質 2d75cc65d25ef565，範本 plantationbox_6m_01_foliage 86e404abeb7af428（`iceworld_materials.FOLIAGE_*`）。
- **燈**：照抄 `content/env_ship/shiplight`（沒有網格的點光源），清掉 +0x10 船的 geometry_group 和 +0x18 材質引用。顏色欄就是亮度，任務燈具約 400～3000。CS2 露天的補光板不搬，交給遊戲的太陽。
  - CS2 燈：亮度 = 流明 / π × 3；範圍至少是離地高度 × 2.5、最少 8 m（照 CS2 的範圍時吊燈只亮隧道上半部）。
  - 補光：地板上方第一個面朝下（20 m 內），而且 16 個方向、30° 仰角的射線有 75% 撞進地圖才放（不然拱門、天橋底下會有一堆小光源）。
  - 使用者確認 HQ-v4 這組設定夠用（2026-12-05），燈光調整暫停。
- **材質金屬度：一律用預設 `metal=False`，不要開 `metal=True`。**
  - 使用者接受的外觀是 HQ-v4（`metal=False`）。
  - `metal=True`（`remake.with_metal`）是 2026-12-05 的 HQ-v5 實驗，使用者實測後否決：室外和遠景太黑。
  - 2026-12-06 上海 v1 又誤開 `metal=True`，實機遠景和背光面發黑，v2 改回 `metal=False`。GMod 法線貼圖的 alpha 不是粗糙度，更不能用。
  - 新地圖不要為了「修金屬度」改這個設定。要調材質外觀，先問使用者。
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

GMod 前段已完成；s&box 前段仍待寫。後段（網格碰撞、外觀 unit、印模、平台、打包）照用。

- **GMod**：
  - 已有 `gm_bf4shanghai` 的實際流程（2026-12-06），不是只匯出 BF4 單棟塔。完整紀錄在 `iceworld/NOTES.md` 的「GMod 上海之圍」；目前離線通過，遊戲驗收由 Claude 接手。
  - 只讀原 GMA 與 GMod install；禁止寫遊戲磁碟、下載替件、執行抽出的內容。資產只放忽略目錄 `iceworld/extracted_shanghai/`、`build/`、`dist/`，文件／skill 不放資產。
  - 程式：`scripts/gmod_source.py` 讀 GMA／VPK／BSP／MDL／VVD／VTX／PHY／VTF／VMT；`gmod_shanghai.py` 組場景；`gmod_glb.py` 寫與 Source2Viewer 相同的中間 GLB。Python 標準庫加 numpy、Pillow、lz4，全部以 `python -I` 執行。
  - 在 `iceworld/` 依序跑：`python -I scripts/gmod_shanghai.py extract`、`survey`、`convert`。extract 會核對 GMA CRC，完成清單可續跑；convert 有程式／BSP／door_skip 指紋與貼圖快取。不要每次 `--force`。
  - 查找順序：BSP pakfile ZIP → GMA → GMod／Source loose files → 掛載 VPK v1/v2。VPK 同時支援 preload、內嵌與分段檔；不在 F 槽解壓。缺件與負查找必須區分，負查找可能只是候選路徑。
  - BSP v20：讀 faces／edges／surfedges／vertexes／planes／texinfo／texdata、displacements、brush models、brushes／contents、sprp 靜態道具、entities、nodes／leafs。子模型按 entity origin／angles 與父物件的生成位姿放置。
  - 本圖 brushside.dispinfo 全是 0，不能據此丟掉 brush。disptri tag 有 0／2／6，不能只收 tag & 1；face plane 已定向，不要再依 side 翻一次；Source 面繞序與 glTF 相反。
  - MDL LOD0：body parts／models／meshes、bodygroups／skins，搭配 VVD fixups、VTX strips。PHY VPHY／IVPS 要讀 convex ledge tree；其座標是公尺，要先轉回 Source units 再放置。沒有 PHY 才回退可見三角形並列出模型／數量，不能回退方塊。骨架動畫和事件不搬。
  - VTF 最大 mip：按 7.x header／resource offset 定位；DXT1／3／5、BGRA／BGR／RGBA、I8／IA88 等。VMT 讀 patch include、basetexture、normal、透明、surfaceprop；WorldVertexTransition 用 displacement alpha 烘雙層基底。不要忽略第二層。
  - 軸向 Source `(x,y,z)` → glTF `(x,z,-y)*0.0254`，後段不再額外換比例。用 oildrum001 的 VVD 45 units／PHY 1.143 m 證明 0.0254；BF4 主塔約 72×69×224 m 作交叉比對。GMod 塔高 215.3158 m，門高 2.794 m，本來就不是原塔的尺寸相同拷貝，不強行按一般門高重縮。
  - 找 sky_camera、leaf／area，排除縮小天空。上海天空 area 2／4、scale 16，`z < -2000 units` 位在空白帶；不是只把世界 ±16384 bbox 全搬。工具、clip、天空、非實心、水碰撞都排除。河水與 183 個 breakable_surf 只畫外觀。
  - 世界用實心 brush 面與 displacement 三角形；外圍封圖 solids 裁到可玩 bbox，不補封口空氣牆。道具優先 PHY。分組 `physics_concrete/gravel/metal/stone/wood` 必須對應真正 HD2 材質，解碼核對 hash；既有字串規則會漏掉 gravel／stone，上海有專用分支，不能因此修改舊地圖行為。
  - `MAPS["shanghai"]["door_skip"]` 預設空，可填 Hammer ID／targetname。98 門依原始生成狀態（55 開、43 關），32 按鈕保留位置但不互動；不開門接平台。所有原點／生成位姿／推測用途寫 TSV；原點可能不在網格中心（E 棟上門有很大局部偏移）。
  - 上海最低可走河床 -512 units，街道 192 units；`floor_z=4.8768, lift=17.8816`，河床印模 z=0.2、街道／平台 z=18.0816 m。不能拿灌木根的最低點決定 lift。平台 92×84 m，南邊隔 2 m，使用本圖 cobblestone 材質，不加坡道。
  - 生成佔地：`python -I scripts/make_tcs_area.py --half 450 --center 0 -43 --output tcs_area_shanghai.txt`。900 m、64 圓 r=79.551003，含平台與 35 m 餘裕；最遠正方形角 667.4946 m、整個圓聯集 667.5898 m，低於 778.24 m。原本置中 900 m 已實測，但新偏移還沒實機驗證。
  - 後段：`python -I scripts/build_tcs_iceworld.py shanghai`；結尾必須 `read back OK`。`gmod_cache.py` 只對上海快取 CMS，內容／版本／校驗不符就重建。每 visual unit ≤120 萬頂點／64 材質，顏色 ≤1024、法線 ≤512，每 CMS ≤2 萬面。
  - 驗證：`python -I scripts/test_gmod_source.py`（21 項），再 `python -I scripts/verify_shanghai.py`。後者用 cms_decode 解實際 physics，核對逐組面數／bbox／材質 hash／抽樣頂點、unit 預算、35 m 餘裕與 float32 圓覆蓋。全數通過才封裝。
  - 2026-12-06 實機：v1 能進 11 級野外任務，地圖、平台、目標都出現，但誤開 `metal=True`，遠景和背光面太黑。v2 改回 `metal=False` 重建；重建後要先跑 `verify_shanghai.py` 再打包（打包會核對驗證檔的雜湊）。
  - 此版：9 visual units、5127220 外觀面、172 shapes／58 collision units、2327988 碰撞面；全包 GPU 772511104 bytes（0.719 GiB）。450 張 VTF、107 張縮小，44 塊 WVT 烘焙。缺 259 個 light_lowprofile01 VVD；898 道具回退可見網格；一個起重機 PHY／MDL checksum 不同。完整清單隨驗證 JSON。
  - 已知限制：沒有燈、音效、電梯／破壞腳本、游泳／水折射、Source shader proxies。23 個 MASK 做裁切；17 個 BLEND 不透明近似。植物回退網格的透明部分仍有卡片碰撞，要實機檢查。
  - 封裝：`python -I scripts/package.py shanghai Shanghai-v1` → `iceworld/dist/Shanghai-v1.zip`。只含 zz.shanghai-tcs、佔地檔、說明／驗證／控制器清單；**不附也不覆蓋 darkfluid-port 版本**。使用既有 local.darkfluid-port 1.3.2，把本包佔地檔複製到該 mod 資料夾並改名 tcs_area.txt。
  - 保留原作者 wsxfk1918、重新上傳 Nanawoakari／3814870430、EA/DICE 權利聲明。私人測試，禁止上傳／再散布。實機用 11 級野外，F11 任務組 6 → #92，檢查首次生成、整平、碰撞、補給球／降落艙、平台目標與撤離及多人同步。
- **s&box**：
  - 地圖是 scene（JSON），例如 `addons/flatgrass/Assets/maps/flatgrass/flatgrass.scene`。
  - 內容有 MeshComponent（編輯器網格）、地形，以及 ModelRenderer / ModelCollider 道具。
  - 道具模型可以用 Source2Viewer 匯出。
