---
name: iceworld-stamp-project
description: 把 CS2 fy_iceworld 做成 HD2 印模（外部匯入 + 原生 Havok 碰撞）的目標、位置與已定決策
metadata:
  node_type: memory
  type: project
  originSessionId: 7a2b9c0d-6635-4011-85d5-9c2f3611f3e3
  modified: 2026-12-04T12:01:00.309Z
---

目標（2026-12-03 起）：把 CS2 地圖 fy_iceworld 移植成 HD2 印模，地圖外放撤離點和一個「按下即完成任務」的按鈕，碰撞要是遊戲原生的 Havok 形狀，不用空氣牆近似。工作資料夾 `iceworld/`（scripts、extracted、tools/source2viewer-21.2）。

移植來源必須是創意工坊 3232823461「fy_iceworld remake」（steamapps\workshop\content\730\3232823461，多檔 vpk 約 510 MB）。不是 CS2 遊戲資料夾裡 15 MB 的 maps\fy_iceworld.vpk；到 2026-12-03 為止誤用的就是後者。使用者要的是「原樣移植」。

已定決策：
- 不放任何空氣牆：CS 的 playerclip 和 sky 都不搬，只搬一般碰撞（33 塊）。
- 碰撞走「拿遊戲現成 physics 資源當範本、TYPE 區段照抄、重寫 DATA/INDX」的路線。
- 按鈕傾向沿用 #92 關閉 TCS 的電池筒目標（見 [[darkfluid-mission-trigger]]）。
- 只用 Source2Viewer，沒裝 BingusDevelopmentHarness（使用者 2026-12-03 選「只下 Source2Viewer」）。

2026-12-03 艦橋戰爭桌實測：自產的 Havok 凸包碰撞有效；unit 只建立名稱清單裡有的 actor（新 actor 借用清單裡的名字就會出現）。測試包 `mods/zz.iceworld-collision-test` 仍裝著，會在戰爭桌旁加隱形斜坡和牆。

2026-12-03 起：
- 使用者決定直接拿 #92 關閉 TCS 的印模測試，並清空原本的印模內容，只放移植的地圖。
- 改複合 unit（戰爭桌）會在載入艦船時崩潰，所以改用非複合 unit。
- 測試包 `mods/zz.iceworld-tcs` 用來取代 zz.darkfluid-resources，兩者只能擇一啟用。

2026-12-03 第八版實測：
- 不能為碰撞另外新增 unit 節點（掛在新節點上就沒有碰撞）。
- 重排關卡擺放時，連結表（檔頭第 50 欄）裡的擺放編號一定要跟著改。
- 樹葉片要有 alpha 測試的 HD2 材質。靶場的母材質 dfbaf361 沒有 alpha 測試，所以暫時不畫這些面。

2026-12-04：
- 新加的 physics 一定要列進印模的 package 資源清單，不然不會載入，也就沒有碰撞。
- 使用者要求印模裡的小物件和蟲卵全部刪除，3 組電池筒和按鈕排在一起。之後改成留 1 顆蟲卵，否則蟲卵目標會卡在 0/0。
- 碰撞過濾必須用 a0d00a12（靶場 mod 用的）。f786f2a5 在任務地圖上擋不住玩家（2026-12-04 用測試方塊確認）。
- 撤離點（降落點）是印模 default 圖層裡的一個擺放，由 S0 第 5 類紀錄指定，不能刪。

2026-12-04 之後：
- 每張地圖的任務目標和撤離點都放在地圖外一座同高的平台上。當時地圖整張抬高 10–14 m，因為方塊碰撞時蟲子尋路不認地圖碰撞。
- 使用者不要為了連接平台而改動移植地圖，例如加坡道：玩家可以重新部署進出。舊版 fy_iceworld 和 dust2 都照原樣。

- 2026-12-04：使用者要求碰撞跟 CS2 外觀一致，三張圖都改用三角網格碰撞（hknpCompressedMeshShape，`scripts/cms.py`），不再用方塊近似。實測三張圖都完美。流程摘要在 `iceworld/PORTING.md`。
- 2026-12-04 使用者實測：改成網格碰撞之後，鑽出來的蟲子會照地圖碰撞正常尋路。使用者因此要求把地圖放回地面（v3）。貼地的意思是最低的可走地面落在地面上，地形不能填掉低處；各圖的 `lift`：old 0、remake 2.1、dust2 4.5。v3 等使用者實測。
- 下一步（使用者 2026-12-04）：試移植 GMod 和 s&box 的地圖。
- 2026-12-04 使用者目標：在移植地圖上做什麼都要跟原生地圖一樣正常。dust2-v2 戰備球在地圖上一直彈（網格碰撞全用 default 材質），v4 改成依 CS2 群組對應 concrete/stone/metal/wood/gravel，實測戰備球正常（降落艙導航網格不吃 default 材質；戰備球要有 hellpod 導航網格才黏得住，見 NOTES）。降落艙能在地圖上自由移動是好的，要保留。測試清單要包含戰備球、降落、射擊等。

