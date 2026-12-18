# Stamp Loader（`local.stamp-loader`）

HellForge 的 code mod：用設定檔決定印模的登記和佔地，給移植地圖和自創任務用。
- **程式裡不寫任何任務或印模**，全部由設定檔決定。任何任務類型的印模都能設定：野外、城市、殖民地、工廠，主線、步驟、支線、POI 都一樣。
- 附帶的 `stamps.txt` 是「關閉 TCS」（#92）的預設設定，行為和 `local.darkfluid-port` 1.3.2 的 TCS 部分相同。

只適用遊戲構建 **25480438**；遇到其他版本會不做任何事。

## 運作方式

- 所有修改都在記憶體裡進行，不改任何遊戲檔。
- 修改時機是本次遊戲第一次產生地圖、印模還沒被選之前（GenerateMissionStampList 的第一輪）。
- 改了設定要**重開遊戲**才會生效。
- 連線時所有玩家要用同一份設定：每個玩家都自己產生地圖。

## 設定檔

讀取順序：
1. mod 資料夾的 `stamps.txt`。
2. `stamps.d\` 裡每個 `.txt`，依檔名排序。

別人要改佔地或加印模時，放一個檔案進 `stamps.d\` 就好，不用動 `stamps.txt`。例如地圖包附一個 `stamps.d\50-mymap.txt`。後讀的檔案裡，同一個印模的設定會蓋過前面的：
- 欄位：同一個位移，後面的值取代前面的值。
- 圓：在新的 `stamp` 區塊裡出現 `circle` 時，整組圓重新開始，不會疊加在舊的上面。矩形同理。

格式是一行一個指令；`#` 之後是註解；數字可以寫十進位或 `0x` 開頭的十六進位。

### 印模區塊

```
stamp <印模鍵> [名稱]
```

開始一個印模的設定，名稱只用在 log。以下指令都作用在目前的印模上。

| 指令 | 作用 |
|---|---|
| `add <範本鍵>` | 這個印模還沒有登記時，複製範本印模的地點項目來登記它：沿用範本的群組、類別和地圖類型，佔地用自己的。已經有登記時，改成修改現有的登記。 |
| `edit` | 只修改現有的登記，這是預設。 |
| `levels <位元>` | 開放的難度：+0x60，第 n 位元代表第 n 級。`0xfffe` 是所有難度。 |
| `subregion <值>` | 子區要求，+0x138。0 表示不限。 |
| `clearance <公尺>` | 子區淨空，+0x148。 |
| `maptype <值>` | 地圖類型，+0x190：0 野外、2 殖民地、3 城市、5 工廠。 |
| `category <值>` | +0x110。 |
| `u32 <位移> <值>`、`f32 <位移> <值>` | 直接寫地點項目（0x1C8 bytes）的任一欄位。 |
| `zero <位移> <長度>` | 把一段欄位清成 0。 |
| `circle <x> <y> <r>` | 佔地圓，單位是印模座標的公尺。最多 64 個，r 要小於 400。 |
| `rect <cx> <cy> <半寬> <半深>` | 佔地矩形，最多 16 個。 |
| `circles_file <檔名>` | 從 mod 資料夾的檔案讀圓（`circle x y r` 格式，例如 `tcs_area.txt`、`make_tcs_area.py` 的輸出）。檔案存在而且有圓時，取代目前的圓；不存在時保持原樣。 |
| `shape item` | 佔地只改這個印模的登記：給它的項目一份新的形狀紀錄。有給圓或矩形時這是預設。 |
| `shape shared` | 直接改印模的共用紀錄，所有用到這個印模的地方都會變。 |
| `shape keep` | 佔地不動。 |

**改不了的欄位**：
- +0x00～+0x0F：形狀指標和印模鍵，由 loader 自己寫。
- +0xD8～+0xE7：外接半徑和中心。改大的話 SpreadLocations 會一直失敗，地圖會不停重新產生。要放大佔地，只能靠圓和矩形。

