# AI for Science 知识图谱工具包

<p align="center">
  <img src="bib_graph-little.png" alt="知识图谱预览" width="45%" />
  <img src="KG-3D-GRAPH.png" alt="3D 图可视化" width="45%" />
</p>

## 目录

1. [项目目标](#项目目标)
2. [仓库结构](#仓库结构)
3. [运行前置条件](#运行前置条件)
4. [端到端流程](#端到端流程)
5. [3D WebGL 可视化](#3d-webgl-可视化)
6. [故障排查与使用技巧](#故障排查与使用技巧)
7. [后续规划](#后续规划)

---

## 项目目标

本项目提供从海量 AI-for-Science 文献（BibTeX 导出）构建交互式知识图谱的完整流水线：

- 合并多个 Web of Science BibTeX 文件，生成统一的清洗输入 (@merge_ai_for_science_bib.py#1-68)。
- 借助 pandas / seaborn / matplotlib 进行数据清洗与探索分析 (@merge_ai_for_science_dataset.py#1-172; @eda_ai_for_science.py#1-358)。
- 将处理后的实体与关系导入 Neo4j，构建作者、关键词、机构、期刊与相似度网络 (@import_ai_for_science_merged.py#1-480; @import_bib.py#1-170)。
- 利用 NetworkX 直接从 Neo4j 中提取图谱并计算关键指标，识别高影响作者与热点主题 (@data_analysis.py#1-218; @networkx_global_analysis.py#40-210)。
- 按 PageRank 等指标筛选节点，导出可交互的 3D WebGL 图谱 (@export_webgl_graph.py#1-267; graph_webgl.html)。

最终成果包含静态可视化、统计报表以及可直接分享的 3D HTML 页面。

![EDA 概览](EDA-R.png)

---

## 仓库结构

| 路径 | 说明 |
| --- | --- |
| `AI-FOR-SCIENCE-DATA*.bib`, `WOS-TEST-KG-*.bib` | 原始 Web of Science BibTeX 数据集。 |
| `merge_ai_for_science_bib.py` | 将五个 BibTeX 文件合并为 `ai_for_science_merged.bib` (@merge_ai_for_science_bib.py#17-67)。 |
| `merge_ai_for_science_dataset.py` | 构建包含核心元数据的数据集（可选导出 CSV）(@merge_ai_for_science_dataset.py#47-167)。 |
| `eda_ai_for_science.py` | 生成多面板 EDA 图表与文本摘要 (@eda_ai_for_science.py#137-357)。 |
| `import_ai_for_science_merged.py` | 主导入脚本，负责约束、去重、关系构建等 (@import_ai_for_science_merged.py#13-480)。 |
| `import_bib.py`, `import_bib_00.py`, `import_bib_01.py` | 针对子数据集的快速导入脚本 (@import_bib.py#1-170)。 |
| `data_analysis.py` | 执行作者合作、引用、关键词共现等图分析 (@data_analysis.py#29-218)。 |
| `networkx_global_analysis.py` | 载入 Neo4j 完整图谱，输出 PageRank / Bridging 等指标 (@networkx_global_analysis.py#40-210)。 |
| `export_webgl_graph.py` | 采样核心节点与邻居，生成 WebGL HTML (@export_webgl_graph.py#47-267)。 |
| `viz_3d.py` | 使用 Plotly 直接预览 3D 图 (@viz_3d.py#1-50)。 |
| `graph_webgl.html`, `graph_webgl.json` | 3D 力导向图页面及对应数据。 |
| `EDA-R.png`, `KG-3D-GRAPH.png`, `final_graph.png`, `bib_graph-little.png` | README 使用的示例图片。 |
| `network_metrics_summary.csv` | `networkx_global_analysis.py` 的样例输出。 |
| `.venv/` | 本地 Python 虚拟环境（可选）。

---

## 运行前置条件

### 数据准备
- 需准备 `AI-FOR-SCIENCE-DATA1.bib` 至 `AI-FOR-SCIENCE-DATA5.bib` 五个文件。
- 可选：使用 `WOS-TEST-KG-00.bib` 等小数据集快速调试。

### Python 环境

PowerShell 示例：

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install pandas networkx neo4j matplotlib seaborn plotly bibtexparser
```

### Neo4j 数据库

- 推荐本地实例 `neo4j://127.0.0.1:7687`，凭据在各脚本开头统一配置 (@import_ai_for_science_merged.py#13-18; @data_analysis.py#6-11)。
- 无需 APOC 扩展；所有查询使用原生 Cypher。
- 处理大图时请根据硬件调整 Neo4j heap/page cache。

---

## 端到端流程

1. **合并原始 BibTeX 文件**
   ```powershell
   python merge_ai_for_science_bib.py
   ```
   生成规范化的 `ai_for_science_merged.bib`，并输出采集日志 (@merge_ai_for_science_bib.py#35-63)。

2. **（可选）构建表格化数据集**
   ```powershell
   python merge_ai_for_science_dataset.py
   ```
   查看终端字段汇总；如需落盘，设置 `SAVE_DATASET = True` (@merge_ai_for_science_dataset.py#119-167)。

3. **运行探索性数据分析**
   ```powershell
   python eda_ai_for_science.py
   ```
   输出六面板图表与多项统计，用于洞察年份、期刊、关键词等分布 (@eda_ai_for_science.py#137-357)。

4. **导入 Neo4j（完整流水线）**
   ```powershell
   python import_ai_for_science_merged.py --bib ai_for_science_merged.bib --no-reset
   ```
   支持去重、关键词同义归一、机构噪声过滤、合作边、共现边与相似度关系构建 (@import_ai_for_science_merged.py#144-475)。若需清库可加 `--reset`。

5. **轻量导入脚本**
   ```powershell
   python import_bib.py
   python import_bib_00.py
   python import_bib_01.py
   ```
   为子集数据提供快速验证环境 (@import_bib.py#51-170)。

6. **验证数据库连接**
   ```powershell
   python test_neo4j_conn.py
   ```
   检测驱动与基础 Cypher 执行是否正常 (@test_neo4j_conn.py#1-20)。

7. **图分析报表**
   - 作者合作 / 引文 / 关键词三层分析：
     ```powershell
     python data_analysis.py
     ```
     (@data_analysis.py#29-218)
   - 全图指标与 CSV 导出：
     ```powershell
     python networkx_global_analysis.py --directed --output network_metrics_summary.csv
     ```
     (@networkx_global_analysis.py#56-210)

8. **导出 3D 可视化子图**
   ```powershell
   python export_webgl_graph.py --output graph_webgl --core-candidate-limit 400 --core-keep 150
   ```
   包含 PageRank 尺寸映射 `safe_scale_values` 与邻居采样控制 (@export_webgl_graph.py#130-266)。

9. **Plotly 预览（可选）**
   ```powershell
   python viz_3d.py
   ```
   适合快速查看前 1000 条关系 (@viz_3d.py#19-49)。

10. **打开 WebGL 页面**
    双击 `graph_webgl.html` 或使用静态服务器访问，体验交互式 3D 力导向图。

---

## 3D WebGL 可视化

<p align="center">
  <img src="final_graph.png" alt="WebGL 导出示例" width="70%" />
</p>

- 节点颜色依据推断的社区类型（论文 / 作者 / 关键词 / 机构 / 研究领域），大小基于 PageRank 并设有上限以保持可读性 (@export_webgl_graph.py#140-159; @export_webgl_graph.py#223-245)。
- 点击节点自动平移相机，便于观察局部结构 (graph_webgl.html)。
- `graph_webgl.json` 存储原始数据，可复用到其他可视化框架。

---

## 故障排查与使用技巧

- **大规模导入**：通过 `--progress`、`--min-common-keywords` 调整吞吐与相似边阈值 (@import_ai_for_science_merged.py#438-475)。
- **Neo4j 内存**：图规模较大时请提升 page cache，必要时按批次导入。
- **关键词归一**：可在脚本中扩展同义词映射，保持社区标签一致 (@import_ai_for_science_merged.py#220-305)。
- **可视化粒度**：根据图密度调整 `--core-candidate-limit`、`--core-keep`、`--neighbors-per-core` (@export_webgl_graph.py#269-275)。
- **PowerShell 路径**：包含空格的路径需使用双引号包裹。

---

## 后续规划

1. 从 `Cited-References` 字段解析引用网络，丰富 Neo4j 模型。
2. 为 WebGL 页面补充悬浮提示，展示 PageRank、度数与社区信息。
3. 使用 Docker Compose 打包 Neo4j、ETL 脚本与静态站点，实现一键部署。
4. 构建定时任务或 CI 工作流，实现数据与图谱的自动更新。

欢迎在知识图谱的旅程中持续探索！
