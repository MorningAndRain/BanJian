# 案例 C：PCB 几何

一句话：**参考板和改版板的官方 DRC 都是 0 error，可改版板把差分对的一根线走了个 U 形、
又把另一根从 6mil 缩到 5mil——板鉴按参考板的实测值报出两处几何漂移。**

## 两块板

电路完全沿用案例 B（3V3、I2C 的 MCU + 传感器 + EEPROM、IRQ 引出），只加一条直连的
USB 差分对：

| 位号 | 器件 | 这块板上的角色 |
|---|---|---|
| `J3` / `J4` | 2 针排针 | USB 输入 / 输出，`1:USB_DP`、`2:USB_DN` |
| 其余 10 个 | 与案例 B 相同 | 电源、I2C、IRQ |

两块板都由 `tests/fixtures/case_c/build_design.py` 生成——它复用案例 B 的
`PARTS` / `FOOTPRINTS`，在 `tests/fixtures/gen_board.py` 的公共布线器上追加两个排针，
再对生成的 design 做后处理：声明 `pcb.rules.trackWidth = 5`，把差分对收窄到 6mil；
改版板再把 `USB_DP` 压到 5mil，并让 `USB_DN` 多绕 200mil。

官方 `build.js` 渲染后：12 个元件、rev A 40 段铜 66 过孔、rev B 44 段铜 66 过孔
（多出的 4 段就是那个 U 形），单面板布线、无铺铜。

## 注入的两处

| # | 改版板做了什么 | 为什么 DRC 抓不到 |
|---|---|---|
| 1 | `USB_DP` 线宽 6mil → 5mil | 5mil 仍在 RULE 的 `trackWidth = 5` 下限内，D002 判据是 `max(minTrack, netWidths)`（`scripts/lib/drc.js:336`） |
| 2 | `USB_DN` 绕一段 U 形，差分对长度差 120 → 320mil | DRC 没有任何一条规则看「同一条差分对的两根线长度差」，它只逐条走线判间距/线宽 |

两条都写在同一块板上，官方四项检查照样全过——**因为 5mil 是合法的、绕线也不违反任何
间距规则**。欠考虑的是设计意图：这对线是差分对，参考板按 6mil、120mil 失配走的。

## 官方工具的结果（两块板都已布线）

| 检查 | rev A | rev B |
|---|---|---|
| `validate` | 0 errors, 0 warnings | 0 errors, 0 warnings |
| `lint` | 100/100 | 100/100 |
| `netcheck` | OK（33 焊盘） | OK（33 焊盘） |
| `drc` | 96/100，0 error，1 warning | 96/100，0 error，1 warning |

唯一的 warning 仍是 D006「未铺铜」，与案例 A / B 同口径：本技能按官方约定不铺铜，
参考板与改版板各扣同样 4 分。

## 板鉴的结果

参考板自检：

```
$ python bj.py check tests/fixtures/case_c/reference \
                    --contract tests/fixtures/case_c/contract.json
---- 契约检查通过（12 个元件 / 2 条电源轨 / 1 条接口）
```

改版板：

```
$ python bj.py check tests/fixtures/case_c/revb \
                    --contract tests/fixtures/case_c/contract.json
ERROR GEO001 USB_DP 的线宽从参考板的 6 mil 塌到 5 mil，低于 90% 容差  [pcb\PCB1.epcb2:590]
ERROR GEO002 差分对 USB 的两条线差 320 mil（参考板差 120 mil，容差 50 mil）  [pcb\PCB1.epcb2:593]
---- 2 处违规：GEO001×1  GEO002×1
```

参考板零误报；改版板把两处注入都报在具体铜箔记录的行号上。

## 看图

`bj render` 把两块板画进一张 SVG：走线与焊盘按网络着色（地网统一灰）、违规网络
（`GEO001` 的 `USB_DP`、`GEO002` 的 `USB_DP`/`USB_DN`）用红色加粗重描一遍，
顶部一条结论，底部是配色图例。参考板在上、改版板在下，一眼能看出改版板那条 U 形绕线。

![案例 C：参考板与改版板的铜箔对照](案例C-几何.svg)

```bash
python bj.py render tests/fixtures/case_c/reference tests/fixtures/case_c/revb \
       --contract tests/fixtures/case_c/contract.json \
       -o 案例C-几何.svg \
       --verdict "官方 validate / lint / netcheck / drc 全绿 · 板鉴 2 条违规"
```

