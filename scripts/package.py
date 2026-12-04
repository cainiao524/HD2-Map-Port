"""Packs a map build as a HellForge release folder + zip, laid out like darkfluid/dist/DarkFluid-v1.3:

  iceworld/dist/<name>/mods/local.darkfluid-port     the Deactivate TCS mission (#92) the map replaces the stamps of
  iceworld/dist/<name>/mods/<PACKS[map]>             the map pack (build/tcs-<map>-keeplogic)
  iceworld/dist/<name>/房主專用/host-ops-test-*.zip   the host's mission picker
  iceworld/dist/<name>/安裝說明.md
  iceworld/dist/<name>.zip

  python -I package.py <map: remake | old | dust2> <release name>

The converted maps belong to their authors (Valve, the workshop author): the releases stay local, never on GitHub.
"""
import os, shutil, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
PORT = os.environ.get("HD2_DARKFLUID_PORT_DIR", os.path.normpath(os.path.join(ROOT, "..", "darkfluid", "dist", "DarkFluid-v1.3", "mods", "local.darkfluid-port")))
HOST_OPS = os.environ.get("HD2_HOST_OPS_ZIP", r"F:\Game\A\HD2\HellForgev5\mods\host-ops-test-0.3.0-test26.zip")

# the map pack's folder name per map (HellForge lists it as pack.<name, dots as dashes>); all patch the same TCS
# bundles, so only one may be enabled
PACKS = {"remake": "zz.iceworld-remake-tcs", "old": "zz.iceworld-vanilla-tcs", "dust2": "zz.dust2-tcs"}

# title, source, where the mission platform stands, known issues only this map has
MAPS = {
    "remake": ("fy_iceworld remake", "CS2 創意工坊 3232823461「fy_iceworld remake」",
               "跟地圖地面同高",
               "- **沒有透明裁切：** 樹葉、灌木、光束這類需要透明的面先不畫。\n"
               "- **貼圖：** 顏色貼圖最大 2048，法線貼圖最大 1024，近看比原作糊。\n"),
    "old": ("fy_iceworld", "CS2 遊戲內附的 maps/fy_iceworld",
            "跟地圖外牆頂同高。從平台走上南牆中間原有的斜坡，就能跳進地圖",
            "- **跳進地圖就回不來：** 地圖四周是牆，跳下去後走不回平台。要撤離請重新部署到平台上。\n"),
    "dust2": ("de_dust2", "CS2 遊戲內附的 maps/de_dust2",
              "跟地圖外圍的沙地同高。地圖本身被四周的建築圍住，跟平台不相通",
              "- **地圖裡外不相通：** 進地圖要直接部署進去，撤離要重新部署到平台上。\n"
              "- **空氣牆拿掉了：** CS 的 playerclip 沒搬，屋頂、牆頭這些原本上不去的地方現在可能上得去。\n"
              "- **沒有透明裁切：** 植物、鐵窗、鐵絲網、招牌和貼花這類需要透明的面先不畫。\n"
              "- **貼圖：** 顏色貼圖最大 1024，法線貼圖最大 512。\n"),
}

README = """# {title} 移植測試版（{release}，HellForge mod）

把 {source} 原樣移植進 HELLDIVERS 2，放在「關閉 TCS」（任務 #92）的印模位置，用來測試地圖移植。

適用遊戲構建 25480438，需要 HellForge 0.5。地圖和貼圖的版權屬於原作者，只供個人測試，請勿公開散布。

## 內容

| 資料夾或檔案 | 誰要裝 | 說明 |
|---|---|---|
| `mods/local.darkfluid-port` | **所有玩家** | 關閉 TCS 任務本體（暗流體移植 v1.3.0） |
| `mods/{pack}` | **所有玩家** | 移植地圖、碰撞，以及改過的 TCS 印模 |
| `房主專用/{host_ops}` | 只有房主 | 自訂星球的任務組和任務 |

> - `local.darkfluid-port` 在每張地圖的包裡都一樣，裝一次就好。
> - 地圖包都改同一組 TCS 印模，所以下面這些一次只能啟用一個：
>   - `zz.iceworld-remake-tcs`、`zz.iceworld-vanilla-tcs`、`zz.dust2-tcs`
>   - 舊名的 `zz.iceworld-tcs`
>   - 暗流體的 `zz.darkfluid-resources`
> - 換地圖時，在啟動器裡切換啟用哪個地圖包就好。

## 安裝

1. 關掉遊戲。
2. 把這個包 `mods` 裡的兩個資料夾複製到 HellForge 的 `mods` 資料夾，例如 `HellForgev5\\mods\\{pack}`。
3. 打開 HellForge 啟動器：
   - 啟用 `local.darkfluid-port` 和 `{pack}`。
   - **停用**其他地圖包，以及 `zz.darkfluid-resources`（如果有裝）。
4. 房主另外匯入 `房主專用\\{host_ops}` 並啟用。

## 開任務（房主）

1. 在艦船上按 **F11**，打開 host-ops-test 選單。
2. 選一顆蟲族星球，任務組選 **6（ACTIVATE TCS+）**。
3. 到「自定義任務」選 **DEACTIVATE TCS（#92）**，然後開放。

## 地圖與任務

- 移植地圖整張抬高 {lift:g} m，蟲子走不上去。蟲子的尋路不認地圖的碰撞，地圖如果貼地，牠們會直接穿牆。
- 地圖南邊有一座**任務平台**，{platform}：
  - 3 座電池艙，開關在各自朝地圖那一側。
  - 1 顆變異蟲卵（「徹底摧毀變異巢穴」只剩這一顆）。
  - 撤離點。
- 原本印模裡的建築、箱子、蒸汽和其他蟲卵都已刪除。

## 已知問題

- **碰撞：** 直接用 CS2 地圖自己的碰撞三角形，做成遊戲的三角網格碰撞，形狀跟 CS2 一致。CS 的空氣牆（playerclip）和天空邊界沒有搬。
{issues}- **從地圖或平台邊緣跳下去：** 會摔倒，而且回不到上面。
- **聯機：** 還沒測過。
- **崩潰回報：** 請把 HellForge `logs\\sessions` 裡最新的那個資料夾傳給作者。
"""


def main(map_, release):
    sys.path.insert(0, HERE)
    import remake
    remake.configure(map_)
    title, source, platform, issues = MAPS[map_]
    build = os.path.join(ROOT, "build", f"tcs-{map_}-keeplogic")
    out = os.path.join(ROOT, "dist", release)
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(PORT, os.path.join(out, "mods", "local.darkfluid-port"))
    shutil.copytree(build, os.path.join(out, "mods", PACKS[map_]))
    os.makedirs(os.path.join(out, "房主專用"))
    shutil.copy2(HOST_OPS, os.path.join(out, "房主專用"))
    with open(os.path.join(out, "安裝說明.md"), "w", encoding="utf-8") as f:
        f.write(README.format(title=title, release=release, source=source, host_ops=os.path.basename(HOST_OPS),
                              pack=PACKS[map_], lift=remake.MAP_LIFT, platform=platform, issues=issues))
    z = out + ".zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for dp, _, fs in os.walk(out):
            for fn in fs:
                p = os.path.join(dp, fn)
                zf.write(p, os.path.join(release, os.path.relpath(p, out)))
    print(out, "->", z, os.path.getsize(z) >> 20, "MiB")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
