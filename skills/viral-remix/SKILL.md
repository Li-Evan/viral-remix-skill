---
name: viral-remix
description: >-
  把验证过的爆款多页图文与 UI/动效短视频编译为可编辑、可自检、秒级改版的本地纯代码工程（零第三方付费外挂，专为 GPT-6.3 Astra 多模态与代码能力优化，兼容 Codex / Claude Code / Cursor）。可直接承接同仓 viral-finder 产出的 remix_brief.json，也可直接输入参考图或参考视频独立运行，覆盖多页图文模板化 2x 渲染与 DOM/SVG 溢出自检、动效视频逐帧拆轴、window.renderAt(t) 确定性渲染、双轮看片返工与左右同步对比片导出。
---

# viral-remix — 开源爆款代码复刻 Skill

把经过筛选的爆款多页图文或 UI 动效演示片，编译成**版式与数据分离、帧级时间轴可控、自带几何与看片自检**的本地可编辑工程。

核心纪律：**交付物必须是可反复改版的源码与脚本，绝不交付改一个字就要重抽的死图，绝不跳过自检返工。**

---

## 触发场景

- **衔接上游**：刚用同仓的 `$viral-finder` 跑完筛选和三问脱皮，手里有 `remix_brief.json` 准备开干；
- **独立使用**：用户直接丢来 1–N 张高收藏知识卡/小红书图文，或 10–35 秒 UI 动效演示片，要求按同骨架换成自己的原创主题；
- **秒级改版**：对已生成的代码工程提出批量换主色、改全套页脚、增删条目、微调节奏等返工需求。

> 如果用户手里还没筛出靠谱样板（只有一堆待选帖子或刚想找选题），先用同仓的 **`$viral-finder`** 跑完找料、量化过滤（`R ≥ 5` × 藏赞比 `≥ 1.5`）和三问脱皮，再进入本 Skill。

---

## 第 0 步：先验交接单与边界，不硬用代码干视频模型的活

> 下方 `scripts/...` 命令默认在 `skills/viral-remix/` 目录下执行（从仓库根目录执行时在路径前补 `skills/viral-remix/`）。

如果输入来自上游 `$viral-finder` 产出的 `remix_brief.json`，**必须先校验 `status == "READY"`、`passed == true` 且 `next_skill == "viral-remix"`**；若为 `BLOCKED` 或 `next_skill != "viral-remix"`，立刻停止并回到上游补齐缺口，绝不强行开工。

确认放行后按参考素材类型（或交接单 `route` 字段）分流：

| 参考素材类型 | 执行策略 |
|---|---|
| 多页知识卡、参数对比、榜单、小红书大字报 | 直接走本 Skill **路线 A（图文编成代码）** |
| 软件/AI 产品 UI 演示、功能发布片、数据/文字动效 | 直接走本 Skill **路线 B（动效编成代码）** |
| 真人微表情、实拍口播、热舞变装、复杂写实光影 | **明确劝阻纯代码硬画**，建议走视频生成模型出底片，必要时再用本 Skill 叠精准文字、价签与标注框 |

---

## 路线 A：多页图文复刻（数据与模板分离）

参考母版：`references/card-template.html`、`references/sample-cards.json`，渲染与体检脚本：`scripts/check_cards.py`。

1. **拆解视觉骨架写入 `design_spec.json`**：逐张查看参考图，量出画幅比例、边距、底色、卡片淡底、主强调色、字号层级、区块顺序与示意图结构。
2. **严守数据与模板分离（零 `innerHTML` 注入）**：
   - 全部文案、主强调色 `accent`（校验合法 `#RRGGBB`）、页脚品牌名 `footer` 与每页 SVG 示意图节点定义统一放进 `cards_data.json`；
   - `template.html` 只管布局样式，全部文本用 `textContent`、SVG 用 `createElementNS` + `setAttribute` 构建，确保后续换色、改全套页脚或增删条目做到**改 3 行 JSON、0 行改模板、2 秒内全量重导**。
3. **锁死离线本机字体**：macOS 优先 `'Songti SC', 'PingFang SC', 'SF Mono'`，Windows 优先 `'Source Han Serif SC', 'Microsoft YaHei', 'Consolas'`，渲染过程拦截非本地外网请求，渲染前 `await document.fonts.ready`。
4. **先拿字数最长的一页压测，再批量跑 2× 超采样**：

```bash
python3 scripts/check_cards.py \
  --template references/card-template.html \
  --data cards_data.json \
  --out-dir out_cards \
  --width 1080 --height 1920
```

