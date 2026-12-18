# HD2-Map-Port

把其他遊戲的地圖原樣移植進 HELLDIVERS 2（構建 25480438，HellForge 0.5），放在「關閉 TCS」任務（#92）的印模位置：

- 外觀、貼圖跟原作一致。
- 碰撞直接用原作的碰撞三角形，寫成 Havok 的 `hknpCompressedMeshShape`。
- 任務目標和撤離點放在地圖外一座同高的平台上。

已完成三張 CS2 地圖，實測正常：fy_iceworld remake（創意工坊 3232823461）、舊版 fy_iceworld、de_dust2。下一步是 GMod 和 s&box 的地圖。

比較大的地圖改放進光能族城市任務「擊落母艦」（#148）的大炮印模（`scripts/build_city_stamp.py`），再用 code mod `mods/city-stamp-lot/` 在載入後把印模登記的地塊從 64 m 放大到 220 m，讓城市建築和外圍的樹讓開。de_mirage 已實測成功（2026-12-05）。

## 內容

| 路徑 | 說明 |
|---|---|
| `.claude/skills/hd2-map-port/SKILL.md` | Claude Code skill：移植流程、規則、除錯方法 |
| `docs/PORTING.md` | 摘要：成果、做法、新增地圖的步驟、踩過的坑 |
| `docs/NOTES.md` | 完整筆記：每一版的測試紀錄、檔案格式 |
| `memory/` | Claude Code 的專案記憶副本 |
| `scripts/` | 建置腳本 |
| `scripts/stamp_footprints.py` | 查印模的佔地（`generated_stamp_settings`）和登記（`generated_location_groups`）；`summary` 印出各類印模的總表 |
| `docs/stamp_names_25480438.txt` | 印模鍵對照名稱（115 個，來自 FileDiver 雜湊表和前綴推測） |
| `docs/tcs_area_dust2.txt` | dust2 用的 TCS 印模佔地圓（TCS 載入器資料夾裡的 `tcs_area.txt`） |
| `screens/` | 研究中：在任務地圖放播自己影片的大螢幕（Bad Apple 測試；需要 RAD Video Tools 轉 Bink 2，還沒實測） |
| `mods/city-stamp-lot/` | code mod 原始碼：載入後放大城市大炮印模登記的地塊（`lot.txt` 設半寬） |
| `mods/stamp-loader/` | code mod 原始碼：通用印模載入器，設定檔（`stamps.txt`、`stamps.d\`）決定任何印模的登記和佔地圓／矩形，給移植地圖和自創任務當基底；附 TCS（#92）預設。從 `local.darkfluid-port` 1.3.2 抽出（2.0.0，還沒實機驗證） |
| `samples/` | 遊戲範本放這裡（不進 git，用 `scripts/fetch_samples.py` 取出） |

## 不在庫裡的東西

- 轉出的地圖和建好的 mod 包（`extracted*/`、`build/`、`dist/`）：地圖屬原作者，只供個人測試。
- 遊戲原檔：範本、印模設定、`.patch_*`。
- 第三方工具和 mod：Source2Viewer CLI（`tools/`）、靶場 mod 1.2.9（`reference/firing-range-1.2.9/data`）。
- 暗流體移植的 `local.darkfluid-port`（完整版，含暗流體任務）和 `zz.darkfluid-resources`：不公開。TCS 印模需要的部分已抽成通用的 `mods/stamp-loader/`。

## 快速開始

```
pip install -r requirements.txt
python -I scripts/fetch_samples.py
python -I scripts/build_tcs_iceworld.py dust2
python -I scripts/package.py dust2 Dust2-v4
```

最高畫質（原解析度貼圖、透明裁切、色調、室內燈；燈要先用 Source2Viewer 匯出地圖的 entities 到 `extracted_dust2/ents/`）：

```
python -I scripts/build_tcs_iceworld.py dust2hq
python -I scripts/package.py dust2hq Dust2-HQ-v3
```

用到的環境變數：

| 變數 | 內容 |
|---|---|
| `HD2_GAME_DATA` | 遊戲 data 資料夾 |
| `HD2_DARKFLUID_RESOURCES` | `zz.darkfluid-resources` 資料夾 |
| `HD2_DARKFLUID_PORT_DIR` | `local.darkfluid-port` 資料夾 |
| `HD2_HOST_OPS_ZIP` | 房主用的 host-ops-test zip |

匯出地圖和新增地圖的完整步驟見 `docs/PORTING.md` 和 skill。
