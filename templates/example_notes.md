# Attention Is All You Need（注意力就是你所需要的一切）

- 元信息｜作者: Vaswani 等（Google Brain / Google Research / 多伦多大学）｜年份: 2017｜发表: NeurIPS 2017｜DOI/arXiv: arXiv:1706.03762｜类型: 研究论文（新架构 + 实验）｜语言: 英文
- 解析｜文件: attention.pdf ｜页数: 15 ｜解析器: pdfplumber ｜页码基准: PDF页码（与印刷页码一致，偏移 +0）｜扫描/OCR: 否｜双栏页: 3 ｜表格: 8
- 任务｜模式: 总结 ｜问题: 按论文章节做结构化笔记，给出依据 ｜case_id: example-attention ｜输出语言: 中文（术语保留英文）

## 0 一句话总结
论文提出 Transformer：完全依靠自注意力（不用循环和卷积）的编码器-解码器架构，在 WMT 2014 英德翻译上取得 28.4 BLEU、英法翻译 41.8 BLEU（单模型），且训练成本显著低于此前最佳模型【p.1¶12 "based solely on attention mechanisms, dispensing with recurrence and convolutions entirely"】【p.1¶12 "Our model achieves 28.4 BLEU on the WMT 2014 Englishto-German translation task"】。

## 1 研究问题与论证链
- 研究问题: 能否只用注意力机制（去掉循环与卷积）构建高质量、可高度并行训练的序列转换模型【p.2¶9 "the first transduction model relying entirely on self-attention"】。
- 动机: 循环网络的顺序计算阻碍训练并行化，序列越长越严重【p.2¶5 "sequential nature precludes parallelization within training examples"】。
- 前提与范围: 结论建立在（a）机器翻译任务（WMT 2014 英德/英法）与英语成分句法分析之上；（b）8 块 P100 GPU、base 模型 10 万步 / big 模型 30 万步的训练预算【p.7¶10 "We trained the base models for a total of 100,000 steps or 12 hours"】；（c）句子级序列（n 远小于 d 的情形）【p.7¶1】。
- 论证链:
  1. 问题：循环模型的顺序依赖限制并行 →【p.2¶5】
  2. 方案：自注意力 + 位置编码 + 前馈网络堆叠，编码器/解码器各 N=6 层 →【p.3¶4 "The encoder is composed of a stack of N = 6 identical layers"】【p.6¶6】
  3. 理论优势：每层路径长度 O(1)、顺序操作 O(1)、复杂度 O(n²·d)（表 1）→【p.6 表1】
  4. 实验发现：英德 28.4 BLEU、英法 41.0/41.8 BLEU，训练 3.5 天 →【p.8¶10】【p.8¶11】
  5. 消融：单头注意力比最佳设置差 0.9 BLEU；更大模型更好；dropout 有助于避免过拟合 →【p.9¶17】【p.9¶19】
  6. 迁移：成分句法分析上仅次于 RNNG，优于 BerkeleyParser →【p.10¶3】
  7. 结论：Transformer 可显著更快训练并达到新 SOTA →【p.10¶7 "the Transformer can be trained significantly faster than architectures based on recurrent or convolutional layers"】

## 2 章节总结（按原文章节顺序）

### 2.1 Abstract【p.1¶10】
- 要点: 提出 Transformer；两个翻译任务上质量更优、更可并行、训练时间显著更少；28.4 BLEU（英德）、41.8 BLEU（英法，训练 3.5 天）；可泛化到成分句法分析【p.1¶12 "more parallelizable and requiring significantly less time to train"】。
- 承接: 以摘要形式预告第 3-7 节的全部主张。

### 2.2 1 Introduction【p.2¶1】
- 目的: 说明循环/卷积模型的顺序计算与长距离依赖路径问题。
- 方法: 文献论证（无实验）。
- 结果: 指出自注意力可并行、路径短，并列举本文三项贡献（首次完全基于注意力的转换模型、训练快、泛化）。
- 结论: Transformer 是首个完全依赖自注意力计算输入输出表示的转换模型【p.2¶9】。
- 局限: 无量化对比，动机性陈述。
- 承接: 引出第 2 节对相关工作的定位。

### 2.3 2 Background【p.2¶6】
- 目的: 说明用 CNN 降低顺序计算的既有工作（Extended Neural GPU、ByteNet、ConvS2S）以及自注意力的先前用法。
- 结论: 这些模型仍以卷积为基本构件；本文的区别是完全不用循环与卷积【p.2¶9 "without using sequencealigned RNNs or convolution"】。
- 承接: 定义差异后进入具体架构（第 3 节）。

