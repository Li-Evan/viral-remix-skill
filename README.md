# viral-remix-skill

> 开源爆款发现与纯代码复刻 Agent Skills 套件：覆盖「跨池找真爆款 → 量化踢掉假样板 → 三问脱皮 → 纯代码复刻多页图文与 UI 动效短片 → 自动体检返工」全流程。

[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](./LICENSE)
[![Skills](https://img.shields.io/badge/Skills-viral--finder%20%2B%20viral--remix-111827.svg)](#两个-skill-怎么分工)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#本地前置依赖)
[![Stack](https://img.shields.io/badge/Local%20Stack-Playwright%20%2B%20FFmpeg-2563EB.svg)](#本地前置依赖)
[![X](https://img.shields.io/badge/X-@LiEvancool-000000.svg?logo=x)](https://x.com/LiEvancool)

![viral-remix-skill 封面](./assets/hero-banner.png)

---

## 为什么要做这个仓库

做内容和增长，复刻已经被流量验证过的爆款是胜率最高的起手式，但绝大多数人会卡死在两处：

1. **选错样板**：只看绝对点赞，照着 50 万粉大号的日常吐槽抄，发出去卡在几百浏览。
2. **卡死返工**：丢给 AI 生图/生视频抽盲盒，放大一看有个错别字、或者想统一换个品牌主色和底部账号名，只能从头重抽。

换个思路，**把爆款编译成可编辑的本地代码工程，而不是锁死的像素图**。配合 **GPT-6.3 Astra**（兼容 Codex、Claude Code、Cursor）的原生音视频理解、前端排版与视觉自审能力，零第三方付费网站、零积分订阅，全部跑在本机免费的 Python、Playwright 和 FFmpeg 上：

- **上游 [`viral-finder`](./skills/viral-finder/SKILL.md)** 负责找料、用无未来泄露滚动中位数算 `R ≥ 5` 与 `藏赞比 ≥ 1.5` 踢掉假爆款，过完三问脱皮输出标准 `remix_brief.json`。
- **下游 [`viral-remix`](./skills/viral-remix/SKILL.md)** 接手 `remix_brief.json`（或直接吃参考图/视频），把多页知识卡编译成 HTML 模板 + JSON 数据，把 UI 演示片编译成 `window.renderAt(t)` 确定性帧渲染工程，并自动跑完越界体检与看片自检。

---

## 先看真实跑出来的效果

以下全部截图与数据均来自纯本地 **GPT-6.3 Astra** + 本仓库脚本的一手实跑，未经过任何第三方付费生图/剪辑外挂。

### 1. 复刻 177.1 万播放 OpenAI 17.7 秒 UI 演示片

把 OpenAI 官方 17.7 秒无旁白 UI 演示拆解成毫秒级时间轴，用纯代码换成中文工作流演示并独立合成 48kHz 双声道 UI 音效：

- **渲染耗时**：1080p / 30fps / 531 帧完整成片耗时 **17.85 秒**，左右拼屏编码 **5.30 秒**，同步采样最大偏差 **≤ 0.033 秒**。
- **矢量锐度**：中文字体、圆角阴影与交互动效 100% 矢量直出，彻底告别生视频模型糊字与闪烁。

![177.1 万播放原片与纯代码复刻四个关键时间点同步对照](./assets/demo-video-sync.png)

### 2. 复刻 59 万浏览 / 1 万收藏多页知识卡，1.6 秒一句话批量改版

把英文区 59 万浏览、藏赞比 2.85 倍的 8 页知识卡拆解出视觉骨架，编译成 1 套 HTML 模板 + 1 份 JSON 数据：

- 首版陶橙 6 页 1080×1920 高清图渲染 **1.8 秒**。
- 发一句返工指令（全套主色换复古钴蓝 `#2458B8`、统一换页脚、第 03 页避坑栏补一条）：**改 3 行 JSON、模板 0 行改动，1.6 秒重新导出全部 6 张高清 PNG** 并全量通过 DOM 越界检查。

![改版前陶橙版与改 3 行数据 1.6 秒重导后的复古钴蓝版对比](./assets/demo-cards-batch.png)

<details>
<summary>点击展开：完整 6 张 1080×1920 中文爆款复刻速查卡全景墙</summary>

![6 张中文爆款复刻速查卡全景墙](./assets/demo-cards-grid.png)

</details>

### 3. 不是玩具提示词：真实看片自检返工（v1 → v2）

把「抽帧看片挑错 + 确定性 DOM 体检」焊进流程，是出片稳定不翻车的关键。下图是实验二渲染完 v1 后，自动抽 18 组同步画面抓出的真实毛病（中文全角句号推开光标留白过宽、英文换中文导致蓝气泡行数塌陷）及改完代码出 v2 后的直观修复：

![v1 自检揪出的光标留白与蓝气泡空行问题及 v2 修复前后红框对比](./assets/demo-self-review.png)

---

## 整体架构：1 个仓库，2 个可组合的 Skill

![viral-finder 与 viral-remix 双 Skill 全流程架构](./assets/architecture.png)

### 两个 Skill 怎么分工

| Skill | 定位 | 核心脚本 | 输入 → 输出 |
|---|---|---|---|
| **[`$viral-finder`](./skills/viral-finder/SKILL.md)** | 上游：发现真爆款、量化过滤、三问脱皮 | [`build_queries.py`](./skills/viral-finder/scripts/build_queries.py)<br>[`score_virals.py`](./skills/viral-finder/scripts/score_virals.py)<br>[`peel_brief.py`](./skills/viral-finder/scripts/peel_brief.py) | 领域关键词 / 候选数据表 → 跨池检索式 + 高倍率黑马榜 + 标准 `remix_brief.json` |
| **[`$viral-remix`](./skills/viral-remix/SKILL.md)** | 下游：拆解骨架编译源码、自动体检、看片返工 | [`check_cards.py`](./skills/viral-remix/scripts/check_cards.py)<br>[`probe_video.py`](./skills/viral-remix/scripts/probe_video.py)<br>[`render_video.py`](./skills/viral-remix/scripts/render_video.py) | `remix_brief.json` 或任意参考图/视频 → 可编辑代码工程 + 高清 PNG / 1080p MP4 / 左右对比片 |

两个 Skill 既可以按需单独调用（比如每天只用 `$viral-finder` 攒选题库，或手里已有参考图直接喊 `$viral-remix` 改版），也可以通过 `remix_brief.json` 端到端串联。

---

## 快速上手（3 分钟跑通）

### 第 1 步：一行命令安装全套两个 Skill

支持 Codex、Claude Code、Cursor 等兼容 Agent Skills 的工具，安装器会自动识别仓库内的 `viral-finder` 与 `viral-remix`：

```bash
npx skills add Li-Evan/viral-remix-skill
```

或手动复制到本机 Skill 目录：

```bash
git clone https://github.com/Li-Evan/viral-remix-skill.git
mkdir -p ~/.codex/skills
cp -R viral-remix-skill/skills/viral-finder ~/.codex/skills/viral-finder
cp -R viral-remix-skill/skills/viral-remix ~/.codex/skills/viral-remix
# Claude Code 用户先执行 mkdir -p ~/.claude/skills，再复制到 ~/.claude/skills/ 下对应目录
```

### 第 2 步：本地前置依赖

- **Python 3.10+**（`viral-finder` 全部 3 个脚本纯标准库零外部依赖，克隆完立刻可跑）
- **Playwright + Chromium + Pillow**（`viral-remix` 图文与视频帧渲染需要）：
  ```bash
  pip install playwright pillow && playwright install chromium
  ```
- **FFmpeg**（视频拆解与 H.264 编码需要）：
  ```bash
  # macOS
  brew install ffmpeg
  ```

### 第 3 步：30 秒用自带样本实跑验货

```bash
# 1. 生成跨池 X 高级找矿检索式（零外部依赖）
python3 skills/viral-finder/scripts/build_queries.py \
  --topic "AI Agent" --topic "workflow" --format all --lang en

# 2. 用内置示例数据跑量化筛选（踢掉大号常规帖，挑出 S 档黑马与结构模板）
python3 skills/viral-finder/scripts/score_virals.py \
  --input skills/viral-finder/references/sample-candidates.json

# 3. 生成三问脱皮空白模板（填完真实三问与一手料后再编译为下游 remix_brief.json；未填占位符会被拦截）
python3 skills/viral-finder/scripts/peel_brief.py --init-template /tmp/peel_in.json
# 编辑 /tmp/peel_in.json 填写真实答案后运行：
# python3 skills/viral-finder/scripts/peel_brief.py --input /tmp/peel_in.json --out /tmp/remix_brief.json

# 4. 用自带模板 2x 超采样渲染 1080×1920 高清知识卡并自动跑 DOM/SVG 溢出检查
python3 skills/viral-remix/scripts/check_cards.py \
  --template skills/viral-remix/references/card-template.html \
  --data skills/viral-remix/references/sample-cards.json \
  --out-dir /tmp/demo_cards
```

---

## 直接发给 Agent 的常用指令

装好后在 Codex（推荐模型 **GPT-6.3 Astra**，推理档位 `high` / `xhigh`，多轮视频自检建议开 `Persistent`）或 Claude Code 里直接用自然语言驱使：

- **只找爆款、攒选题库（`$viral-finder`）**
  ```text
  用 $viral-finder 帮我生成「AI 编程」方向英文高收藏知识卡和 15–30 秒 UI 发布片的 X 高级检索式；
  我把收集到的候选表 candidates.json 放在当前目录了，跑 score_virals.py 只留 R ≥ 5 且藏赞比 ≥ 1.5 的样本，
  再帮我过三问脱皮生成 remix_brief.json。
  ```
- **复刻多页知识卡（`$viral-remix` 路线 A）**
  ```text
  用 $viral-remix 参考这几张高收藏卡片 /path/to/ref_cards，把视觉骨架编成 HTML 模板加 JSON 数据工程，
  换成我的原创主题「...」，导出 6 张 1080×1920 高清图并确保 check_cards.py 全部 PASS。
  ```
- **复刻 UI / 动效短视频（`$viral-remix` 路线 B）**
  ```text
  用 $viral-remix 先用 probe_video.py 拆这条参考视频 /path/to/ref.mp4 的时间轴和音效峰，
  写确定性 window.renderAt(t) 动效工程换成我的中文产品演示，渲染 v1 后抽 12 组同步帧自己挑错修到 v2，
  最后导出带标签的左右同步对比 MP4。
  ```
- **一条龙串联（`$viral-finder` → `$viral-remix`）**
  ```text
  先用 $viral-finder 从 candidates.json 里筛出得分最高的低粉黑马并过完三问脱皮输出 remix_brief.json，
  确认适合代码复刻后直接交给 $viral-remix 编译成可编辑源码工程并导出成品。
  ```

---

## 焊进代码里的 12 条实战护栏

这两套 Skill 不是凭空写的提示词，而是从真实复刻踩坑里逐条固化成脚本与校验逻辑的工程护栏：

| 模块 | 已落地的硬护栏 |
|---|---|
| **爆款量化筛选** | 严格按发布时间先后计算先验滚动中位数（零未来数据泄露）；原始浮点比较（防 4.996 四舍五入偷渡过关）；缺失收藏数不静默进 S 档；大号高藏模板 `B_structure_template` 独立归档不污染黑马榜；按 `content_type` 隔离基线 |
| **三问脱皮守门** | 强制检测前 3 秒钩子是否仍残留原品牌名；拦截 `TBD` / `待补充` 空壳素材；实拍微表情自动路由劝退纯代码、转视频生成模型 |
| **多页图文渲染** | 模板零 `innerHTML`（全量 `textContent` + `createElementNS` 防注入）；拦截 `body`/`root` 及全部可见后代元素溢出；自动检测 SVG 文字超出所属矩形框与文字互相碰撞；渲染期阻断非本地外网请求 |
| **动效视频渲染** | 脱离 `requestAnimationFrame` 防掉帧；短音频自动 `apad + atrim` 绝不截断画面；极短片在帧率转换前先 `tpad=stop_mode=clone` 防清空与末帧黑闪；单帧 `Promise.race` 防挂起；编码后强制 `ffprobe` 验帧数与分辨率 |

---

## 适用边界与隐私安全

### 适用边界

| 内容形态 | 推荐主力方式 |
|---|---|
| 多页知识卡、榜单图、参数对比、小红书大字报 | 直接走 **`$viral-remix` 路线 A（代码模板）**，2 秒改版零错字 |
| 软件/AI 工具 UI 演示、产品发布短片、数据增长动效 | 直接走 **`$viral-remix` 路线 B（确定性帧渲染）**，毫秒级可控不糊字 |
| 真人出镜口播、情绪微表情、写实光影、热舞变装 | **不要硬写代码**，直接交由视频生成模型（Muse / Seedance / Veo 等）出底片 |
| 实拍带货、真人教程混剪、含精准价签/字幕的商业片 | 视频模型或实拍出底片 + `$viral-remix` 代码层叠精准文字与标注框 |

### 隐私与本地安全设计

- **100% 本地运行，零遥测、零数据上传**：全部脚本只在本机运行；Playwright 渲染阶段默认阻断所有非本地 `file://` / `data:` 外网请求。
- **成品自动剥离隐私元数据**：`render_video.py` 导出单版与左右对比 MP4 时强制启用 `-map_metadata -1`，彻底清除原片可能携带的 GPS 坐标、作者名与注释路径。
- **报告字段不泄露本机绝对路径与链接凭据**：`probe_video.py` 输出的 `video_name` 与 `peel_brief.py` 输出的 `source_ref` 仅保留文件名或剥离账号密码与非安全查询参数后的干净链接，音轨解码失败字段只记录脱敏错误码（`ffmpeg_exit_<rc>`）。用户自行填写在 `original_assets` 中的文案会原样写入交接单，请勿在正文里放入隐私路径或密钥。
- **内置发布前隐私与回归自检**：
  ```bash
  # 扫描工作区是否混入本机路径、私人邮箱或 .pyc 缓存
  python3 scripts/privacy_check.py

  # 运行全部 9 组端到端与安全回归测试
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p "test_*.py" -v
  ```

---

## 仓库目录结构

```text
viral-remix-skill/
├── LICENSE                                    # MIT 开源协议
├── README.md
├── assets/                                    # 封面、双 Skill 架构图与实测效果对比图
│   ├── hero-banner.png
│   ├── architecture.png
│   ├── demo-video-sync.png
│   ├── demo-cards-batch.png
│   ├── demo-cards-grid.png
│   └── demo-self-review.png
├── scripts/
│   └── privacy_check.py                       # 发布前隐私与缓存文件自检脚本
├── skills/
│   ├── viral-finder/                          # 上游 Skill：发现真爆款 + 量化过滤 + 三问脱皮
│   │   ├── SKILL.md
│   │   ├── agents/openai.yaml                 # Codex UI 元数据
│   │   ├── scripts/
│   │   │   ├── build_queries.py               # 跨池 X 高级找矿检索式 + 候选表模板生成器
│   │   │   ├── score_virals.py                # 无未来泄露先验中位数 R 值 × 收藏赞比筛选器
│   │   │   └── peel_brief.py                  # 三问脱皮校验器 + 路线分流 + remix_brief.json 编译
│   │   └── references/
│   │       ├── search-playbooks.md            # 三条跨池找料路子与三类假爆款识别速查
│   │       └── sample-candidates.json         # 开箱即跑示例候选数据集
│   └── viral-remix/                           # 下游 Skill：纯代码复刻图文/动效视频 + 自检返工
│       ├── SKILL.md
│       ├── agents/openai.yaml                 # Codex UI 元数据
│       ├── scripts/
│       │   ├── check_cards.py                 # 2x 超采样渲染 + 全节点 DOM/SVG 溢出与字体核查
│       │   ├── probe_video.py                 # ffprobe 体检、隔离抽帧与局部极大值音效峰分析
│       │   └── render_video.py                # renderAt(t) 确定性渲染 + 带标签左右对比（脱敏元数据）
│       └── references/
│           ├── card-template.html             # 1080×1920 无注入多页知识卡模板
│           ├── sample-cards.json              # 配套示例数据（改 3 行 JSON 秒级换色换页脚）
│           └── motion-stage-template.html     # 确定性 window.renderAt(t) 动效画布模板
└── tests/
    └── test_viral_remix.py                    # 双 Skill 端到端、安全与隐私回归测试（9 组）
```

---

## 找到作者 & 反馈

如果这套 Skill 帮你省掉了返工抽盲盒的时间，或者你在实跑中发现了新场景与改进建议，欢迎直接提交 Issue / PR，或在 X 上找我聊：

- **X（Twitter）**：[@LiEvancool](https://x.com/LiEvancool)
- **GitHub**：[Li-Evan](https://github.com/Li-Evan)

## License

本项目采用 [MIT License](./LICENSE) 开源，欢迎自由使用、修改与二次分发。