5. **强制自检修复（6 条图文护栏）**：
   - `check_cards.py` 自动拦截 `documentElement`/`body`/`root` 及所有可见后代元素的 `scrollHeight > clientHeight` / `scrollWidth > clientWidth` 溢出、画布裁切、SVG 文字超出所属矩形框或互相碰撞，并记录生效中文字体声明；
   - 渲染完必须亲自打开生成 PNG 逐张肉眼检查：清掉中文关键词跨行劈碎、孤字成行、多条 SVG 箭头汇入同一点叠成黑团（错开纵坐标）、避坑叉号误染强调色等问题；发现任何瑕疵直接改完重导。

---

## 路线 B：动效与产品演示视频复刻（确定性渲染 + 看片自检）

参考母版：`references/motion-stage-template.html`，拆解脚本：`scripts/probe_video.py`，渲染脚本：`scripts/render_video.py`。

1. **逐帧拆解原片时间轴与音轨**：

```bash
python3 scripts/probe_video.py --video ref.mp4 --out-dir probe_out --fps 2
```

   查看输出的 `probe_report.json`（精确分辨率、帧率、视频轨真实秒数，仅记录文件名不泄露本机绝对路径）、`audio_energy.json`（局部极大值交互音效峰值时间戳）和抽帧图；对快速点击/转场区间补抽 10fps 细帧，写出精确到 0.1 秒的 `timeline_spec.json`。
2. **禁止录屏，只写确定性 `window.renderAt(t)` 动画**：
   - 在 `scene.html` 中暴露确定性函数 `window.renderAt(t)`（校验 `Number.isFinite(t)`，传入秒数 `t` 即渲染该时刻精确 DOM/SVG 状态，严禁依赖 `requestAnimationFrame` 实时计时防止掉帧）。
   - 用独立 Python 脚本按 `timeline_spec.json` 合成干净克制的 48kHz 双声道 UI 交互音效 WAV（不混入原片原声，综合响度目标约 `-16 LUFS`，真峰值低于 `-1.5 dBTP`）。
3. **管道直出 v1 成片**：

```bash
python3 scripts/render_video.py \
  --html scene.html \
  --out v1_replicated.mp4 \
  --duration 17.70 --fps 30 --width 1920 --height 1080 \
  --audio ui_sfx.wav
```

   强制编码参数：`libx264 -pix_fmt yuv420p -colorspace bt709 -map_metadata -1 -movflags +faststart` + `apad/atrim` 防短音频截断 + AAC，确保各大平台原生秒播且不继承任何隐私元数据。
4. **必须执行 v1 → v2 看片自检返工（6 条视频硬护栏）**：
   - 抽取 8–18 个同步时刻把原片与 v1 并排拼成体检图，亲自逐格放大查清 6 类高发毛病：
     1. **中文全角标点吃掉光标间距**：句号 `。`、逗号 `，` 后若光标留白过宽，必须加负像素左移补偿；
     2. **英换中后气泡行数塌陷**：同样宽度的气泡若中文只占 2 行下面留死空，放大字号并在语义处折行恢复视觉重量；
     3. **中文按钮变宽导致控件越界或鼠标点偏**：校准按钮间距与指针落点像素；
     4. **字幕/卡片停留太短读不完**：放缓转场留出读字时间；
     5. **关键节点偏移 > 0.05s**：回到 `timeline_spec.json` 对齐触发秒数；
     6. **源片实际时长非整数导致拼屏末帧黑闪**：在帧率转换前用 FFmpeg `tpad=stop_mode=clone` 给短侧补齐静止帧，并在编码彻底退出后用 `ffprobe` 强验帧数与分辨率。
5. **输出左右同步对比视频**：

```bash
python3 scripts/render_video.py \
  --compare-left ref.mp4 \
  --compare-right v2_replicated.mp4 \
  --left-label "原片" \
  --right-label "纯代码复刻" \
  --out side_by_side_compare.mp4 \
  --duration 17.70 --fps 30
```

---

## 交付清单标准

每次执行完成必须同时交付：
1. **可编辑源码工程**（`cards_data.json` + `template.html` 或 `scene.html` + `sound.py` + `timeline_spec.json`）；
2. **最终高清成品**（PNG 组图或 1080p MP4 + 左右同步对比 MP4）；
3. **真实实测日志 `run_log.json`**（记录渲染耗时、自检抓出并修掉的具体缺陷、以及 `ffprobe` 或 DOM 检查结果）。