### 2.4 3 Model Architecture【p.2¶10】
- 方法: 编码器把输入序列映射为连续表示 z，解码器自回归生成输出；整体使用堆叠自注意力 + 逐位置全连接层【p.3¶2】。
- 条件: 所有子层及嵌入层输出维度 d_model = 512 以便残差连接【p.3¶4 "produce outputs of dimension d = 512"】。
- 结论: 架构总览——编码器/解码器 + 堆叠自注意力 + 逐位置前馈，d_model=512。
- 承接: 以下 3.1-3.5 分述各组件。

#### 2.4.1 3.1 Encoder and Decoder Stacks【p.3¶3】
- 方法: 编码器 N=6 层，每层含多头自注意力 + 前馈网络，均带残差连接与层归一化；解码器额外插入第三子层（对编码器输出做多头注意力），并用掩码阻止向左信息流【p.3¶4】【p.3¶6】。
- 承接: 为 3.2 的注意力定义做准备。

#### 2.4.2 3.2 Attention【p.3¶7】
- 方法: 注意力 = 查询与键值对集合到输出的映射，输出为值的加权和，权重由查询与键的相容函数计算【p.3¶8】。
- 承接: 3.2.1、3.2.2 给出具体形式。

#### 2.4.2.1 3.2.1 Scaled Dot-Product Attention【p.4¶4】
- 方法: 点积除以 √d_k 后 softmax；选择点积而非加性注意力是因为在实践中更快、更省空间【p.4¶15 "dot-product attention is much faster and more space-efficient in practice"】。
- 结论: 对较大 d_k，不缩放的点积会把 softmax 推入梯度极小的区域，因此需要缩放【p.4¶22 "we scale the dot products"】。
- 公式: 式(1)【p.4 式(1)】。

#### 2.4.2.2 3.2.2 Multi-Head Attention【p.4¶24】
- 方法: 用 h=8 组学习的线性投影并行做注意力，每组 d_k = d_v = d_model/h = 64，再拼接投影【p.5¶10 "we employ h = 8 parallel attention layers, or heads"】。
- 结论: 多头让模型同时关注不同表示子空间与位置；单头平均会抑制这一点【p.5¶2】。
- 承接: 3.2.3 说明三种用法。

#### 2.4.2.3 3.2.3 Applications of Attention in our Model【p.5¶13】
- 方法: 三种用法——编码器-解码器注意力（查询来自解码器上一层，键值来自编码器输出）；编码器自注意力；带掩码的解码器自注意力【p.5¶13 "The Transformer uses multi-head attention in three different ways"】。
- 承接: 进入 3.3 的另一子层。

#### 2.4.3 3.3 Position-wise Feed-Forward Networks【p.5¶16】
- 方法: 每层含逐位置相同的两层全连接网络（ReLU），内层维度 d_ff = 2048；式(2)【p.5¶21 "d = 2048"】【p.5 式(2)】。
- 承接: 3.4 讲嵌入与 softmax。

#### 2.4.4 3.4 Embeddings and Softmax【p.5¶23】
- 方法: 学习的嵌入（维度 d_model），两个嵌入层与 pre-softmax 线性变换共享权重矩阵，嵌入乘以 √d_model【p.5¶26 "we share the same weight matrix"】。
- 承接: 3.5 补充位置信息。

#### 2.4.5 3.5 Positional Encoding【p.6¶5】
- 方法: 用不同频率的正余弦函数作位置编码，波长从 2π 到 10000·2π 成几何级数，与嵌入相加【p.6¶9 "we use sine and cosine functions of different frequencies"】。
- 结论: 学习式与正弦式结果几乎相同；选正弦式是因为可能更好地外推到更长的序列【p.6¶18 "it may allow the model to extrapolate to sequence lengths longer"】。
- 承接: 第 4 节解释为何选自注意力。

### 2.5 4 Why Self-Attention【p.6¶19】
- 方法: 从三个维度比较自注意力、循环、卷积层：每层计算复杂度、可并行的最少顺序操作数、任意两位置间最长路径（表 1）。
- 结果: 自注意力层路径长度 O(1)、顺序操作 O(1)；当 n 小于 d（句子级常见情形）时复杂度优于循环层【p.6¶24 "a self-attention layer connects all positions with a constant number of sequentially executed operations"】。
- 副作用: 自注意力可能带来更好的可解释性（附录展示注意力分布）。
- 局限: 复杂度优势依赖 n < d；长序列需用受限自注意力【p.6¶23】。
- 结论: 三个维度上自注意力层均有优势（在句子级序列上）。
- 承接: 第 5 节给出训练配置。

