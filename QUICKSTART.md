# SkillTraining 快速上手

用 5 分钟跑通一个完整的迭代优化流程。

## 环境准备

```bash
# 安装 Python 依赖
pip install httpx pyyaml

# 设置 API Key
export OPENAI_API_KEY="sk-your-key-here"
# 如果用自定义 API 地址
export CUSTOM_API_KEY="your-key"
```

## 跑通示例项目

示例项目：根据产品特性列表生成产品描述。3 个样本（耳机、手环、键盘）。

```bash
cd example/
```

### 第 1 轮：跑基线

不改 Skill，先看看当前的水平。

```bash
# 1. 启动
python framework/prepare.py start --change-summary "基线"

# 2. 生成
python framework/generate.py
# 输出在 data/output/ 下，3 个 .md 文件

# 3. 评分
# 打开 framework/eval-prompt.md 看评分标准
# 对比 data/output/ 和 data/ground-truth/，给各维度打分

# 4. 记录（baseline 模式，不做 keep/discard 判定）
python framework/prepare.py record --baseline \
    --dim accuracy=3.5 --dim completeness=4.0 --dim clarity=3.5 \
    --dim hallucination=4.5 --dim conciseness=4.0 --dim formatting=4.0 \
    --dim reference_similarity=3.0 \
    --change-summary "基线：3份样本，gpt-4o生成，人工评分"

# 查看实验记录
cat framework/results.tsv
```

### 第 2 轮：改进 Skill

基于第 1 轮的评分，改进 Skill。

```bash
# 1. 改 Skill
# 编辑 src/product-description/SKILL.md
# 比如：增加"特性分组"步骤、"自检清单"、"每段限制字数"

# 2. 启动新一轮
python framework/prepare.py start --change-summary "增加自检步骤和特性分组规则"

# 3. 生成
python framework/generate.py

# 4. 评分 + 记录
python framework/prepare.py record \
    --dim accuracy=4.2 --dim completeness=4.5 --dim clarity=4.0 \
    --dim hallucination=4.5 --dim conciseness=3.5 --dim formatting=4.5 \
    --dim reference_similarity=3.5 \
    --change-summary "3份样本，gpt-4o生成，人工评分；增加自检+分组规则"

# 如果总分 >= 上一轮 → keep
# 如果总分 <  上一轮 → discard（自动回滚 Skill）
```

### 观察实验记录

```bash
# 查看完整历史
cat framework/results.tsv

# 查看 git log
git log --oneline -10
```

## 接入 Agent 全自动运行

以上是手动操作。要接入 AI Agent（如 Hermes/Claude Code/Cursor），只需让 Agent 读取 `framework/program.md` 作为系统指令，然后它就会：

1. 读取 `results.tsv` 分析上轮结果
2. 修改 `SKILL.md`
3. 调用 `prepare.py start`
4. 调用 `generate.py`
5. 自己评分
6. 调用 `prepare.py record`
7. 循环...

```bash
# 给 Agent 的启动指令
请读取 framework/program.md，按照其中的迭代循环自主运行。
目标是让 src/product-description/SKILL.md 生成的产品描述质量达到总分 4.5+。
```

## 自定义：接入你的任务

### Step 1: 复制框架

```bash
cp -r framework/ your-project/framework/
```

### Step 2: 改配置

编辑 `framework/config.yaml`：
```yaml
project:
  name: "my-task"
  skill_dir: "src/my-skill"

evaluation:
  dimensions:
    - name: "dim1"   # 你的维度
      weight: 0.30
    ...
```

### Step 3: 创建 Skill

```bash
mkdir -p src/my-skill
# 写 src/my-skill/SKILL.md
```

### Step 4: 准备数据

```bash
mkdir -p data/input data/ground-truth
# 每个样本一个 .md 文件，文件名一一对应
# data/input/sample-01.md → 输入
# data/ground-truth/sample-01.md → 参照标准
```

### Step 5: 写评分标准

编辑 `framework/eval-prompt.md`，定义你的维度和量化方法。

### Step 6: 开跑

```bash
python framework/generate.py        # 生成
python framework/prepare.py record --baseline ...  # 记录基线
# 开始迭代...
```

## 常见问题

**Q: generate.py 报错 httpx 找不到？**
```bash
pip install httpx
```

**Q: generate.py 报 API key 错误？**
```bash
# 检查环境变量
echo $OPENAI_API_KEY
echo $CUSTOM_API_KEY

# 或直接传参
python framework/generate.py --api-key "sk-xxx" --base-url "https://your-api.com/v1"
```

**Q: prepare.py 报 git 错误？**
需要项目在 git 仓库中：
```bash
cd your-project
git init
git add -A
git commit -m "init"
```

**Q: 怎么修改评分维度？**
编辑 `config.yaml` 中的 `evaluation.dimensions`，然后修改 `eval-prompt.md` 中对应的评分标准。修改后必须 `--baseline` 重跑基线。

**Q: 多少样本合适？**
至少 10 份，太少容易过拟合。我们的经验：9 份样本得分 4.80 → 扩大到 23 份跌到 4.31。