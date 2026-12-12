# 板鉴 · bj

**从一块已验证的参考板里抽出「设计契约」，再检查改版后的板有没有悄悄偏离。**

> 线够不够粗，DRC 会告诉你。**这颗 5V 芯片该不该挂在 3.3V 轨上**，DRC 不知道。
> 板鉴补的就是这一层：电气意图。

参赛话题：`#嘉立创EDA AI生态热身赛`

![案例 C：同一对板，改版板被改坏的铜箔标红](案例C-几何.svg)

## 它解决什么问题

硬件改版最常见的翻车不是布线，是**语义**：

- 5V 轨换了个物料，新料只有 3.6V 耐压，DRC 全绿，上电烧；
- I2C 的 SDA / SCL 上拉接反了——网表结构完全一致，结构检查必然通过，总线起不来；
- 差分对一条线被绕长了 200 mil，线宽从 6 mil 塌到 5 mil——仍在 RULE 下限内，DRC 达标，信号完整性没了。

三件事有同一个根因：**没人记得原始设计意图**。原理图里写着，但没人读得完；改版工程师只看 diff，diff 是绿的。

板鉴反过来做：工程能编译通过，就说明意图大概率在里面。从参考板抽出来，变成可 review、可 git diff 的契约文件，检入仓库，之后每次改版跑一遍。

```
参考板 ──bj extract──▶ 契约 JSON ──人审签入──▶ 仓库
                          │
新板 ──bj check───────────┴──▶ ✗ PWR002 U2 额定 3.6V，却挂在 VIN（5V）上  [DRC 未报]
                               ✗ IF001  U3 的 SCL 接在第 4 脚，参考板是第 3 脚  [DRC 未报]
                               ✗ GEO002 差分对 USB 两条线差 320 mil，参考板 120 mil  [DRC 未报]
```

## 为什么这不是又一个 DRC

| | 典型 DRC / ERC | 板鉴 |
|---|---|---|
| 问的问题 | 线够不够粗、间距够不够、网络连没连上 | 这颗器件该不该在这个电压域、这个上拉该接哪条线、相对参考板偏了多少 |
| 视角 | 单板独立，各查各的 | 参考板 ↔ 新板的差异 |
| 知识来源 | 一套通用规则 | 从你自己的已验证板子里抽 |
| 结果 | 通过 / 不通过 | 带 `文件:行号` 的偏差清单，可进 PR 注释 |

## 安装

零第三方依赖，只要 Python 3.8 或更高版本。

```bash
git clone https://github.com/MorningAndRain/BanJian.git
cd BanJian
python bj.py --version        # bj 0.8.1
```

没有 `pip install` 这一步，也没有虚拟环境要求。Windows、macOS、Linux 上一视同仁（CI 覆盖 Python 3.8/3.12 的 Linux 矩阵，以及 Windows/macOS 的 3.12）。

## 三条命令跑起来

```bash
# 1. 一条命令跑完三个案例，0.1 秒
python bj.py demo

# 2. 从参考板抽契约
python bj.py extract tests/fixtures/case_a/reference -o contract.json

# 3. 拿契约去查改版板
python bj.py check tests/fixtures/case_a/revb \
    --contract tests/fixtures/case_a/contract.json \
    --catalog  tests/fixtures/case_a/parts.json
```

`bj check` 退出码：`0` 通过、`1` 有违规、`2` 用法/输入错误、`3` 板鉴内部错误——可直接当 CI 门禁用。

## 三个可运行案例与预期结果

每个案例入库两份证据：**官方工具的结构检查全过** + **板鉴报出具体违规**。
三个案例的板子都已布线，官方结果为 `validate` 0 错误、`lint` 100/100、`netcheck` 原理图与 PCB 一致（案例 A 22 焊盘、B 29 焊盘、C 33 焊盘）、`drc` 0 error（96/100，扣分项是「未铺铜」提示，参考板与改版板相同）。

### 案例 A：电源域

注入的缺陷：`U2` 的 VDD 从 3V3 改挂 VIN（5V 轨）；`U2` 使能脚改接 GND；3V3 轨上的去耦电容被挪走。

```bash
python bj.py check tests/fixtures/case_a/revb \
    --contract tests/fixtures/case_a/contract.json \
    --catalog  tests/fixtures/case_a/parts.json
```

预期输出（参考板 0 条，退出码 `1`）：

```
ERROR PWR001 U2.1（VDD）应接 3V3，实际接 VIN  [pcb\PCB1.epcb2:514]
ERROR PWR002 U2（VDD）额定 3.6V，却挂在 VIN（5V）上  [pcb\PCB1.epcb2:514]
ERROR PWR004 U2.2（EN）应接 MCU_EN，实际接 GND  [pcb\PCB1.epcb2:515]
WARNING PWR003 电源轨 3V3 上没有对地电容（参考板有）  [pcb\PCB1.epcb2:497]
---- 4 处违规：PWR001×1  PWR002×1  PWR003×1  PWR004×1
```

详见 [案例A-电源域.md](案例A-电源域.md)。

### 案例 B：I2C 接口

注入的缺陷：`U3` 上 SDA / SCL 对调；`U4` 的 SCL 脚短接到 GND；`R4` 的上拉从 SDA 挪到 SCL。

```bash
python bj.py check tests/fixtures/case_b/revb \
    --contract tests/fixtures/case_b/contract.json
```

预期输出（参考板 0 条，退出码 `1`）：