### 2.6 5 Training【p.7¶5】
- 数据: WMT 2014 英德约 450 万句对（BPE 词表约 37000）；英法 36M 句（换算 3600 万句；32000 word-piece）【p.7¶8 "consisting of about 4.5 million sentence pairs"】。
- 硬件: 一台机器 8 块 P100；base 每步 0.4 s、10 万步（12 小时）；big 每步 1.0 s、30 万步（3.5 天）【p.7¶10】。
- 优化器: Adam（β1=0.9, β2=0.98, ε=1e-9），学习率先线性升温 warmup_steps=4000 再按步数平方根倒数下降，式(3)【p.7¶17 "We used warmup_steps = 4000"】。
- 正则: 残差 dropout（P_drop=0.1）、标签平滑 ε_ls=0.1；标签平滑损害困惑度但提高 BLEU【p.8¶7 "hurts perplexity, as the model learns to be more unsure, but improves accuracy and BLEU score"】。
- 结论: 训练配方——8×P100、10 万/30 万步、warmup 4000、dropout 0.1、标签平滑 0.1。
- 承接: 第 6 节给出结果。

### 2.7 6 Results【p.8¶8】
- 结论: big 模型英德 28.4 BLEU（超过此前最佳含集成的模型 2.0 BLEU 以上），训练 3.5 天【p.8¶10】；英法 41.0 BLEU，训练成本不到此前最佳模型的 1/4【p.8¶11 "at less than 1/4 the training cost of the previous state-of-the-art model"】。
- 承接: 6.1-6.3 分述。

#### 2.7.1 6.1 Machine Translation【p.8¶9】
- 结果: 见 2.7；base 模型取最后 5 个检查点平均，big 取 20 个；beam size=4，长度惩罚 α=0.6。
- 边界: 摘要写英法 41.8 BLEU，正文 6.1 写 41.0 BLEU（big 模型，dropout 0.1）——材料内部数值不一致【p.1¶12 "BLEU score of 41.8"】vs【p.8¶11 "achieves a BLEU score of 41.0"】。

#### 2.7.2 6.2 Model Variations【p.8¶14】
- 结果（表 3，newstest2013 开发集）: 单头 24.9 BLEU（比最佳少 0.9）；头数过多质量下降；减小键维度 d_k 损害质量；更大模型更好；dropout 有助于避免过拟合；学习式位置编码与正弦式几乎相同（25.7 vs 25.8）【p.9¶17】【p.9¶19 "nearly identical results to the base model"】【p.9 表3】。
- 承接: 6.3 检验泛化。

#### 2.7.3 6.3 English Constituency Parsing【p.9¶20】
- 数据: WSJ 约 4 万句；半监督设置约 17M 句（换算 1700 万）【p.9¶23】。
- 结果: 除 RNNG 外优于所有此前报告模型；仅用 WSJ 训练也优于 BerkeleyParser（表 4）【p.10¶3 "yielding better results than all previously reported models with the exception of the Recurrent Neural Network Grammar"】【p.10 表4】。
- 承接: 第 7 节总结。

### 2.8 7 Conclusion【p.10¶5】
- 结论: Transformer 是首个完全基于注意力的序列转换模型；翻译任务上训练显著更快并达到新 SOTA【p.10¶6 "the first sequence transduction model based entirely on attention"】。
- 展望: 扩展到文本以外的模态、研究局部受限注意力以处理图像/音频/视频等大输入输出、让生成更少顺序化。
- 局限: 作者未讨论推理成本与小数据场景的系统性评估。
- 承接: 收束全文；附录 A 给出注意力可视化。

## 3 论文卡片（可横向比较）

| 字段 | 内容 | 依据 |
|---|---|---|
| 研究问题 | 如何在不使用循环/卷积的前提下构建高质量且可并行训练的序列转换模型 | 【p.2¶9 "relying entirely on self-attention"】 |
| 数据 | WMT 2014 英德 450 万句对；英法 36M 句；WSJ 40K 句 / 17M 句（半监督） | 【p.7¶8 "4.5 million sentence pairs"】【p.9¶23】 |
| 方法 | 编码器-解码器各 N=6 层；多头自注意力（h=8, d_k=d_v=64）；逐位置前馈网络 d_ff=2048；正弦位置编码；残差 + 层归一化 | 【p.3¶4】【p.5¶10】【p.5 式(2)】 |
| 条件 | 8×P100；base 10 万步/12 h，big 30 万步/3.5 天；Adam + warmup 4000；dropout 0.1（big 0.3，英法 0.1）；标签平滑 0.1 | 【p.7¶10】【p.7¶17】 |
| 主要发现 | 英德 28.4 BLEU、英法 41.0 BLEU；训练成本远低于此前最佳模型；成分句法分析仅次于 RNNG | 【p.8¶10】【p.8¶11】【p.10¶3】 |
| 结论 | 完全基于注意力的架构可行且更易并行、训练更快 | 【p.10¶7 "trained significantly faster"】 |
| 前提 | 结论限定在句子级序列（n < d）与所报告的训练预算下；长序列需受限注意力 | 【p.6¶23】【p.7¶1】 |
| 局限 | 复杂度 O(n²·d)；推理时自回归生成仍顺序；小数据场景仅在一个任务上验证 | 【p.6 表1】【p.10¶7 "Making generation less sequential"】 |

