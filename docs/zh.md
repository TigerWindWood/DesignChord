# DesignChord

**测试和比较蛋白质序列生成模型。**

DesignChord 可以让不同模型针对同一蛋白质骨架生成序列，也可以读取保存的模型输出。每条记录保留来源，便于追溯各模型的结果。

## 如何解读模型差异

- **序列组成**  通过氨基酸频率和长度分布比较各模型的输出。重复生成的序列按出现次数计入。
- **模型间重合**  查看哪些模型在相同的预测条件下给出了相同序列。重合度按不同来源标签（`method`）的数量计算，同一标签重复出现只计一次。比较模型时，建议每个模型固定使用一个标签。
- **结构对照**  有结构预测结果时，可以比较预测结构和参考结构的差异。预测置信度单独报告，实际折叠与功能仍需实验验证。

内置的离线流程演示使用固定的模拟数据，方便检查报告内容和文件衔接。示例结果不能用于判断真实模型的表现。

## 文档

[项目首页](../README.md) · [安装](install.md) · [工作流程与评估方法](workflow.md)

- [序列来源与模型间重合](workflow.md#sequence-provenance-and-method-overlap)
- [结构指标与汇总方法](workflow.md#structural-metrics-and-aggregation)
- [与核磁共振构象集合对照](workflow.md#compare-a-prediction-with-an-nmr-ensemble)
- [核验归档结果](verification.md)
- [复核 ProteinGym 公开结果](../examples/verification/proteingym/README.md)
