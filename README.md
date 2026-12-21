# ha-ble-adv-midea

基于 [NicoIIT/ha-ble-adv](https://github.com/NicoIIT/ha-ble-adv) 修改的美的浴霸（暖浴舱）蓝牙广播直控 Home Assistant 集成。

当前归档版本：**v1.0.12**

## 仓库内容

| 路径 | 说明 |
| --- | --- |
| `custom_components/ble_adv/` | 集成源码（version 1.0.12） |
| `v1.0.12_ble_adv_美的照明蓝牙版.zip` | 可上传 HACS 的打包文件 |

## 安装

### 方式一：手动安装

1. 将 `custom_components/ble_adv` 整个目录复制到 Home Assistant 配置目录的 `custom_components/` 下；
2. 重启 Home Assistant；
3. 在「设置 → 设备与服务」中添加集成 `美的照明蓝牙版`。

### 方式二：HACS 自定义仓库

1. 在 HACS 中「集成 → 右上角菜单 → 自定义存储库」，填入本仓库地址，类别选择 Integration；
2. 搜索并安装 `ble_adv`；
3. 重启 Home Assistant 后添加集成。

## 说明

- 本仓库为历史版本归档，按 v1.0.12 源码原样打包，未做额外改动。
- 原始项目协议与文档请参考 [NicoIIT/ha-ble-adv](https://github.com/NicoIIT/ha-ble-adv)。
