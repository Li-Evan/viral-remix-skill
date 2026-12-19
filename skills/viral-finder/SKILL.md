---
name: viral-finder
description: >-
  跨平台发现真爆款、量化踢掉假样板并完成三问脱皮的上游选题筛选 Skill（与同仓 viral-remix 无缝衔接，也可独立使用）。覆盖四步流程：按领域与形态生成跨池 X 高级找矿检索式（build_queries.py）→ 用无未来泄露先验滚动中位数算相对倍数 R≥5 与收藏赞比≥1.5 踢掉大号日常帖（score_virals.py）→ 核对评论区高频追问 → 通过三问脱皮校验并编译下游可执行的 remix_brief.json（peel_brief.py）。
---

# viral-finder — 找真爆款与三问脱皮 Skill

复刻爆款最容易踩空的第一步不是工具，而是选错了参考对象。本 Skill 专门解决**「去哪找还没卷烂的爆款」「怎么踢掉大号虚高假爆款」「动手前怎么剥壳定路线」**三件事，最后输出标准 `remix_brief.json` 交给同仓的 `viral-remix` 直接开跑。

核心纪律：**不凭绝对点赞盲抄大号，不把吃颜值/吃热瓜的内容当模板，没有真实一手料绝不开工。**

---

## 触发场景

- 用户想在某个细分方向找值得复刻的高收藏图文或 15–30 秒 UI 演示短片；
- 用户手里有一份候选爆款 JSON/CSV 数据表，要求算出真正靠结构赢的低粉黑马；
- 用户发来一条高赞帖子或视频，要求判断是否值得复刻、应该走纯代码复刻还是视频生成模型，并输出脱皮规格单。

---

## 阶段 1：跨池找料（`scripts/build_queries.py`）

> 以下命令默认在 `skills/viral-finder/` 目录下执行（从仓库根目录执行时在路径前补 `skills/viral-finder/`）。

与其在同一信息流里跟几十个同行抢刚火的模板，优先吃跨语种与跨平台的时间差和形态差（详见 `references/search-playbooks.md`）。

先按用户的细分主题和目标形态生成可直接放进 X 搜索框的高级检索式，同时初始化候选数据模板：

```bash
python3 scripts/build_queries.py \
  --topic "AI Agent" --topic "workflow" \
  --format all --lang en --min-faves 1000 --days 90 \
  --out queries.json \
  --init-template candidates_template.json
```

三条高胜率找料通道：
1. **英文 X 高收藏多页知识卡 / 框架图**（`filter:images` + 高收藏讨论）；
2. **头部科技产品 15–30 秒官号发布短片**（OpenAI、Anthropic、Linear、Vercel、Raycast 等极简 UI 动效）；
3. **跨平台借结构、不搬内容**（小红书多页竖卡骨架 ↔ X 高密度单页速查卡互借）。

---

## 阶段 2：两条硬数踢掉三类假爆款（`scripts/score_virals.py`）

拿到候选列表（含各作者早于候选帖的 10–20 条同类历史帖，或已核对好的 `baseline_median`）后，直接跑筛选脚本：

```bash
python3 scripts/score_virals.py \
  --input references/sample-candidates.json \
  --min-r 5.0 --min-save-ratio 1.5 --min-history 10 \
  --out scored_candidates.json
```

两条硬门槛（脚本严格按未四舍五入原始浮点比较，且只用候选帖发布之前的同类历史帖算中位数，杜绝未来数据泄露）：
- **相对倍数 R ≥ 5**：本条浏览或点赞 ÷ 该账号此前 10–20 条同类帖中位数。踢掉只靠老粉托底的大号常规帖（R 通常只有 1–2）。
- **收藏赞比 ≥ 1.5**：`bookmarks / likes`。踢掉点赞高但无人收藏的情绪宣泄帖和一次性八卦热瓜。

输出分层说明：
- `selected_items`（`S_priority` / `A_candidate`）：严格满足全部门槛的低粉结构黑马，优先复刻（如需剔除百万粉大号，额外传入 `--max-followers 50000`）；
- `reference_templates`（`B_structure_template`）：带有明确作者、但因账号基数大等原因未入 `selected`，同时收藏赞比达到 `max(min_save_ratio × 1.5, 2.0)`（默认 `≥ 2.25`）且点赞达到 `min_likes × 5`（默认 `≥ 250`）的视觉结构模板，单独列出供借版式参考，不混入 `selected` 计数。

---

## 阶段 3：扫评论区验真实需求

对挑出的前 3–5 条候选帖，花一分钟扫一眼评论区，确认两件事：
1. 读者评论是不是集中在「存了 / 求模板 / 怎么上手 / 某一步卡住了」，而不是「博主真帅 / 哈哈笑死」；
2. 把评论区反复追问却没讲清的 1–2 个点记下来，直接变成你复刻版里的差异化增量。

---

## 阶段 4：三问脱皮并编译交接单（`scripts/peel_brief.py`）

开工写任何代码或脚本前，必须通过三问脱皮校验，把结果编译成下游 `viral-remix` 可直接消费的 `remix_brief.json`：

```bash
# 先生成空白填写模板
python3 scripts/peel_brief.py --init-template peel_input.json

# 填好三问与真实一手料后校验并编译
python3 scripts/peel_brief.py --input peel_input.json --out remix_brief.json
```

脚本强制检查三件事，任意一项不通过直接退出阻断（退出码 1）：
1. **Q1（`hook_3s`）**：脱掉原题材、产品名和作者名后，前 3 秒靠什么让人停下来看？（若仍残留 `original_brands` 里的原品牌词，自动拦截报错）
2. **Q2（`production_type`）**：判定可控度与制作路线：
   - `cards_layout` → 路由至 `viral-remix` 路线 A（代码图文模板）
   - `ui_motion` → 路由至 `viral-remix` 路线 B（`window.renderAt(t)` 确定性动效视频）
   - `live_action` → 明确警告不走纯代码，改用视频生成模型
   - `hybrid_overlay` → 底片交实拍/视频模型，精准文字与标注交 `viral-remix` 代码层
3. **Q3（`original_assets`）**：列出用户手里真实的一手实测数据、踩坑记录或可跑步骤（拦截空列表与 `TBD`/`待补充` 占位符，严禁编造）。

---

## 衔接下游 `viral-remix`

拿到 `status: "READY"` 的 `remix_brief.json` 后：
- 若 `route` 为 `cards_code` 或 `motion_code`，直接把 `remix_brief.json` 与参考图/参考视频交给同仓的 **`$viral-remix`**，进入视觉骨架拆解、代码模板渲染与自检返工阶段。
- 若 `route` 为 `video_model`，停止纯代码方案，直接转视频生成模型工作流。
