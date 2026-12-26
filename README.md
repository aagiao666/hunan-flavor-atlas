# 湘味寻踪 · 湖南家乡美食地图

> 基于本地开源向量模型与可选本地大模型，构建“贴口味、讲性价比、保留家乡风土”的湖南美食地图。
> 让推荐理由可解释、地址价格可核验、模型输出可审计，避免把家乡味道做成千篇一律的网红流水推荐。

[![Python](https://img.shields.io/badge/Python-3.10%2B-3572A5.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.137-009688.svg)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/license-MIT%20%2B%20CC%20BY--NC--SA%204.0-lightgrey.svg)](LICENSE)

## 一眼看懂

- **数据集**：100 条湖南美食记录，覆盖 14 个市州、17 个品类；包含名称、详细地址、参考人均/份价、八维风味、口味标签、招牌、场景、本地真实度、网红化指数、风土背景、来源与核验状态。
- **推荐**：本地 BGE 中文向量（`bge-small-zh-v1.5`，ONNX int8）+ 八维口味余弦 + 同品类价格比 + 本地真实度软排序；支持硬约束筛选、可解释理由、消融对照。
- **地图**：ECharts 湖南地图，100 个点位可筛选、点击查看详情；4 条预置主题路线 + 自定义 nearest-neighbor 路线；支持导出路线 JSON。
- **人文与幻觉**：本地开源 LLM（Ollama / OpenAI 兼容端点，可选）+ 证据模板；输出后逐项审计数字、价格、地址、历史、评分、隐私、绝对化措辞；有核验台记录人工核验。
- **评估**：16 条锁定约束查询 + 8 条城市级口味查询的课程自标注代理评估，7 种方法对照；30 条人工构造的规则层幻觉压力测试；全部结果可复现。

> **必须如实披露的交付状态**
> 1. 100 条记录来自公开资料与地方饮食常识的课程样例整理，**不是从大众点评/美团批量抓取的实时数据**；每条都保留 `evidence_note` 与来源说明。
> 2. 截至本次交付，**100 条地址/价格/口味均为“待人工核验”，`human_verified=0`，`address_checked / price_checked / flavor_checked` 均为 false**。提交前务必按 [docs/data_collection_and_verification.md](docs/data_collection_and_verification.md) 的核验流程补做人工核验，不能把课程样例当作实地事实。
> 3. 当前验证环境**未运行本地 LLM**。页面会诚实显示“证据模板 / 本地 LLM 未连接”，所有“幻觉审计”数字来自人工构造的规则压力测试，**不是真实 LLM 输出的准确率**。本地 LLM 实测步骤见 [docs/method_and_llm.md](docs/method_and_llm.md)。
> 4. 评测相关性由课程小组自标注，是小样本代理评估，不是正式用户研究，也不是平台销量或评分的真值。

## 快速运行

环境：Windows / macOS / Linux，Python 3.10+（在 Python 3.14.5 上验证），Node 仅用于可选的 JS 语法检查。

```powershell
cd hunan-flavor-atlas

python -m venv .venv
.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# 可选：如果 models/bge-small-zh-v1.5/onnx/model_quantized.onnx 不存在，再下载
python scripts/download_model.py

python app.py
# 打开 http://127.0.0.1:8000
```

- Windows 用户在安装依赖后也可以直接双击项目根目录的 `run.bat` 启动；`run.sh` 供 macOS/Linux 使用。本课程提交包已内置约 23MB 的本地 BGE 模型，不需要重新下载。
- 端口可用环境变量 `HUNAN_PORT` 修改；也可以 `uvicorn app:app --host 127.0.0.1 --port 8000`。
- 模型缺失时服务仍可启动，会**自动回退到内置字符 n-gram 哈希向量**，页面会明确标注“哈希回退”，不会悄悄换算法。
- 本项目不依赖 GPU，也不需要联网推理；嵌入模型与前端依赖都在本地。

### 可选：接入本地开源 LLM（生成人文介绍）

推荐用 Ollama（需另行安装）：

```powershell
ollama pull qwen2.5:7b
$env:HUNAN_OLLAMA_MODEL = "qwen2.5:7b"   # 可选；不设则自动选已拉取的模型
python app.py
```

也支持 OpenAI 兼容端点（vLLM / LM Studio 等）：

```powershell
$env:HUNAN_LLM_BASE_URL = "http://127.0.0.1:8000/v1"
$env:HUNAN_LLM_MODEL = "qwen2.5-7b-instruct"
python app.py
```

LLM 不可用、超时或输出未通过证据审计时，系统自动回退到**证据模板**并给出原因；不会为了“看起来像大模型”而隐藏回退。

### 可选：重新跑评估

```powershell
python evaluation/evaluate.py
# 或只跑排序对比、不跑幻觉样例
python evaluation/evaluate.py --no-audit
```

输出在 `evaluation/results/`。当前结果详见 [reports/experiment_report.md](reports/experiment_report.md)。

### 可选：运行自动化测试

```powershell
python -m unittest discover -s tests -v   # 25 条：数据、推荐、规则审计、API 与前端静态资源
node --check web/app.js                   # 可选：前端 JS 语法检查
```

本环境实际运行结果：25 条测试全部通过；未做真实浏览器截图回归（无头 Edge 在课程沙箱内启动不稳定），因此 Web 界面以接口测试与静态资源检查为主，另有 `artifacts/map_preview.png` 作为静态地图结果。

## 推荐使用流程

1. **寻味**：输入自然语言偏好（如“一个人 早餐 米粉 香辣 不要太油 25元以内 不要网红”），或直接调城市/品类/场景/预算/辣度滑杆与权重。
2. **看理由**：每张结果卡显示综合分以及语义、口味、性价比、本地真实度四个子分与文字理由；可查看八维口味、价格说明、风土背景与核验状态。
3. **锁路线**：把喜欢点位加入“本次行程”，地图页生成路线（按距离最近排序；可切换起点/顺序），并导出 `tour_route.json`。
4. **生成人文介绍**：在“风土与责任”页选择点位，让本地 LLM 生成或先用证据模板生成；输出会经过规则审计，并逐条展示命中的风险与依据。
5. **人工核验**：在点位详情里打开“人工核验台”，勾选已核对的事实、填入核验人与证据说明；只应记录真实完成的核验，提交后写入 `data/verification_log.jsonl` 并更新状态芯片。
6. **对照实验**：在“评估”页看宽候选与锁定约束两套指标；报告页给出解释与局限，而不是只报一个好看的数字。

## 目录结构

```text
hunan-flavor-atlas/
├─ app.py                         FastAPI 应用、API、静态资源、核验/审计/评估汇总
├─ core/
│  ├─ config.py                   路径、城市、品类、八维风味、权重、LLM 默认配置
│  ├─ data_loader.py              数据加载、验证日志合并、PII 扫描、文档拼接
│  ├─ profile.py                  中文口味/预算/场景/避免网红解析为结构化画像
│  ├─ embeddings.py               本地 BGE ONNX 向量 + 哈希回退
│  ├─ recommender.py              约束、语义/口味/性价比/本地度打分、可解释理由
│  ├─ route.py                    路线排序与距离估算
│  ├─ llm.py                      Ollama / OpenAI 兼容连接器
│  ├─ culture.py                  证据模板与严格受约束的 LLM 人文介绍
│  └─ hallucination.py            规则+语料证据审计器
├─ web/                           单页前端（无构建步骤）
│  ├─ index.html · app.js · styles.css
│  ├─ vendor/echarts.min.js       ECharts 5.5.1（本地）
│  └─ assets/hunan.json · foods/  湖南 GeoJSON 与 13 类本地菜品 SVG
├─ data/                          100 条数据集、城市表、路线、最小化 JSON
├─ models/bge-small-zh-v1.5/      本地量化 ONNX 模型
├─ scripts/                       数据集构建、模型下载、饮食插画、地图预览生成
├─ evaluation/                    评估脚本、测试集、人工幻觉样例、结果
├─ docs/                          数据核验、方法与 LLM、评估方案、参考文献
├─ reports/                       对照实验报告
├─ submission/                    课程提交包（清单、副本、地图预览与演示数据）
├─ outputs/                       可直接打开的离线地图预览与路线数据
├─ tests/                         接口级冒烟测试脚本
└─ requirements.txt · LICENSE · .gitignore
```

## 主要接口

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/health` | 数据量、嵌入后端、模型状态、LLM 是否可用 |
| GET | `/api/foods` | 分页/搜索/城市/品类/类型/核验状态筛选 |
| POST | `/api/recommend` | 自然语言或结构化偏好 → 带约束、解释和子分的推荐 |
| POST | `/api/route` | 选择点位 → 可解释路线与顺序 |
| GET | `/api/routes` | 4 条预置主题路线 |
| POST | `/api/intro` | 人文介绍（LLM 或证据模板）→ 审计结果 |
| POST | `/api/audit` | 任意文本对照选中记录（或全库）做证据审计 |
| POST | `/api/verify/{food_id}` | 人工核验留痕（要求核验人、证据与至少一项已核事实） |
| GET | `/api/verification/summary` | 待核验/已核验统计 |
| GET | `/api/evaluation/summary` | 页面用评估汇总（排序对照 + 幻觉压力测试） |
| GET | `/api/export/foods.csv` | 导出当前核验状态的数据表 |
| GET | `/api/export/references.md` | 导出参考文献 |

`/api/foods` 的 `verification` 由运行时日志合并得到；日志不会回写静态数据集，便于审计，也避免“静默修改历史”。导出 CSV 会反映当前状态，原始 JSONL 保持不变。

## 评估结果速览（2026-12-26）

**宽候选口味排序（8 条城市级口味查询，同城候选池 5–28 家）**

| 方法 | N-DCG@5 | MRR | P@3 | 平均本地度 |
|---|---:|---:|---:|---:|
| 完整模型（BGE + 八维口味 + 性价比 + 本地度） | **0.9058** | 1.0000 | 0.9583 | 4.30 |
| 关键词基线 | 0.8325 | 0.8750 | 1.0000 | 4.42 |
| 去语义维度 | 0.7160 | 0.9167 | 0.8750 | 4.39 |
| 去口味维度 | 0.7975 | 0.8542 | 0.8333 | 4.30 |

**锁定约束查询（16 条，候选池多为 1–5 家）**：完整模型 N-DCG@5 0.9188，关键词基线 0.9344，哈希向量 0.9222。因为严格筛选后候选很少，排序差异被压缩，单看这套指标无法证明完整模型更好；它主要用于检查约束遵守与路线场景，详见报告。

**人工构造规则层幻觉测试**：30 例（8 条有据、20 条注入风险、2 条否定语境边界）。有据样例误报 0/8；对抗样例检出 20/20；期望检查项召回 35/35；2/2 条“不建议/不是第一”类否定语境被误报，作为已知局限保留。该结果只说明规则对构造样例的识别能力，不代表真实 LLM 幻觉率。

## 数据、隐私与伦理

- 数据仅用于课程研究，不转售、不用于商业推荐或流量排行。
- 不采集个人手机号、微信号、身份证、住址等个人信息；门店地址与电话若出现在公开来源，也会在入库时脱敏（见 `core/data_loader.py::pii_hits`）。核验人只记录代号/昵称，不要求真实姓名。
- 本地真实度与网红化指数是**编辑标注**，不是平台官方数据；用途是提醒用户“这家店在本地生活中的位置”，不是给商家贴不可更改的标签。
- 页面默认把预置路线与推荐称为“参考动线”，因为点坐标多为街区级/城区级示意，不是导航级坐标。

## 已知局限

1. **数据未经人工核验即交付**目前仍是课程样例级别；这不是技术 bug，而是必须由团队补做的工作。任何报告和演示都不得声称“已人工核验 100 条”。
2. 评估标签为课程小组自标注，小样本、非盲测、非真实用户行为；宽候选结果的提升是代理指标提升，不是线上点击率/成交率提升。
3. LLM 未在本环境实测；证据模板虽保守但表达自然度有限；规则审计在否定、比较、跨记录归属等语义上会误报或漏报。LLM 生成与规则审计是“辅助核验”，不是事实担保。
4. 路线距离采用近似球面距离，未接入实时路况、步行/公交耗时；路线不包含营业时间（数据集无该字段）。
5. 地图区划用于定位示意；美食点位坐标为街区/城区级近似（部分为门牌级待核验），不可直接当导航使用。
6. 自动化验证覆盖 API、Python 与 JS 语法、数据集完整性；未包含完整跨浏览器截图回归（本机无头浏览器在沙箱内启动不稳定）。

## 参考文献与延伸阅读

见 [docs/references.md](docs/references.md)。评估方案见 [docs/evaluation_plan.md](docs/evaluation_plan.md)，系统与 LLM 约束见 [docs/method_and_llm.md](docs/method_and_llm.md)，数据采集与核验见 [docs/data_collection_and_verification.md](docs/data_collection_and_verification.md)。

## 开源仓库

项目已托管至 GitHub：**[aagiao666/hunan-flavor-atlas](https://github.com/aagiao666/hunan-flavor-atlas)**。

```powershell
git clone https://github.com/aagiao666/hunan-flavor-atlas.git
cd hunan-flavor-atlas
pip install -r requirements.txt
python app.py
```

说明：本地 BGE ONNX 模型（22.9 MB）已随仓库提交，克隆后可直接离线运行；若学校平台限制大文件，可改用 Git LFS 或运行 `python scripts/download_model.py`。`submission/` 和 `hunan-flavor-atlas-submission.zip` 是课程打包产物，已在 `.gitignore` 中忽略，不重复纳入源码仓库。数据集与报告保留了“待人工核验（0/100）”的真实状态，不虚构核验结果。

## License

- 代码：MIT License。
- 数据集、SVG 插画、报告与文档：CC BY-NC-SA 4.0（仅限非商业教学/研究使用，需署名并以相同方式共享），并须遵守来源平台与公开资料的使用条款。
- 详细说明见 [LICENSE](LICENSE)。
