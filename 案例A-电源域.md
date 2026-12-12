# 案例 A：电源域

**一句话**：一块完全合法、官方工具挑不出格式错的板，把 3V3 器件接到了 5V 轨上 —— 板鉴报出来，DRC 不会。

## 两块板

都在 `tests/fixtures/case_a/`，由 `build_design.py` 生成设计输入、再用嘉立创官方
`easyeda-eprj3-skill` 的 `scripts/build.js` 构建成真正的 EasyEDA 专业版工程
（可直接用客户端打开）：

| 目录 | 角色 |
|---|---|
| `reference/` | 参考板，契约从这块板抽 |
| `revb/` | 改版板，注入了三处缺陷 |

电路（9 个元件）：

- `J1` 输入座，`VIN` / `GND`
- `C1` 10uF 输入电容
- `U1` LDO（5 脚），`VIN` 进、`3V3` 出、`EN` 接 `VIN` 自使能、`BYP` 接 `C3`
- `C2` 1uF 3V3 输出电容，`C3` 100nF 旁路电容
- `U2` MCU（3 脚），`VDD` 接 `3V3`，`EN` 经 `R1` 上拉到 `3V3`
- `R1` 10k 上拉，`R2` + `D1` 3V3 指示灯

## 注入的三处

| # | 改动 | 网表上的样子 | 为什么 DRC 不管 |
|---|---|---|---|
| 1 | `U2.1`(VDD) 从 `3V3` 改接 `VIN` | 结构完全合法，`VIN` 多一个焊盘 | 5V 轨接 3.6V 器件是**电气**错，不是**几何/结构**错 |
| 2 | `U2.2`(EN) 与 `R1.2` 一起改接 `GND` | `MCU_EN` 网络消失，`GND` 多两个焊盘 | 使能被人为拉死，板子照样过一切结构检查 |
| 3 | `C2.1` 从 `3V3` 改接 `VIN` | `3V3` 上只剩 LDO 输出和两个电阻 | 少一颗去耦电容不违反任何间距/布线规则 |

三处都是**改网络归属**，不新增、不删减元件引脚，所以「网表结构合法」这一层永远通过。

## 官方工具的结果（两块板都已布线）

| 检查 | rev A 参考板 | rev B 改版板 |
|---|---|---|
| `validate` | 0 errors, 0 warnings | 0 errors, 0 warnings |
| `lint` | 100/100 | 100/100 |
| `netcheck` | OK（原理图↔PCB，22 焊盘） | OK（22 焊盘） |
| `drc` | **0 error**，96/100 | **0 error**，96/100 |

两块板共用同一套布局与走线（各 28 段铜、44 个过孔：焊盘过孔 → 底层逃逸竖线 → 本网络横干线），
差异只在焊盘网络归属。扣掉的 4 分来自 `D006`「板上无铺铜」——本技能按官方约定不生成铺铜
（`docs/ai-layout.md`：*this skill never pours*），所以这条提示对合成夹具恒存在，不是板子缺陷。

说到底：**rev B 的 DRC 和 rev A 一样干净**，官方工具对那三处语义改动一声不吭 —— 这正是本案例要说明的事。

> 合成夹具的说明：这两块板是**程序生成**的（`build_design.py` + 官方 `build.js`），
> 不是从某个人画的真板导出。好处是可复现、改动可枚举，且布线可随网络表重新生成；
> 铺铜需要在 EasyEDA 客户端里做，所以按官方口径记为「未铺铜」，不假装有平面。

## 板鉴的结果

```bash
python bj.py extract tests/fixtures/case_a/reference -o contract.json
python bj.py check   tests/fixtures/case_a/revb \
                     --contract tests/fixtures/case_a/contract.json \
                     --catalog  tests/fixtures/case_a/parts.json
```

```
ERROR PWR001 U2.1（VDD）应接 3V3，实际接 VIN  [pcb\PCB1.epcb2:514]
ERROR PWR002 U2（VDD）额定 3.6V，却挂在 VIN（5V）上  [pcb\PCB1.epcb2:514]
ERROR PWR004 U2.2（EN）应接 MCU_EN，实际接 GND  [pcb\PCB1.epcb2:515]
WARNING PWR003 电源轨 3V3 上没有对地电容（参考板有）  [pcb\PCB1.epcb2:497]
---- 4 处违规：PWR001×1  PWR002×1  PWR003×1  PWR004×1
```

参考板自身跑同一套规则：`---- 契约检查通过（9 个元件 / 3 条电源轨）`，退出码 0。
**零误报**是这个案例的另一半。

## 四条规则

| 规则 | 判据 | 本案例命中处 |
|---|---|---|
| `PWR001` 电源脚挂错轨 | 契约里某个电源脚接的轨，改版后换了 | `U2.1` 3V3 → VIN |
| `PWR002` 电压域超限 | 电源脚所在轨电压 > 器件额定 `maxV` | `U2` 3.6V 挂在 5V |
| `PWR003` 轨去耦缺失（warning） | 电源轨上没有任何对地的电容 | `3V3` 只剩 C2，而 C2 已被挪走 |
| `PWR004` 使能脚连接漂移 | EN/RST 这类脚不再是契约里的那个网络 | `U2.2` MCU_EN → GND |

## 契约从哪来

`bj extract` 干两件事：

1. 从 PCB 抽网表（`PAD_NET` → 位号.焊盘 → 网络）；
2. 从原理图抽**引脚名**——`.esch2` 里引脚名不在 `PIN` 记录上，要顺着
   `COMPONENT → DeviceName.uuid → DEVICE.META.Symbol → SYMBOL 的 ATTR 三连`
   这条链才能拿到 `VDD` / `VOUT` / `EN` 这些名字。

没有第二步，就只知道 `U2.1` 接在 3V3 上，不知道它是电源脚。契约里的
`rails` 也是这么来的：凡是被电源脚名（VDD/VIN/VOUT…）指到的网络就是电源轨。

轨电压优先查器件表，其次从网名猜（`3V3`→3.3、`5V`→5.0），都拿不到就留空、
跳过电压比较——**不猜器件额定值**，额定值必须来自人给的 `parts.json`。

## 复现

```bash
python -m unittest discover -s tests -v      # 11 个用例，含本案例 6 个
```

`tests/test_power_rules.py` 断言：参考板零违规；改版板恰好命中四条、顺序与
焊盘定位（`U2`/`1`/`3V3`→`VIN`）都对得上；契约抽取结果与入库的
`contract.json` 逐字节一致。