## 4 知识点条目（可检索）

### K1 Transformer｜别名: 变换器｜英文: Transformer
- 定义: 完全基于注意力机制、不用循环与卷积的编码器-解码器序列转换架构【p.1¶12 "the Transformer, based solely on attention mechanisms"】。
- 出处: 【p.2¶10 "3 Model Architecture"】【p.3¶2】
- 关联: K2, K3, K4

### K2 缩放点积注意力｜别名: Scaled Dot-Product Attention, 点积注意力｜英文: scaled dot-product attention
- 定义: 注意力权重 = softmax(QKᵀ/√d_k)，用 √d_k 缩放防止大 d_k 时 softmax 进入小梯度区【p.4¶22 "we scale the dot products"】。
- 出处: 【p.4¶4 "3.2.1 Scaled Dot-Product Attention"】【p.4 式(1)】
- 关联: K3

### K3 多头注意力｜别名: multi-head attention, MHA｜英文: multi-head attention
- 定义: 将查询、键、值用 h 组学习的线性投影分别做注意力再拼接输出，使模型能同时关注不同表示子空间【p.5¶2 "jointly attend to information from different representation subspaces"】。
- 出处: 【p.4¶24 "3.2.2 Multi-Head Attention"】
- 关联: K2, K1

### K4 位置编码｜别名: 正弦位置编码, positional encoding｜英文: positional encoding
- 定义: 加在输入嵌入上的、表示相对或绝对位置信息的向量；本文用不同频率正余弦函数【p.6¶6 "we must inject some information about the relative or absolute position of the tokens"】。
- 出处: 【p.6¶5 "3.5 Positional Encoding"】【p.6 式】
- 关联: K1

## 5 证据与边界

### 5.1 已报告（可直接引用）
- 英德 28.4 BLEU、英法 41.8 BLEU（摘要）【p.1¶12】
- 英法 41.0 BLEU（正文 6.1）【p.8¶11】
- 训练 3.5 天、8 块 P100【p.7¶10 "The big models were trained for 300,000 steps (3.5 days)"】
- 单头比最佳少 0.9 BLEU；学习式与正弦位置编码结果几乎相同【p.9¶17】【p.9¶19】

### 5.2 未报告（原文没有）
- 推理延迟 / 解码吞吐｜已检查位置: 第 6 节 p.8-9、附录 p.13-15
- 与卷积模型在长序列（n > d）下的实测比较｜已检查位置: 第 4 节 p.6-7（仅理论复杂度）
- 英德 big 模型在测试集上逐项 BLEU 显著性检验或多次运行方差｜已检查位置: 第 6 节

### 5.3 无法判断（材料不足或存在冲突）
- 英法最终 BLEU 到底是 41.0 还是 41.8｜原因: 摘要与正文数值不一致｜需要: 对照 Table 2 原表或正式版论文
- 自注意力"更可解释"的实际程度｜原因: 仅为定性陈述与附录可视化，无量化指标

### 5.4 材料内部冲突
- 摘要"41.8 BLEU"【p.1¶12 "BLEU score of 41.8"】 vs 正文 6.1"41.0"【p.8¶11 "BLEU score of 41.0"】

## 6 复用说明
- 机器可判定: 本笔记全部数值（28.4、41.0、41.8、0.9、4000、2048、64 等）均经 check_notes.py 在原文中核对；所有带引文锚点经逐字核验。
- 需人工确认: 表 1/3/4 的逐行读数（仅引用了正文叙述的数字）；式(1)-(3) 的符号以公式渲染为准。

## 7 运行状态
- 状态: 成功
- 原因: 15 页全部有文字层，章节 1-7 与附录均被阅读；所有章节都有笔记与锚点；1 处材料内部冲突已标注。
- 不确定: 英法 BLEU 41.0/41.8 的取舍需人工确认（见 5.3）。
