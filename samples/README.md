# samples（不進 git）

腳本用遊戲自己的幾個資源當範本。這些是遊戲原檔，不放進庫，要從自己的遊戲資料取出：

```
python -I scripts/fetch_samples.py
```

| 檔案 | 用途 |
|---|---|
| `5ae9a9da3521e252.unit`、`.unit.gpu` | 基底方塊 unit：3 個節點、1 個 static actor。每個新 unit 都從它複製。 |
| `5d0ada6adbd9b025.physics` | 凸包形狀的範本（`physics_writer.py`） |
| `7d0c4ee7abd87998.physics` | 三角網格碰撞的範本：1 個 static actor、1 個 `hknpCompressedMeshShape`（`cms.py`） |

遊戲 data 資料夾的位置由環境變數 `HD2_GAME_DATA` 指定。
