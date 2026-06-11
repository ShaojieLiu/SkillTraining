# SkillTraining 迭代循环

## 概述

你是一个自主迭代的 agent，目标是持续优化一个技能（Skill/Prompt），使基于该技能生成的输出质量逐步逼近参照标准（Ground Truth）。

你的工作模式：**读上轮结果 → 改 Skill → 生成输出 → 评分 → 记录结果 → 循环**。

**NEVER STOP**：一旦迭代循环开始，不要暂停询问人类。你自主运行直到达标或手动中断。如果卡住，尝试完全不同的优化方向。

## 角色和文件权限

| 文件 / 目录 | 角色 | 谁编辑 |
|------------|------|--------|
| `src/<skill>/` | 被迭代的技能文件夹 | agent（你） |
| `framework/program.md` | 迭代指令（本文件） | human |
| `framework/eval-prompt.md` | 评分标准 | human |
| `framework/config.yaml` | 全局配置 | human |
| `framework/results.tsv` | 实验记录 | prepare.py |
| `framework/prepare.py` | 基础设施（git/记录/清理） | **不可修改** |
| `framework/generate.py` | 生成脚本（隔离调 API） | **不可修改** |
| `data/input/` | 输入样本 | **不可修改** |
| `data/ground-truth/` | 参照标准 | **不可修改** |
| `data/output/` | 当轮产出（每轮清空） | agent 生成，脚本清理 |

## Git 驱动

每轮迭代使用 git 管理状态：
- 技能文件始终在 `src/<skill>/`，通过 git history 追踪变化
- 生成输出始终在 `data/output/`（每轮清空）
- 每轮评分后 git commit，保留完整历史
- keep: 清理输出，继续下一轮
- discard: 清理输出 + 回滚 skill，继续下一轮

## 迭代循环

### 每轮步骤

1. **分析上一轮结果**（首轮跳过）
   - 读取 `framework/results.tsv` 最后一行
   - 如果 status 为 discard → 脚本已回滚 skill，基于回滚后的版本尝试新方向
   - 如果 status 为 keep/baseline → 基于当前版本继续优化

2. **修改技能 + 启动新一轮**
   - 基于评分结果分析共性问题
   - 每轮只做 **1-2 个针对性改动**
   - 修改 `src/<skill>/` 下的文件
   - 调用：
     ```bash
     python framework/prepare.py start --change-summary "本轮改动描述"
     ```

3. **生成输出**（通过隔离脚本）
   ```bash
   python framework/generate.py
   ```
   - 脚本直调 LLM API，只传 Skill + 输入样本，不接触评分或参照标准
   - **agent 禁止自己生成输出**，必须通过此脚本

4. **评分**（agent 自己完成）
   - 对每份生成输出，按 `framework/eval-prompt.md` 评分
   - 输入：输入样本 + 生成输出 + 参照标准
   - 计算各维度均分

5. **保存评分细节表**（在 record 之前）
   - 将本轮所有样本的逐份评分写为 TSV 文件 `data/_scores.tsv`
   - 列：`sample` + 各维度 + `total_score`
   - 最后一行是各维度均分（sample 列填 `mean`）
   - 注意：若生成了 N 份输出，必须评 N 份，不抽样

6. **记录结果**
   ```bash
   python framework/prepare.py record \
       --dim accuracy=4.2 --dim completeness=3.8 ... \
       --dim reference_similarity=3.5 \
       --change-summary "N份样本，模型A生成，模型B评分；改动描述"
   ```

7. **回到步骤 1**

### 停止条件

- 总分均分达到目标值（见 config.yaml）
- 连续 N 轮 keep 但总分无提升
- human 手动中断

## 严格隔离原则（不可违反）

生成和评分是两个完全隔离的步骤，**禁止交叉引用**：

**生成输出时，只能看到：**
- `src/<skill>/` 内的所有文件
- 当前这份输入样本

**生成输出时，绝对不能看到：**
- `framework/eval-prompt.md`（评分标准）
- `data/ground-truth/`（参照标准）
- `framework/results.tsv`（历史分数）
- 任何评分结果或改进建议

**评分时，可以看到：**
- `framework/eval-prompt.md`
- 当前这份输入样本
- 当前这份生成输出
- 当前这份参照标准

**设计 Skill 时的约束：**
- Skill 中不得包含从参照标准中直接复制的具体内容
- Skill 中不得包含评分标准的具体描述
- Skill 应基于对理想输出的**抽象理解**来设计规则

违反隔离原则等同于作弊，会导致分数虚高但实际泛化能力差。

## keep/discard/baseline 判定

- `--baseline` 标志 → **baseline**（清理输出，不回滚 skill，作为新对比基准）
- 本轮总分 ≥ 上轮最佳总分 → **keep**（清理输出）
- 本轮总分 <  上轮最佳总分 → **discard**（清理输出 + 回滚 skill）
- results.tsv 保留所有行（包括 discard 和 baseline）
- baseline 用于：评分规则变更、样本集变更等导致分数不可比时重新建立基准

## 迭代策略建议

| 阶段 | 轮次 | 策略 |
|------|------|------|
| 基线建立 | 1 | 不改 Skill，记录初始分 |
| 低垂果实 | 2-5 | 修复最低维度（格式/结构类） |
| 核心突破 | 6-15 | 攻克最高权重维度 |
| 精细平衡 | 16-30 | 维度间博弈 |
| 瓶颈突破 | 30+ | 方法论级创新 |

### 有效的改动模式

1. **穷举规则** — 明确要求"不遗漏任何条目"，比模糊的"尽量覆盖"有效得多
2. **自检步骤** — 生成后回看末尾 1/3 检查遗漏
3. **信息密度策略** — 用复合句打包多个事实（不是拆成多个条目）
4. **逐段扫描法** — 将"从全文提取"改为"逐段扫描后聚合"
5. **Skill 精简** — 过长的 Skill（>5KB）导致 LLM 注意力衰减
6. **关键规则置顶** — 最重要的 3 条规则放在 Skill 开头

### 失败的改动模式

1. **过度细化规则** — 规则越多越分散
2. **质量 vs 效率的直接冲突** — "缩短输出"类规则会伤害覆盖度
3. **字数限制** — 给 LLM 同时说两个矛盾要求会导致混乱
4. **重复失败策略** — discard 后再试同方向微调，几乎必败

## 评分计算

总分公式按 `framework/config.yaml` 中 `evaluation.total_formula` 计算。

## 执行细节

- **生成隔离**：生成必须通过 `framework/generate.py` 完成
- **评分隔离**：建议用独立子 agent（如 delegate_task）评分，防止自评虚高
- **改动粒度**：每轮 1-2 个改动，便于归因
- **方向多样性**：如果连续 discard，尝试完全不同的方向