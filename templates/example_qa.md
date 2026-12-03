# Attention Is All You Need（问答范例）

- 元信息｜作者: Vaswani 等 ｜年份: 2017 ｜发表: NeurIPS 2017 ｜DOI/arXiv: arXiv:1706.03762 ｜类型: 研究论文 ｜语言: 英文
- 解析｜文件: attention.pdf ｜页数: 15 ｜解析器: pdfplumber ｜页码基准: PDF页码 ｜印刷页码偏移: +0 ｜扫描/OCR: 否 ｜双栏页: 3
- 任务｜模式: 问答 ｜问题: 与此前最佳模型相比，Transformer 的训练成本如何？给出依据。 ｜case_id: example-qa ｜输出语言: 中文（术语保留英文）

## 0 答案
Transformer 的训练成本显著低于此前最佳模型：big 模型在 8 块 P100 上训练 30 万步（3.5 天），base 模型 10 万步（12 小时）【p.7¶10 "The big models were trained for 300,000 steps (3.5 days)"】；英法任务上 big 模型的训练成本不到此前最佳模型的 1/4【p.8¶11 "at less than 1/4 the training cost of the previous state-of-the-art model"】；英德任务上连 base 模型也以"远低于任何竞争模型的训练成本"超过所有已发表模型与集成【p.8¶10 "at a fraction of the training cost of any of the competitive models"】。适用范围：机器翻译任务、8×P100 硬件、作者报告的步数设置；推理成本原文未报告。

## 1 论文骨架与问题的关系

| 章节（原文标题） | 一句话目的 | 与问题的关系 | 锚点 |
|---|---|---|---|
| Abstract【p.1¶10】 | 概述架构与主要结果 | 预告"训练成本只是文献最佳模型的一小部分" | 【p.1¶12 "a small fraction of the training costs of the best models from the literature"】 |
| 1 Introduction【p.2¶1】 | 说明循环模型的顺序计算问题 | 训练快的动机来源 | 【p.2¶5 "sequential nature precludes parallelization within training examples"】 |
| 2 Background【p.2¶6】 | 定位与卷积/自注意力先前工作的区别 | 间接相关（说明"完全不用循环/卷积"的差异） | 【p.2¶9 "without using sequencealigned RNNs or convolution"】 |
| 3 Model Architecture【p.2¶10】 | 定义编码器-解码器与各组件 | 成本的结构基础（并行性来自自注意力） | 【p.3¶4 "The encoder is composed of a stack of N = 6 identical layers"】 |
| 4 Why Self-Attention【p.6¶19】 | 比较复杂度、顺序操作数、路径长度 | 成本优势的理论依据 | 【p.6¶24 "a self-attention layer connects all positions with a constant number of sequentially executed operations"】 |
| 5 Training【p.7¶5】 | 数据、硬件、步数、优化器、正则 | 成本的直接数值来源 | 【p.7¶10 "each training step took about 0.4 seconds"】 |
| 6 Results【p.8¶8】 | BLEU 结果与训练成本对比表 | 答案的核心证据 | 【p.8¶10 "establishing a new state-of-the-art BLEU score of 28.4"】 |
| 7 Conclusion【p.10¶5】 | 总结与展望 | 作者对"训练显著更快"的总结 | 【p.10¶7 "the Transformer can be trained significantly faster than architectures based on recurrent or convolutional layers"】 |

## 2 证据链（逐条主张）
- 主张 1: big 模型训练 30 万步 / 3.5 天，每步 1.0 s，8×P100｜置信度: 高｜依据: 【p.7¶10 "We trained our models on one machine with 8 NVIDIA P100 GPUs"】
- 主张 2: base 模型训练 10 万步 / 12 小时，每步 0.4 s｜置信度: 高｜依据: 【p.7¶10 "We trained the base models for a total of 100,000 steps or 12 hours"】
- 主张 3: 英法任务训练成本不到此前最佳单模型的 1/4｜置信度: 高｜依据: 【p.8¶11 "at less than 1/4 the training cost of the previous state-of-the-art model"】
- 主张 4: 英德任务上 base 模型也超过所有已发表模型与集成，训练成本只是竞争模型的一小部分｜置信度: 高｜依据: 【p.8¶10 "Even our base model surpasses all previously published models and ensembles"】
- 主张 5: 摘要称训练成本为文献最佳模型的"一小部分"（3.5 天）｜置信度: 高｜依据: 【p.1¶12 "after training for 3.5 days on eight GPUs"】
- 反证 / 限制条件: 成本优势在句子级序列（n < d）成立；长序列复杂度 O(n²·d) 不利；推理成本未报告【p.6¶24】

## 3 边界

### 3.1 已报告
- 训练步数、时长、硬件、每步耗时【p.7¶10】
- 与此前模型的训练成本（FLOPs）对比（表 2）【p.8 表2】
- "不到 1/4"的定性比较【p.8¶11 "at less than 1/4 the training cost of the previous state-of-the-art model"】

### 3.2 未报告（原文没有）
- 推理（解码）延迟与吞吐｜已检查位置: 第 6 节 p.8-9、第 7 节 p.10、附录 p.13-15
- 电费/金钱成本｜已检查位置: 第 5.2 节 p.7
- 多次运行的训练时间方差｜已检查位置: 第 5 节

### 3.3 无法判断（材料不足或存在冲突）
- 表 2 中 FLOPs 的具体数值与"1/4"的精确换算｜原因: 表格文本拆列不可靠，仅能引用正文叙述｜需要: 原表人工核对

### 3.4 材料内部冲突
- 英法 BLEU 摘要 41.8【p.1¶12 "BLEU score of 41.8"】 vs 正文 41.0【p.8¶11 "achieves a BLEU score of 41.0"】｜与成本结论无关，但影响"最佳模型"口径

## 4 复用说明
- 机器可判定: 6 条主张的引文锚点与全部数值经 check_notes.py 核验。
- 需人工确认: 表 2 的 FLOPs 列。

## 5 运行状态
- 状态: 成功
- 原因: 15 页全部可读；问题相关的 3 个章节（5、6、摘要）逐字核验；骨架表列出全部 7 个一级章节；1 处材料内部冲突已标注。
- 不确定: 无
