<div align="center">

# 🏛️ 中国历史工具集

**把任意年份对应到中国朝代 / 年号 / 历史时期, 反向亦可。**

[中文](README.zh.md) · [English](README.md) · [在线文档](https://songshgeolab.github.io/chinese_history_toolkits/zh/)

[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.13-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)
[![Docs](https://img.shields.io/badge/docs-mkdocs--material-purple)](https://songshgeolab.github.io/chinese_history_toolkits/zh/)
[![Tests](https://img.shields.io/badge/tests-103%20passing-brightgreen)]()
[![Doc coverage](https://img.shields.io/badge/docstrings-100%25-brightgreen)]()

</div>

---

轻量、强类型的中国历史纪年 Python API: 按名称或按年份查询任意 年号 / 朝代 / 历史时期, 覆盖旧石器时代至清。

## ✨ 特性

- 🔁 **双向查询** —— 名称 → 起止年份; 年份 → 多个并行政权列表。
- 🪨 **完整时间线** —— 旧石器 / 新石器 史前段一直到清。
- 📚 **数据源可选** —— 上古纪年是真实的学术分歧, 由你选择信任哪个: 上海图书馆、夏商周断代工程、万国鼎《中国历史纪年表》。
- 🧭 **同名消歧** —— 重名政权各归其位（`夏(窦建德)` ≠ 上古 `夏`）; 年号有歧义时报错而非瞎猜。
- 🌐 **支持别名** —— 传入 `aliases={"新石器": {"Neolithic", "Neo"}}` 即可识别外文输入。
- ⚡ **轻量** —— 运行时仅依赖 `pandas`; 数据随包分发, 不需要联网。

## 🚀 快速开始

```bash
# 从 PyPI 安装 —— 发布包名是 `chinese_history_toolkits`
pip install chinese_history_toolkits

# 或从源码
git clone https://github.com/SongshGeoLab/chinese_history_toolkits.git
cd chinese_history_toolkits
uv sync --all-extras
```

> **注意** —— PyPI 发布名是 `chinese_history_toolkits`（比较啰嗦）, 但**导入名是短缩写 `chhiskit`**, 日常使用更顺手。

```python
import chhiskit

# 名称 → 年份
chhiskit.get_age_from_cultural_period("康熙")                              # → (1662.0, 1722.0)
chhiskit.get_age_from_cultural_period("唐", level="dynasty")               # → (618.0, 907.0)
chhiskit.get_age_from_cultural_period("新石器", level="epoch")             # → (-10000.0, -2070.0)

# 年份 → 所有匹配政权（多个匹配是常态 —— 三国、隋末等）
[m.dynasty_id for m in chhiskit.get_cultural_periods_from_year(250)]
# → ['三国', '吴', '蜀', '魏']

# BP 纪年（碳十四惯例, 1950 为参考点）
chhiskit.get_age_from_cultural_period("商", level="dynasty", anno_domini=False)
# → (3550.0, 2996.0)

# 外文别名
chhiskit.get_age_from_cultural_period(
    "Neolithic", level="epoch",
    aliases={"新石器": {"Neolithic", "Neo"}},
)
# → (-10000.0, -2070.0)
```

## 📚 选择编年体系

学界对上古纪年存在分歧 —— **这是真实的学术分歧, 不是数据错误** —— 所以本库让你自己选,
而不是替你裁决:

```python
chhiskit.get_age_from_cultural_period("夏", level="epoch")                 # → (-2070.0, ...)  夏商周断代工程（默认）
chhiskit.get_age_from_cultural_period("夏", level="epoch", source="shl")   # → (-1989.0, ...)  上海图书馆
chhiskit.get_age_from_cultural_period("夏", level="epoch", source="wgd")   # → (-2100.0, ...)  万国鼎 1956

chhiskit.set_default_source("shl")   # 也可以一次性设定偏好
chhiskit.list_sources()              # 查看每个源的覆盖范围
```

数据源叠加在底表之上, 它没有的条目会回落底表; 若你指名的源对某条目无话可说, 会**发出警告**
而不是默默把别处的数字冠以该源之名返回。详见 **[数据源](docs/doc/sources.zh.md)**。

## 📖 文档

| | |
|---|---|
| 📖 **[快速开始](docs/doc/quick-start.zh.md)** | 安装 + 第一次查询, 五分钟 |
| 📚 **[API 参考](docs/doc/api-reference.zh.md)** | 每一个参数, 配实例 |
| 🗺️ **[历史时期参考表](docs/doc/epochs.zh.md)** | `EPOCH_MAP` + `PREHISTORIC_EPOCHS` |
| 🕰️ **[数据源](docs/doc/sources.zh.md)** | 各源分歧一览与选择方法 |

本地构建文档:

```bash
make docs       # http://127.0.0.1:8000 实时预览
make docs-build # 静态构建
```

## 🧪 开发

```bash
make test                       # pytest
pre-commit run --all-files      # black + ruff + flake8 + mypy + interrogate
make tox                        # Python 3.10–3.13 矩阵
```

`tests/test_dynasties.py` 是行为可执行规约 —— 125 个用例, 一个行为族一个 class, 每个用例有 docstring 说明它 pin 什么。

随包分发的数据如何生成、审计与复现, 面向维护者的说明见 [`data/dynasties/readme.md`](data/dynasties/readme.md)。

## 📄 数据来源

| 来源 | 用于 |
|---|---|
| [上海图书馆开放数据平台](https://data.library.sh.cn/dynasty/) | 底表 —— 朝代 / 年号 / 帝王 |
| 夏商周断代工程 (2000) | 上古纪年（`source="xsz"`, 默认） |
| 万国鼎《中国历史纪年表》(中华书局, 1956) | 国号 / 朝代起讫（`source="wgd"`） |

对上游数据的每一处改动都逐行记录在 [`dynasty_drops.md`](data/dynasties/dynasty_drops.md), 并附回源记录的链接。

## 🤝 贡献

欢迎 PR。请确保:

1. `pre-commit run --all-files` 与 `make test` 都通过。
2. 新行为对应新测试用例, 在 `tests/test_dynasties.py` 中添加, 用 docstring 说明它 pin 什么。
3. 要动数据? 见 [`data/dynasties/readme.md`](data/dynasties/readme.md) —— 重新生成的产物随改动一同提交, diff 本身就是审计记录。

## 📜 License

MIT —— 见 [LICENSE](LICENSE)。

## 👤 作者

**SongshGeo** · [GitHub](https://github.com/SongshGeo) · [个人主页](https://cv.songshgeo.com/)