图由标准库拼字符串生成，不引第三方渲染器：SVG 是纯文本，可以进 git、能在 GitHub
页面上直接显示，改版后 `git diff` 也能看出哪几段铜箔动了。

## 四条规则

| 规则 | 查什么 | 判定方式 |
|---|---|---|
| `GEO001` 线宽塌陷 | 契约里某个网络的最小线宽 | 改版后 < 参考板线宽 × `width_ratio`（默认 0.9）即违规 |
| `GEO002` 差分对不等长 | 同一对差分线的长度差 | 改版长度差 − 参考板长度差 > `skew`（默认 50 mil）即违规 |
| `GEO003` 差分对过孔/层漂移（warning） | 差分对每根线的过孔数与走线层 | 过孔比参考板多，或层集合变了即违规 |
| `GEO004` 差分对含未统计铜箔 | 差分对是否用了 POLY/ARC/POUR/FILL | 当前统计只支持 LINE/VIA，出现其它带网铜箔即告警 |

`GEO001` 拿的是**每网最窄一段**的线宽：一根网里混着 10mil 干线和 6mil 的差分段，
契约记 6mil，改版把细的那段再压到 5mil 就会被抓到，而不是被平均数糊过去。
`GEO002` 比的是「相对参考板恶化了多少」，不是绝对相等——参考板自己就有 120mil
失配（两条干线不在同一 y），改版只要没把这个差距拉大就不会报。
`GEO003` 只查差分对：3V3/GND 这类大网重新布线时过孔数会自然变化，查了会误报。
`GEO004` 也是差分对专用：如果差分线用 `POLY`/`ARC`/`POUR`/`FILL` 承载，板鉴的量长
只认 `LINE`/`VIA`，此时不会给一个偏小的假长度，而是直接告警；参考板抽契约时遇到这种
情况会直接失败，要求先改成可量测的走线。

## 契约从哪来

`bj extract` 从参考板的 `LINE` / `VIA` 记录里量出来（人审后签入）：

```json
"geometry": {
  "tolerances": { "width_ratio": 0.9, "skew": 50.0 },
  "nets": {
    "3V3":    { "width": 10, "length": 3710.0, "vias": 18, "layers": [1, 2] },
    "GND":    { "width": 10, "length": 4750.0, "vias": 18, "layers": [1, 2] },
    "I2C_SCL":{ "width": 10, "length": 1850.0, "vias": 8,  "layers": [1, 2] },
    "I2C_SDA":{ "width": 10, "length": 1830.0, "vias": 8,  "layers": [1, 2] },
    "IRQ":    { "width": 10, "length": 2880.0, "vias": 6,  "layers": [1, 2] },
    "USB_DP": { "width": 6,  "length": 1400.0, "vias": 4,  "layers": [1, 2] },
    "USB_DN": { "width": 6,  "length": 1520.0, "vias": 4,  "layers": [1, 2] }
  },
  "pairs": { "USB": { "P": "USB_DP", "N": "USB_DN" } }
}
```

差分对按网名后缀识别：`*_DP` / `*_P` 记作正端，`*_DN` / `*_N` 记作负端，同前缀成对。
长度是同一网络所有 `LINE` 段长之和，线宽取其中最小值。

## 复现

```bash
python tests/fixtures/case_c/build_design.py                    # 重新生成设计输入
node <easyeda-eprj3-skill>/build.js --dir <out> \
     --design tests/fixtures/case_c/design-revb.json --force    # 渲染成 .eprj3
python bj.py check tests/fixtures/case_c/revb \
                    --contract tests/fixtures/case_c/contract.json
python bj.py render tests/fixtures/case_c/reference tests/fixtures/case_c/revb \
                    --contract tests/fixtures/case_c/contract.json -o 案例C-几何.svg
python -m unittest tests.test_geometry_rules tests.test_render -v
```

## 局限（写清楚，不藏着）

- 只量 `LINE`（走线）与 `VIA`（过孔）两类记录；铜皮、焊盘内的连接、器件内部路径不计入长度。
- 差分对靠**网名约定**（`USB_DP` / `USB_DN`）。网名起得随意就抽不出对子，需要手写契约。
- 容差是契约里的常量（0.9 / 50mil），不是从一批参考板里学出来的统计分布。
- 不判参考平面、层叠、阻抗——这些要读 `LAYER` / `RULE` 记录，属于后面里程碑的事。
- 图只画板框、焊盘、走线、过孔四样；丝印、铜皮、内层、阻焊都不画。
- 只报告偏差，不改板：怎么绕回来是工程师的决定。
