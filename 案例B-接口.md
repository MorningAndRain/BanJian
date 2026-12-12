# 案例 B：I2C 接口

一句话：**参考板和改版板的官方结构检查完全一样（都过），但改版板把 SDA/SCL 接反了、
把上拉挪到了另一根线上——板鉴报出三处线序漂移和一处上拉漂移。**

## 两块板

同一套设计输入生成两块板，只有三处网络连接不同：

| 位号 | 器件 | 这块板上的角色 |
|---|---|---|
| `U1` | `MCU_3V3` | I2C 主机，`3:SCL`、`4:SDA`，另有 `5:IRQ` |
| `U3` | `TMP112` | I2C 温度传感器，`3:SCL`、`4:SDA`，`2:ADDR` |
| `U4` | `24C02` | I2C EEPROM，`3:SCL`、`4:SDA`，`2:WP` |
| `R3` / `R4` | 4.7k | SCL / SDA 上拉到 3V3 |
| `R5` | 10k | IRQ 上拉 |
| `J1` / `J2` | 2 针排针 | 电源输入 / IRQ 引出 |
| `C1` / `C2` | 100nF / 10uF | 3V3 去耦 |

两块板都由 `tests/fixtures/case_b/build_design.py` 生成（公共布线器在
`tests/fixtures/gen_board.py`），再交给官方 `easyeda-eprj3-skill` 的 `build.js`
渲染成 `.eprj3` 工程：10 个元件、34 段铜、58 个过孔，单面板布线、无铺铜。

## 注入的三处

| # | 改版板做了什么 | 为什么结构检查抓不到 |
|---|---|---|
| 1 | `U3` 的 `3`/`4` 脚对调：SCL↔SDA | 网表依然合法，只是这根线接到了错误的脚 |
| 2 | `U4.3`（SCL）直接短到 GND | 短路测试点/ESD 器件在电气上完全合法 |
| 3 | `R4` 的上拉从 SDA 挪到 SCL | 总线上仍然「有上拉」，只是 SDA 失去了上拉 |

ERC 比对的是「原理图意图 == PCB 实现」，两块板各自内部都自洽；DRC 系列只查几何
（间距、线宽、未布线、阻焊、铜箔）。**没有任何官方检查知道「U3 的第 3 脚本该是 SCL」。**

## 官方工具的结果（两块板都已布线）

| 检查 | rev A | rev B |
|---|---|---|
| `validate` | 0 errors, 0 warnings | 0 errors, 0 warnings |
| `lint` | 100/100 | 100/100 |
| `netcheck` | OK（29 焊盘） | OK（29 焊盘） |
| `drc` | 96/100，0 error，1 warning | 96/100，0 error，1 warning |

唯一的 warning 是 D006「未铺铜」——本技能按官方约定不生成铜箔，参考板与改版板
同样扣这 4 分，与案例 A 一致。

## 板鉴的结果

参考板自检：

```
$ python bj.py check tests/fixtures/case_b/reference \
                    --contract tests/fixtures/case_b/contract.json
---- 契约检查通过（10 个元件 / 2 条电源轨 / 1 条接口）
```

改版板：

```
$ python bj.py check tests/fixtures/case_b/revb \
                    --contract tests/fixtures/case_b/contract.json
ERROR IF001  U3 的 SCL 接在第 4 脚，参考板是第 3 脚  [pcb\PCB1.epcb2:507]
ERROR IF001  U4 不再接在 I2C 的 SCL 线上（参考板接第 3 脚，该脚现在接 GND）  [pcb\PCB1.epcb2:498]
ERROR IF001  U3 的 SDA 接在第 3 脚，参考板是第 4 脚  [pcb\PCB1.epcb2:508]
ERROR IF002  R4 的上拉从 SDA 挪到了 SCL  [pcb\PCB1.epcb2:485]
---- 4 处违规：IF001×3  IF002×1
```

参考板零误报；改版板把三处注入全部报出来，且每条都落在具体焊盘的行号上。

## 三条规则

| 规则 | 查什么 | 判定方式 |
|---|---|---|
| `IF001` 线序/成员漂移 | 契约里某颗芯片在某根总线线上的脚位 | 脚号不同 → 换脚；整颗芯片掉线 → 掉线；多出成员 → 多余 |
| `IF002` 上拉归属漂移 | 每根线该有哪颗上拉 | 缺失 / 多出 / 从另一根线挪过来 |
| `IF003` 上拉电源轨漂移 | 上拉电阻接的电源轨 | 同一根线、同一颗上拉，但电源从 3V3 改到 5V |

上拉电阻的识别：**一端接在非地电源轨、另一端接在这根信号线上、位号以 `R` 开头**。
`IF001` 会跳过所有上拉电阻，避免把「上拉挪线」重复报成「电阻多接了一路」。

## 契约从哪来

`bj extract` 从参考板自动抽出这一段（人审后签入）：

```json
"interfaces": {
  "I2C": {
    "type": "i2c",
    "lines":   { "SCL": "I2C_SCL", "SDA": "I2C_SDA" },
    "members": {
      "R3": { "2": "SCL" }, "R4": { "2": "SDA" },
      "U1": { "3": "SCL", "4": "SDA" },
      "U3": { "3": "SCL", "4": "SDA" },
      "U4": { "3": "SCL", "4": "SDA" }
    },
    "pullups": { "SCL": ["R3"], "SDA": ["R4"] }
  }
}
```

抽取靠两件事：网名里的角色（`I2C_SCL` / `I2C_SDA`）+ 原理图引脚名（`SCL` / `SDA`）。
角色集合能对上 `i2c` / `spi` / `uart` 三种模板，凑不齐两种角色的网络不会生成接口。

## 复现

```bash
python tests/fixtures/case_b/build_design.py                    # 重新生成设计输入
node <easyeda-eprj3-skill>/build.js --dir <out> \
     --design tests/fixtures/case_b/design-revb.json --force    # 渲染成 .eprj3
python bj.py check tests/fixtures/case_b/revb \
                    --contract tests/fixtures/case_b/contract.json
python -m unittest tests.test_interface_rules -v
```

## 局限（写清楚，不藏着）

- 总线识别依赖**网名约定**（`I2C_SCL` 这种前缀+角色）。网名起得随意就抽不出来，
  这时需要手写契约里的 `interfaces`——契约本来就过人审。
- 角色表只覆盖 `SCL/SDA`、`SCK/MOSI/MISO/CS`、`TX/RX`；SPI 的多片选（`CS1`/`CS2`）
  目前会被当成同一根 `CS`。
- 只判断连接关系，不判断时序、电平、地址冲突——那是后面里程碑的事。
- 上拉只认「电阻 + 一端在电源轨」；用电源芯片内部上拉或串联电阻分压的结构会漏。
