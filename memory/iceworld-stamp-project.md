---
name: iceworld-stamp-project
description: 把 CS2 fy_iceworld 做成 HD2 印模（外部匯入 + 原生 Havok 碰撞）的目標、位置與已定決策
metadata:
  node_type: memory
  type: project
  originSessionId: 7a2b9c0d-6635-4011-85d5-9c2f3611f3e3
  modified: 2026-12-04T05:35:29.627Z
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
- 每張地圖的任務目標和撤離點都放在地圖外一座同高的平台上。地圖整張抬高（蟲子的尋路不認地圖碰撞）。
- 使用者不要為了連接平台而改動移植地圖，例如加坡道：玩家可以重新部署進出。舊版 fy_iceworld 和 dust2 都照原樣。

- 2026-12-04：使用者要求碰撞跟 CS2 外觀一致，三張圖都改用三角網格碰撞（hknpCompressedMeshShape，`scripts/cms.py`），不再用方塊近似。實測三張圖都完美。流程摘要在 `iceworld/PORTING.md`。
- 下一步（使用者 2026-12-04）：試移植 GMod 和 s&box 的地圖。

格式筆記與進度在 `iceworld/NOTES.md`（physics 包裝、Havok tagfile、已認出的雜湊名稱）。

**Why:** 使用者想要能從外部匯入任意地圖做成印模，fy_iceworld 是第一張。
**How to apply:** 轉出的地圖資源屬工作坊作者，不放進公開 GitHub 庫。
