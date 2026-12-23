# DesignChord 中文指南

[项目首页](../README.md) · [参数与输出说明](workflow.md)

DesignChord 关注两个问题。不同设计模型能否提出同一条序列？对同一条序列，AF3 在不同随机种子下能否复现预期骨架？

第一步按设计方法统计支持数，第二步逐个检查 AF3 预测。两个阶段分开记录，方便你在提交大批量任务前看清实际交集。

## 先跑一个离线示例

在 Linux 或 macOS 上使用 Python 3.10 及以上版本。建议复用已有 Python 解释器，新建环境安装 DesignChord。各个模型仍使用各自的环境。

```bash
git clone https://github.com/TigerWindWood/DesignChord.git
cd DesignChord
conda env create -p "$PWD/.conda" -f environment.yml
conda activate "$PWD/.conda"
python -m pip install --no-index --no-build-isolation --no-deps .
python -m pip check
designchord doctor
designchord demo -o demo-run
```

共享节点先查看已有软件模块。新环境只负责运行 DesignChord，其他模型可以保留自己的 Conda 环境。若网络受限，可[从现有 Conda 缓存建立独立环境](install.md#offline-conda-cache)。

打开 `demo-run/run/report/index.html`。示例包含 5 条记录、3 个去重输入、1 个共有候选和 12 份模拟样本。全部坐标和分数均为演示数据，不涉及真实模型推理。

## 先筛选，再提交 AF3

每种方法单独提供 FASTA，或合并成 [示例表格](../examples/proposals.tsv)。表格的 `method` 是设计方法，`id` 是原记录编号，`sequence` 是完整单链序列。可加 `reference` 列，填写对应的单链 PDB 或 mmCIF 文件。表内路径相对于表格所在目录。

```bash
designchord prepare -c examples/shared.json -o runs/first
cat runs/first/support.tsv
```

- `min_methods` 默认是 2。同一方法多次提出相同序列只计一次，AF3 的 seed 和 sample 都不增加方法数。
- `shared_only` 设为 `true` 时只为共有候选生成 AF3 输入。默认值为 `false`，会保留所有去重输入，方便比较。
- `support.tsv` 保留全部去重输入、方法名、方法数和是否入选。`origins.tsv` 保存每条原始记录与任务编号的对应关系。
- `inputs/` 下每个 JSON 对应一项选中的预测任务。原始输入与配置有变动时，另建运行目录。

对普通序列，共有候选要求去除空白、统一大小写后全长完全相同。两个模型在同一骨架上设计出不同序列，也会分开统计。交集为空时先检查方法命名和实际序列，再看各自的骨架恢复情况。不要把不同随机种子标成不同方法。

## 接入已有工具

| 使用情形 | 操作 |
| --- | --- |
| 已有 ProteinDJ 结果 | 在 `sources` 里填入包含 `results/all_designs.csv` 的目录，并标明真实设计方法。仅导入单链序列记录。 |
| 已有目标骨架 | 参考 [design.json](../examples/design.json)，提供自己的单链 PDB，分别指定 ProteinMPNN 和 ESM-IF1 的解释器与脚本。 |
| 从头生成骨架 | 在 `design` 下配置可选的 RFdiffusion 单链骨架生成步骤。骨架来源不参与序列投票。 |
| 已有 AF3 输入 | 参考 [native.json](../examples/native.json)，给出单个 JSON 或只含 AF3 任务的文件夹。可检查未修饰蛋白的单链和多链任务。 |
| 已有 AF3 结果 | 用相应输入建立计划，随后用 `collect --results` 汇总，可跳过推理。 |

配置中的相对路径以 JSON 配置文件所在目录为准。模型代码、权重与数据库由用户自行提供。请将本地路径放在 `local.json` 等独立文件中。不要公开包含个人数据、运行路径或参数的运行目录。

## 在 CPU 上核对两个模型

[双模型示例](../examples/design_cpu.json) 使用同一份单链 PDB，分别从 ProteinMPNN 和 ESM-IF1 采样一次。后者使用本地权重和 fair-esm 2.0.0 的 CPU 接口。[运行说明](workflow.md#check-both-sequence-engines-on-a-cpu) 列出了实际测试的软件版本和环境变量。该示例只准备输入，不会自动启动 AF3。

对 NMR 结构，请先分离各构象。相同方法在不同构象上得到的相同序列仍然只有一票。跨机器比较时应记录权重、解释器、依赖版本和设备，单独固定随机种子无法保证逐字符复现。

## 调度与续跑

若使用独立调度系统，把准备好的 `inputs/` 交给现有 AF3 程序，保留任务名、种子和样本编号。AF3 原生输入沿用其中的 `modelSeeds`。配置中的 `af3.samples` 指**每个 seed 的样本数**，必须与实际运行一致。对于已有 MSA 和模板的原生输入，程序会跳过特征搜索。

```bash
designchord prepare -c examples/native.json -o runs/import
designchord collect -o runs/import --results /path/to/af3_outputs
```

如果希望由 DesignChord 启动 AF3，可复制 [af3.json](../examples/af3.json) 到同一目录下的 `local.json`，填写解释器、程序、模型与数据库路径。普通序列默认使用 `msa_free`。需要搜索时设为 `search`。示例参数只用于说明格式。

```bash
designchord doctor -c examples/local.json
designchord doctor -c examples/local.json --af3-cpu-test runs/check-af3
designchord prepare -c examples/local.json -o runs/batch
designchord worker -o runs/batch --stage features
designchord worker -o runs/batch --stage inference
designchord collect -o runs/batch
```

第一条命令只检查依赖、执行文件和目录。第二条会实际启动配置的 AF3 程序，处理六个残基的人工单链，核对生成的 JSON。它关闭推理，显式提供空 MSA 和模板，无法验证数据库搜索、模型权重和 GPU 推理。每次测试需要新的输出目录。

不指定 `--job` 时串行处理全部任务。可按 `jobs.txt` 拆分任务，每个作业传入一个 `--job`，由本地调度器分配 CPU 和 GPU。特征阶段和推理阶段均完成后再汇总。已有有效输出会被复核并沿用。无效输出需加 `--retry`，新结果验证通过后才会归档旧结果。

使用 Nextflow 时，第一次传入 `--settings` 建立计划，续跑时只传 `--out`。默认使用本地执行器。集群通过独立配置设置执行器、队列和资源，所有进程需要访问同一份源码、运行目录和依赖。若启用 GPU 设计程序，准备阶段也要分配相应资源。

```bash
nextflow run main.nf --settings tests/offline.json --out runs/smoke
nextflow run main.nf --out runs/smoke
```

这两条命令调用模拟程序，用于检查 Nextflow 的调度与续跑。真实预测时替换配置文件并使用新的运行目录。

## 查看结果

结果根目录应包含每个任务的子目录，任务下为 `seed-S_sample-I/`。程序不会把根目录中的最佳模型重复计数。单独保留最佳模型无法完成全样本分析。

| 文件 | 用途 |
| --- | --- |
| `report/candidates.tsv` | 每项任务的完整性、方法来源、每种指标的汇总和任务内最佳模型。 |
| `report/shared.tsv` 与 `report/shared.fasta` | 方法数达标且全部预期样本通过文件和身份核对的候选。 |
| `report/samples.tsv` | 每个 seed 和 sample 对应的分数、路径及错误。 |
| `report/recovery.tsv` | 逐样本与参考骨架做 Cα 刚体叠合后的 RMSD，单位为 Å。 |
| `report/origins.tsv` | 按原始提案分别汇总骨架恢复结果。 |
| `report/retry.txt` | 缺失或不一致的任务编号。 |
| `report/status.json` | 样本总数、完成数与模拟数据标记。 |

pTM、ipTM 和 Cα pLDDT 先在各个 seed 内取中位数，再跨 seed 取中位数。单体的 ipTM 留空。结构叠合要求参考与预测长度一致、残基顺序一一对应，不做缺口补齐。相同预测可以分别关联多个参考骨架。

`shared` 表示方法共同提出且结果完整。它本身没有设置置信度或 RMSD 门槛，也不能证明存在结合、具有功能或实验条件下能够正确折叠。外部导入的预测若缺少运行记录，程序无法确认其模型版本、权重及特征来源。

## 与整组 NMR 构象比较

若参考结构含多个构象，可以在安装 DesignChord 后，从仓库根目录运行下面的命令。参考文件应保留全部构象，各预测文件各含一个模型，文件名互不重复。输出目录需要是新目录。

```bash
python scripts/compare_ensemble.py --ensemble reference.pdb --out runs/comparison model1.cif model2.cif
```

脚本按残基顺序逐个叠合单链结构。预测与参考的序列可以不同，长度和位置需要一一对应。参考文件的各构象须保持链名、残基编号、顺序和种类一致。逐构象 RMSD 写入 `per_conformer.tsv`，单位为 Å。`summary.tsv` 给出最小值、中位数、最大值和最近构象在文件中的序号，从 1 开始。建议同时保留设计时所用构象的 RMSD。同一组 NMR 构象不增加独立设计方法数。
