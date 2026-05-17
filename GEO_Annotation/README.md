# GEO_Annotation

DataMiner 的本地注释资源库。Agent 处理 GEO 数据时，**先查这里**，命中就跳过下载，直接用。

## 文件结构

```
GEO_Annotation/
├── registry.csv              # 索引：描述本地有什么资源
├── GPL/                      # 531 个独立 GPL 平台注释文件
│   ├── GPL570.csv            # 每个文件: probe_id, gene_symbol
│   ├── GPL96.csv
│   ├── GPL13158.csv
│   ├── ...                   # 531+ 平台
│   ├── Generic_human_ncbiIds.csv
│   └── Generic_mouse_ncbiIds.csv
├── anno_grch38.csv           # 人类 GRCh38 基因注释 (66K 基因)
├── anno_gc_vm32.csv          # 小鼠 GENCODE vM32 注释 (57K 基因)
├── ncbi_trans2gene.csv       # NCBI 基因交叉引用 (238K 行)
└── README.md
```

## Agent 使用方式

Agent 通过 `acquire.py` 中的工具函数访问这些资源：

```python
from acquire import check_local_annotation, list_local_annotations, save_new_annotation

# 检查某个 GPL 平台是否有本地注释
path = check_local_annotation("GPL570")
if path:
    import pandas as pd
    gpl = pd.read_csv(path)  # columns: probe_id, gene_symbol

# 列出所有可用资源
info = list_local_annotations()
# → {"gpl_platforms": ["GPL32", "GPL33", ..., "GPL570", ...],
#    "genome_annotations": ["anno_grch38.csv", "anno_gc_vm32.csv"],
#    "gene_crossrefs": ["ncbi_trans2gene.csv"]}

# 处理新平台后保存供复用
save_new_annotation("GPL99999", probe_gene_df)
```

## 优先级策略

```
1. 芯片数据 → check_local_annotation(GPL_ID) → 命中则直接用
   └── 未命中 → 下载 GPL 注释 → 清洗 → save_new_annotation() 保存

2. RNA-seq → NCBI 统一 count 数据 → Gene ID 用 ncbi_trans2gene.csv 转换

3. 基因坐标/biotype → anno_grch38.csv (人类) 或 anno_gc_vm32.csv (小鼠)
```

## 各文件说明

### GPL/ 目录（531 个独立平台文件）

每个文件格式统一：`probe_id,gene_symbol`

| 属性 | 规范 |
|------|------|
| 分隔符 | 逗号 `,` |
| 编码 | UTF-8 |
| 多基因 | 已展开为独立行（一个 probe 对应一个 gene） |
| 空白 | 已 trim |

### anno_grch38.csv

| 列 | 说明 |
|----|------|
| `ensembl_gene_id` | Ensembl 基因 ID |
| `eff_length` | 有效转录本长度 |
| `gc_content` | GC 含量 |
| `entrez_id` | NCBI Entrez Gene ID |
| `gene_symbol` | HGNC 基因 symbol |
| `chr`, `start`, `end`, `strand` | 基因组坐标 |
| `biotype` | 基因类型 (protein_coding 等) |
| `description` | 基因描述 |

### anno_gc_vm32.csv

小鼠 GENCODE vM32 注释，列结构类似 anno_grch38.csv。

### ncbi_trans2gene.csv

| 列 | 说明 |
|----|------|
| `symbol` | 官方基因 symbol |
| `ncbi_gene_id` | NCBI Gene ID（RNA-seq count 数据的 key） |
| `hgnc_id`, `swissprot_id`, `ensembl_gene_id`, `omim_id` | 交叉 ID |
| `synonyms` | 同义词（每个同义词单独一行） |
| `chromosome`, `gene_type` | 染色体和基因类型 |

## 新增 GPL 平台

Agent 遇到本地没有的 GPL 平台时自动执行：

```python
from acquire import save_new_annotation
# 1. 下载 GPL 注释 → 2. 提取 probe_id + gene_symbol → 3. 清洗展开
# 4. 保存：
save_new_annotation("GPLxxxxx", cleaned_df)
# 文件自动写入 GPL/GPLxxxxx.csv，下次直接可用
```

## 数据契约

| 属性 | 规范 |
|------|------|
| 格式 | CSV, UTF-8 |
| 缺失值 | 字面量 `NA` |
| 列名 | `snake_case` |
| 多基因 | 展开为独立行 |