### 全域指令

| 指令 | 作用 |
|---|---|
| `bundle <bundle id> ...` | 整局保持載入的 bundle（印模關卡用到的資源），一行可以寫多個。 |
| `open_objective <實體雜湊> [名稱]` | 任務開始時，用遊戲自己的函式把這個目標打開一次，之後完全交給遊戲處理。只給開啟事件到不了移植印模的目標用，例如 TCS 的兩個目標要等 OnLanded。這個 mod 不會推進或完成任何目標。 |

## 範例

把一張地圖的佔地改成 900 m 寬。TCS 預設已經會讀 `tcs_area.txt`，所以也可以直接放 `tcs_area.txt`；用 `stamps.d` 則可以每個印模分開寫：

```
# stamps.d\50-shanghai.txt
stamp 465af3d39ab42964 TCS-A (Shanghai)
circles_file tcs_area_shanghai.txt
stamp 004f0e2fc6bcdb32 TCS-B (Shanghai)
circles_file tcs_area_shanghai.txt
```

把城市大炮印模的地塊放大到 220 m，也就是 `local.city-stamp-lot` 做的事，但不用掃記憶體。**這種用法還沒有實機驗證**，見下方「狀態」：

```
# stamps.d\60-city-lot.txt
stamp c7ce516136b0e10f city cannon A
shape shared
rect -9.9008 -0.1874 110 110
stamp 5a54edf794bde5ed city cannon B
shape shared
rect 0.6 -1.1 110 110
```

給新任務登記一個印模：用一個已登記的同類印模當範本，佔地用自己的圓：

```
stamp <新印模鍵> my objective site
add <同一種地圖上已登記的印模鍵>
levels 0xfffe
circle 0 0 60
circle 50 0 40
bundle <它的關卡用到的 bundle>
```

這個新印模要能被任務選到，還需要兩樣東西：
- 一份印模設定補丁（boot bundle 的 `9ba626afa44a3aa3.patch_0`），給它目標類型的條目。
- 它的關卡資源。

這兩樣都放在地圖包裡，loader 只負責登記和佔地。

## 需要的東西

- **HellForge**：會自動編譯 `src/`。
- **地圖包**：印模的關卡和設定補丁。
- **選任務的方式**：例如 HD2-Host-Operations 的 host-ops 直接選任務編號。

不要和 `local.darkfluid-port` 同時啟用，兩個都會登記 TCS 印模。如果用 `shape shared` 改城市地塊，也不要和 `local.city-stamp-lot` 同時啟用。

## log

位置：`logs/sessions/<id>/game/mod-local.stamp-loader.log`。

- `config: ...`：讀到哪些設定，以及被拒絕或不認得的行。
- `add: ...`、`edit: ...`、`shape: ...`、`apply: N of M`：實際套用的結果。
- `gen N: <印模> ...`：每個印模在任務的印模表裡有沒有目標條目。沒有的話，任何目標類型都選不到它。
- 有佔地覆寫的印模會額外記錄地塊量測：`tcs area active`、`tcs measure`、`tcs radii`、`tcs retry`、`tcs positions`。名稱沿用 TCS 版。

## 狀態

2.0.0：
- 用 HellForge SDK 16 的 `-Wall -Werror` 編譯通過。
- 設定檔解析在遊戲外測過：TCS 預設、`tcs_area.txt`、`stamps.d` 覆蓋、拒絕改外接半徑、不認得的行。
- **還沒有實機驗證**。

各用法對應的實測紀錄：

| 用法 | 對應的實測紀錄 |
|---|---|
| `add` 加 `shape item` 加圓 | TCS 印模，用的是 darkfluid-port 的同一套程式，900 m 實測成功 |
| `shape shared` 加矩形 | 只有 `local.city-stamp-lot` 用記憶體掃描改的版本實測過；經由地點項目找到紀錄、在第一次產生地圖時才改的做法還沒測 |
| 只改登記欄位、用在其他任務類型 | 沒測過 |
