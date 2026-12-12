# 把板鉴接进 CI

板鉴输出两种东西：**退出码**（门禁）和 **SARIF**（GitHub 代码扫描告警）。三种接法，按需要挑。

## 一、30 秒版：在别人的仓库里用

在自己的 GitHub Actions 里加三步。`bj` 零依赖，不用装。

```yaml
name: board-check
on: [pull_request]

permissions:
  contents: read
  security-events: write   # 上传 SARIF 需要

jobs:
  design-contract:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"

      - uses: MorningAndRain/BanJian@v0.8.2
        with:
          project: hardware/board-v2          # 要检查的工程目录
          contract: hardware/contract.json    # 参考板抽出来的契约
          catalog: hardware/parts.json        # 可选，器件耐压表
          sarif: bj.sarif

      - uses: github/codeql-action/upload-sarif@v4
        if: always()                          # 有违规也要上传
        with:
          sarif_file: bj.sarif
```

`MorningAndRain/BanJian@v0.8.2` 是仓库根的 composite action，它只是把
`python3 bj.py check <project> --contract <contract> --sarif <sarif>` 包了一层，
额外参数用 `args:` 传（例如 `args: --only PWR,IF`）；`--only` 写规则号前缀，
可用值为 `PWR`、`IF`、`GEO`、`INT`、`BOM`、`CONN`，写错了会直接以退出码 `2` 失败，不会静默不报。

**锁版本**：本仓库自己的 `ci.yml` 把外部 action 按提交号固定，注释里记着对应的
版本号；你接自己的流水线时同理，`@v4` 这种浮标签哪天被上游改动，构建就跟着变。

**一次上传只能一个 category**：CodeQL Action 不接受「同一个 category 里出现多个 run」，
所以多个板子/多个案例要分成多次 `upload-sarif`，各自给 `category`：

```yaml
      - uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: bj-sarif/case-a.sarif
          category: banjian-case-a
```

## 二、不想让 CI 红着：只要告警

检查到违规时 `bj check` 退出码是 `1`，整个 job 会失败。如果你只想先在 PR 上看到告警，
加 `continue-on-error: true`：

```yaml
      - uses: MorningAndRain/BanJian@v0.8.2
        continue-on-error: true
        with:
          project: hardware/board-v2
          contract: hardware/contract.json
          sarif: bj.sarif
```

告警会出现在 PR 的 **Files changed**（行内）和 **Security → Code scanning** 里，
点开能看到规则说明（`PWR001` 之类的编号），`helpUri` 指回对应案例文档。

SARIF 里的文件路径是「工程目录相对当前目录」再加文件名，所以从仓库根跑 `bj check` 时，
告警能精确落到 PR 里对应文件的那一行；从别的目录跑，路径就对不上了。

## 三、契约漂移门禁

真正容易被绕过的不是板子，是契约本身：把一条电源轨从 `contract.json` 里删掉，
所有检查立刻变绿。用 `bj diff` 挡住：

```yaml
      - name: 契约有没有被改松
        run: python bj.py diff contract-base.json contract.json
```

只有**把约束改松或把契约重基线**才退出 `1`，其余改动正常退出并逐条列出。重点包括：

| 变化 | 例子 |
| --- | --- |
| 删电源轨 | `rails.GND` 整个没了 |
| 改电源轨语义 | `rails.VIN.voltage` 5 → 3.3 或 null；`rails.VIN.ground` false → true |
| 删/改接口线序或成员 | `interfaces.I2C.members.U3.3` 被删，或从 SCL 改成 SDA |
| 上拉有 → 无 | `pullups.SDA: ["R4"]` 变成 `[]` |
| 容差变大 | `width_ratio` 0.9 → 0.7，`skew` 50 → 100 |
| 改几何基线 | `geometry.nets.USB_DP.width` 6 → 3，或长度被改 |
| 几何条目消失 | `geometry.nets.USB_DP` 或 `geometry.pairs.USB` 被删 |
| 改物料值 | `components.U3.value` 被改（它是 catalog 的查找键之一） |

紧容差、加约束、新增条目这些照常放行（但会打印出来，review 时看得见）。

契约还带 `ruleset`（规则语义版本）和 `sources`（参考板源文件哈希）。工具升级导致规则
语义变化时会拒绝旧 `ruleset` 的契约（退出 `2`），这需要重新抽取并审阅，不是配置错误。

## 本地等价命令

CI 里跑的就是这些，本地可以照抄：

```bash
python bj.py demo                                    # 三个案例一次跑完
python bj.py check  board-v2 --contract contract.json --sarif bj.sarif
python bj.py diff   contract-base.json contract.json
```

退出码：`check` 的 `0` / `1` / `2` 分别是通过 / 有违规 / 输入错误；`diff` 的 `1` 代表
「约束被改松或重基线」。

`check` 默认 `--fail-on warning`：warning 和 error 都会让退出码变 `1`；`--fail-on error`
只挡 error，`--fail-on note` 连 note 也挡。PWR003（去耦启发式）和 GEO003（差分对过孔/层
漂移）目前标记为 warning，默认仍然会挡 CI。

## 本仓库自带的 CI

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) 有四个 job：

- `demo`：`python bj.py demo` + `python -m unittest discover -s tests`；
- `compat`：Python 3.8/3.12 的 Linux 矩阵，外加 Windows/macOS 的 3.12；
- `sarif`：三个案例各出一份 SARIF，分三次上传，`category` 分别是 `banjian-case-a/b/c`；
- `action`：用本仓库根目录的 composite action 自测 `action.yml`，并断言 SARIF 文件生成。

案例本来就是「有违规」的样本，所以 `sarif` 和 `action` 里那几步带 `continue-on-error: true`，看的是上传/生成结果而不是退出码。

## 局限

- 板鉴**不铺铜、不改板**，只读工程文件；官方 `D006`（缺地铜）这类需要客户端操作的项，
  板鉴不重复检查。
- 契约是从参考板抽出来的，参考板本身错了，检查就跟着错——先确认参考板是「已验证」的那一版。
- 只认 EasyEDA Pro 工程（`.eprj3`），Altium / KiCad 不读。