- 2026-12-05：dust2 最高畫質（dust2hq）實測鐵絲網透明正常。使用者回報 A 包的布應該是藍色、B 通和 CT 太黑，要求「先修顏色，原解析度室內燈光，地圖能適應遊戲自己的太陽」。做法：色調（baseColorFactor）烘進貼圖（HQ-v2）；CS2 屋頂下的燈和有屋頂地板的補光做成遊戲原生燈 unit（HQ-v3，`scripts/lights.py`）。不搬 CS2 太陽和烘焙光照。兩版待實測。

- 2026-12-05 後續：v4 補光格子讓隧道亮了，但使用者要「原樣移植 CS 燈泡的照明」，不要平均補光，所以 v5 只放 CS2 自己的燈。同時發現母材質顏色槽是 BaseColorMetalMap（A = 金屬度），我們沿用 CS2 alpha（多為 255），整張地圖都被畫成金屬；v5 改填 CS2 金屬度和粗糙度（`metal=True`）。

- 2026-12-05 結論：使用者說 v5（只用 CS2 燈＋金屬修正）室外太黑，「上一版已經夠用，先暫停調燈光」。程式設定已改回 HQ-v4（CS2 燈 ×3、天空遮蔽補光），`metal=True` 被否決：新地圖一律 `metal=False`。2026-12-06 上海 v1 被 Codex 誤開 `metal=True`，實機遠景太黑，v2 改回。
- 2026-12-05 TCS 印模佔地放大：`local.darkfluid-port` 1.3.1 讀 mod 資料夾的 `tcs_area.txt`（`circle x y r`），兩個 TCS 印模改用這些圓；dust2 用 `iceworld/tcs_area_dust2.txt`（35 個 40 m 圓）。使用者實測地形整平。已推 HD2-DarkFluid-Port（2f2030e）。

- 2026-12-05 已完成（side session）：印模佔地總整理寫進 iceworld/NOTES.md「印模佔地（登記面積）總整理」，工具 analysis/stamp_footprints.py。重點：佔地可放大、外接半徑 +0xD8（載入時算）不要改；+0x190 地圖類型 0 野外/2 殖民地/3 城市/5 工廠；殖民地、工廠、野外大型主線的放大都還沒實測。原本的需求：分析整理「怎麼修改所有印模的登記面積」，範圍包括主線和前置任務、支線、興趣點，以及野外、殖民地內外、城市、工廠各種地圖。已知兩種做法：TCS 的圓（`tcs_area.txt`，darkfluid-port 1.3.1）、城市的矩形（`local.city-stamp-lot`）；佔地紀錄在 `generated_stamp_settings`（鍵後 +0x00 圓、+0x10 矩形），登記在 `generated_location_groups`。

- 另一個下一步（使用者 2026-12-05）：分析怎麼改城市裡的動態大螢幕畫面，做出類似戰地 4「上海之圍」那樣的動態大螢幕（使用者記得有公開 mod 改過）。先用 `C:/Users/OvO/Downloads/BadApple.mp4`（8 MB）替換艦橋上的影片做測試。

格式筆記與進度在 `iceworld/NOTES.md`（physics 包裝、Havok tagfile、已認出的雜湊名稱）。

**Why:** 使用者想要能從外部匯入任意地圖做成印模，fy_iceworld 是第一張。
**How to apply:** 轉出的地圖資源屬工作坊作者，不放進公開 GitHub 庫。

- 2026-12-04 城市印模測試：de_mirage 放進光能族城市「擊落母艦」（#148）的兩個城市大炮印模 c7ce516136b0e10f / 5a54edf794bde5ed（地塊只有 64×64 m），腳本 `iceworld/scripts/build_city_stamp.py`，包 `mods/zz.mirage-city`（不改 9ba626 設定，可跟 TCS 包並存）。印模設定的目標類型是自己的列舉，不是目標表列號。貼圖改帶完整 mip（FULL_MIPS）。
- 2026-12-05 使用者實測城市印模「完美」：code mod `local.city-stamp-lot`（`mods/city-stamp-lot/`，lot.txt `half 110` = 220 m）在載入後改記憶體裡 generated_stamp_settings 的佔地矩形，城市建築和外圍 POI 的樹都讓開。半寬取地圖半徑 + 約 34 m。比 64 m 大的地圖可以走城市印模。
- 2026-12-05：地塊 mod 0.1.0 全掃描要 1～2 分鐘，太早進城市任務會在 SpawnLevelLayers 崩潰（跟 darkfluid-port 無關，兩個 mod 不必同開）。0.2.0 先查 64 KB 邊界後 0x3F64，載入後約 10 秒就改好，使用者實測沒問題。
