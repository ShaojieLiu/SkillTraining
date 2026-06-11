# SkillTraining

> 一个通用的 **AI Skill/Prompt 自动化迭代优化框架**。
>
> 让 AI Agent 在 generate → evaluate → improve 循环中自主进化 Prompt，直到达标。

## 核心理念

一句话：**把 Prompt 优化变成一个可量化、可复现的工程问题。**

传统的 Prompt 优化是"改一改，感觉好点了"——不可复现、不可量化、不知道哪个改动生效了。

本框架把 Prompt 优化变成一个有严格实验记录的搜索问题：
- 每轮记录做了什么改动、效果如何
- 好了就保留（keep），差了就回滚（discard）
- 用 git 记录完整历史，随时可以回溯

## 快速开始（5 分钟上手）

### 前置条件

```bash
pip install httpx pyyaml   # Python 依赖
```

设定你的 LLM API key：

```bash
export OPENAI_API_KEY="sk-xxx"
# 或者
export CUSTOM_API_KEY="sk-xxx"
```

### 运行示例项目

示例项目是「产品描述生成优化」——让 AI 根据产品特性列表写出吸引人的产品描述。

```bash
# 1. 进入示例目录
cd example/

# 2. 跑第一轮基线（不改 Skill，记录初始分）
python framework/generate.py
# 输出：3 份产品描述 → data/output/

# 3. 评分（你来评，或者写脚本评）
# 评分标准见 framework/eval-prompt.md

# 4. 记录结果
python framework/prepare.py record \
    --dim accuracy=3.5 --dim completeness=4.0 --dim clarity=3.5 \
    --dim hallucination=4.5 --dim conciseness=4.0 --dim formatting=4.0 \
    --dim reference_similarity=3.0 \
    --baseline \
    --change-summary "基线：3份样本，gpt-4o生成，人工评分"

# 5. 改 Skill，跑下一轮
# 编辑 src/product-description/SKILL.md
python framework/prepare.py start --change-summary "增加自检步骤"
python framework/generate.py
# 评分...
python framework/prepare.py record \
    --dim accuracy=4.0 --dim completeness=4.0 ... \
    --change-summary "3份样本，gpt-4o生成，人工评分；增加自检步骤"
```

### 接入 AI Agent 全自动循环

以上是手动操作。接入 Agent 后就是全自动的：

```
Agent 读取上轮分数 → 改 SKILL.md → 调 generate.py 生成 → 评分 → 调 prepare.py record → 循环
```

Agent 迭代指令见 `framework/program.md`。

## 目录结构

```
SkillTraining/
├── README.md                  ← 你在这里
├── QUICKSTART.md              ← 详细入门指引
├── framework/                 ← 通用框架（不涉及任何业务）
│   ├── config.yaml            ← 配置文件（维度/权重/路径）
│   ├── prepare.py             ← 基础设施脚本（git/记录/keep/discard）
│   ├── generate.py            ← 隔离生成脚本（只读 Skill + 输入，调 API）
│   ├── program.md             ← Agent 迭代指令
│   └── eval-prompt.md         ← 评分标准模板
├── docs/
│   └── framework-design.md    ← 方法论完整文档
└── example/                   ← 完整可跑的示例项目
    ├── framework/             ← 指向 ../framework/ 的符号链接 + 独立的 config.yaml
    │   ├── config.yaml        ← 示例项目配置
    │   ├── eval-prompt.md     ← 示例评分标准
    │   ├── prepare.py         → 符号链接
    │   ├── generate.py        → 符号链接
    │   └── program.md         → 符号链接
    ├── src/product-description/ ← 被迭代的技能
    │   └── SKILL.md
    └── data/
        ├── input/             ← 3 份产品特性列表（输入）
        ├── ground-truth/      ← 3 份人工撰写描述（参照标准）
        └── output/            ← 生成输出（每轮清空）
```

## 核心设计

### 三重隔离（最重要的设计）

| 信息 | 生成时可见 | 评分时可见 | Agent 可读 |
|------|:---------:|:---------:|:--------:|
| Skill 文件 | ✓ | ✗ | ✓ 可修改 |
| 输入样本 | ✓ | ✓ | ✓ 只读 |
| 评分标准 | ✗ | ✓ | ✓ 只读 |
| 参照标准(Ground Truth) | ✗ | ✓ | ✓ 只读 |
| 历史分数 | ✗ | ✗ | ✓ 可读 |
| 生成输出 | —（是产出者）| ✓ | ✓ 可读 |

**为什么要隔离？** 实际数据：Agent 自评分数虚高 0.8 分（4.94 vs 真实 4.11）。

### Git 驱动的实验管理

每轮迭代都是一次 git commit：
```
exp v003: 增加穷举规则 [keep, score=4.43]
cleanup v003: 清理生成输出
exp v004: 强化覆盖检查 [discard, score=4.41]
discard v004: 清理输出 + 回滚 skill
```

Git history 就是完整的实验日志，任何版本都可以通过 `git checkout` 恢复。

### keep/discard 棘轮机制

```
本轮总分 >= 上一 best → keep（保留改动，清理输出）
本轮总分 <  上一 best → discard（清理输出 + git revert Skill）
```

Skill 只能向好的方向演进，失败的尝试自动回滚。

## 从零搭建自己的项目

1. 复制 `framework/` 到你的项目
2. 修改 `framework/config.yaml`（维度、权重、路径）
3. 创建 `src/<skill-name>/SKILL.md`（初版 Skill）
4. 准备数据：`data/input/` + `data/ground-truth/`
5. 写 `framework/eval-prompt.md`（评分标准）
6. 跑基线：`generate.py` → 评分 → `prepare.py record --baseline`
7. 启动 Agent 迭代循环（或手动迭代）

### 适用场景

- 会议总结 / 文档摘要质量优化
- 代码评审评论生成
- 邮件 / 报告模板优化
- 翻译质量提升
- 客服话术优化
- RAG 检索 + 回答质量
- 产品描述 / 营销文案优化

不适用：创意写作等主观性强、难以量化评分的任务。

## 实践数据参考

来自一次真实项目的 49 轮迭代：

| 指标 | 数据 |
|------|------|
| 总迭代轮次 | 49 轮 |
| 基线到达标 | ~30 轮（9 样本） |
| 自评 vs 真实分差 | +0.8（需严格隔离） |
| 单轮最大提升 | +0.08 |
| Skill 最佳长度 | 2-3 KB |
| 样本扩大后分数回落 | -0.49（9→23 样本） |
| 有效改动模式 | 穷举规则、自检步骤、逐段扫描、Skill 精简、关键规则置顶 |
| 失败改动模式 | 过度细化、字数限制、重复失败方向 |

## License

MIT