```
ERROR IF001  U3 的 SCL 接在第 4 脚，参考板是第 3 脚  [pcb\PCB1.epcb2:507]
ERROR IF001  U4 不再接在 I2C 的 SCL 线上（参考板接第 3 脚，该脚现在接 GND）  [pcb\PCB1.epcb2:498]
ERROR IF001  U3 的 SDA 接在第 3 脚，参考板是第 4 脚  [pcb\PCB1.epcb2:508]
ERROR IF002  R4 的上拉从 SDA 挪到了 SCL  [pcb\PCB1.epcb2:485]
---- 4 处违规：IF001×3  IF002×1
```

详见 [案例B-接口.md](案例B-接口.md)。

### 案例 C：几何与差分对

注入的缺陷：差分对 `USB_DP` / `USB_DN` 长度差从 120 mil 拉到 320 mil；`USB_DP` 线宽从 6 mil 塌到 5 mil（仍在 RULE 的 5 mil 下限内）。

```bash
python bj.py check tests/fixtures/case_c/revb \
    --contract tests/fixtures/case_c/contract.json
```

预期输出（参考板 0 条，退出码 `1`）：

```
ERROR GEO001 USB_DP 的线宽从参考板的 6 mil 塌到 5 mil，低于 90% 容差  [pcb\PCB1.epcb2:590]
ERROR GEO002 差分对 USB 的两条线差 320 mil（参考板差 120 mil，容差 50 mil）  [pcb\PCB1.epcb2:593]
---- 2 处违规：GEO001×1  GEO002×1
```

几何类违规还能出对照图：先用 `bj render` 生成 SVG，上面是参考板、下面是改版板，被改坏的铜箔标红。

详见 [案例C-几何.md](案例C-几何.md)。

### 一条命令验证全部

```bash
python bj.py demo                                    # 三案例汇总，退出码 0
python -m unittest discover -s tests                 # 166 个用例
```

`bj demo` 预期输出：

```
案例 A 电源域       参考板 0 条   改版板 4 条（PWR001×1  PWR002×1  PWR003×1  PWR004×1）
案例 B 接口        参考板 0 条   改版板 4 条（IF001×3  IF002×1）
案例 C 几何        参考板 0 条   改版板 2 条（GEO001×1  GEO002×1）
---- 三个案例全部符合预期，用时 0.1 秒
```

## 立项验收表

| # | 验收项 | 现状 |
|---|---|---|
| 1 | clone 后零依赖、一条命令 60 秒跑完三案例 | ✅ `bj demo` 0.1 秒 |
| 2 | 三案例官方结构检查全过，板鉴各报 ≥1 条高严重度 | ✅ 案例 A / B / C |
| 3 | 网表与官方实现 100% 一致 | ✅ 6 焊盘 / 3 网络逐项相同 |
| 4 | 契约是可 git diff 的纯文本 | ✅ JSON，随代码进仓库 |
| 5 | GitHub Action 在 PR 上输出 SARIF annotation | ✅ CI 三条独立上传，Code Scanning 出 10 条告警 |
| 6 | 合法变体（换封装 / 挪器件 / 加测试点）0 误报 | ✅ `tests/fixtures/variant/`，官方四项全绿 + 板鉴 0 报 |
| 7 | 解析器遇未知 type 直接失败，而非静默跳过 | ✅ `KNOWN_TYPES` 白名单 65 种，未知即抛错 |

第 7 条是刻意的：**宁可报错，不要给假绿灯。**

更细的现状、契约格式与路线图见 [项目说明.md](项目说明.md)。

## 接进 GitHub Actions

```yaml
- uses: MorningAndRain/BanJian@main   # 建议发布后锁到 tag 或 commit SHA
  with:
    project: tests/fixtures/case_a/revb
    contract: tests/fixtures/case_a/contract.json
    catalog: tests/fixtures/case_a/parts.json   # 可选
    sarif: bj.sarif

- uses: github/codeql-action/upload-sarif@v4
  if: always()
  with:
    sarif_file: bj.sarif
```

Action 只负责跑 `bj check` 并生成 SARIF；上传是单独一步，这样失败策略和权限都由你的 workflow 决定。PR 上直接看到行内告警。完整用法（含权限、失败策略、只跑单族规则）见 [CI接入说明.md](CI接入说明.md)。

## 与官方工具的关系

板鉴建在嘉立创 EDA 官方开源工具之上，两者查的不是一层：

- **官方负责「文件对不对」**：格式合法、结构一致、DRC 达标；
- **板鉴负责「意图还在不在」**：电压域、接口线序、相对参考板的几何约束。

解析器与官方实现逐条对拍：32 个记录文件、11 433 条记录，逐条序列 0 差异，8 个工程索引全部可打开。详见 [对拍与兼容性说明.md](对拍与兼容性说明.md)。

## 文档

| 文档 | 内容 |
|---|---|
| [项目说明.md](项目说明.md) | 定位、现状、契约格式、案例、验收表、路线图 |
| [使用说明.md](使用说明.md) | 在嘉立创EDA专业版里从存文件夹到跑通命令的完整流程 |
| [CI接入说明.md](CI接入说明.md) | GitHub Action、SARIF、权限与失败策略 |
| [对拍与兼容性说明.md](对拍与兼容性说明.md) | 与官方解析器的对拍方法与结果、误报回归 |
| [案例A-电源域.md](案例A-电源域.md) | 电源域案例的复现步骤与证据 |
| [案例B-接口.md](案例B-接口.md) | 接口案例的复现步骤与证据 |
| [案例C-几何.md](案例C-几何.md) | 几何案例的复现步骤与证据 |

## 参赛话题

`#嘉立创EDA AI生态热身赛`

## 许可

[MIT](LICENSE) © 2026 MorningAndRain
