# 变更记录

## 0.8.2（2026-12-12）

### 修复

- 没有原理图或已连接引脚解析不出名字时，`bj extract` 直接失败，不再生成永远通过的空白契约。
- 契约增加严格结构校验与 `units` / `ruleset` / `tool_version` / `sources` provenance。
- `bj diff` 现在会阻断电源轨电压/地属性、接口线序/成员、几何基线等“重基线”改动。
- PWR003 只在参考板本来就有去耦的电源轨上生效，避免参考板自己误报。
- `bj check` 默认 `--fail-on warning`，可用 `--fail-on error` 忽略 warning，或用 `--fail-on note` 更严格。

### 新增

- `BOM001` / `BOM002`：物料值漂移与无法核对。
- `IF003`：上拉电源轨漂移。
- `GEO003`：差分对过孔/层漂移；`GEO004`：差分对含未统计铜箔。
- `CONN001`：连接器普通信号脚的 pin→net 漂移。
- `INT000`：空契约告警。
- 多板工程 `--pcb`；`check` 会按契约 `board` 字段自动选板。
- catalog `derating` 电压降额（全局或单个器件覆盖）。
- 渲染图例自动计算换行后的高度，网络多时不再被裁。

### CI / 文档

- CI 增加 Windows/macOS 3.12 矩阵和 composite Action 自测。
- 三份 fixture 契约重新生成，测试数更新到 166。
