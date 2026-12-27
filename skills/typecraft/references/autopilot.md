## 配图流程（仅限需要配图的任务）

## 一、核心硬性约定（写稿与出图阶段必须遵守）

1. **插图定位符格式与防遮挡红线（与引擎强绑定）**
   - 必须独占一个普通正文段落，前后各留空行：
     ```markdown
     【此处插入图 1.1 系统总体架构图】
     ```
   - 编号至少包含两级数字（如 `1.1`、`2.1.3`）；同号重复引用时图名必须逐字一致。
   - **严禁**把定位符放进表格单元格、标题行、代码块，或与正文混在同一行。
   - **严禁图片与表格直接相连**（无论是“上表下图”还是“上图下表”）：在 Word/WPS 中表格与相邻图片易发生边框覆盖或遮挡。表格与插图标记之间**必须插入一段承上启下的过渡说明文字**（例如引出下文图表或总结上文表/图）；`typecraft inspect` 和 `typecraft manifest` 会将“表图直连”直接判定为错误并拦截。
2. **图表源文件与 PNG 命名规范**
   - 源文件放 `图片源文件/`，统一命名为：`图1.1_系统总体架构图.drawio`（也支持 `.mmd` / `.svg`）。
   - 渲染输出放 `图片_PNG/`，由 `typecraft render` 自动生成同名 `图1.1_系统总体架构图.png`。
   - **图内严禁绘制顶部大标题或图号**（`typecraft` 插入时会自动在图片正下方居中生成统一题注）。
3. **章节正文与辅助文件隔离**
   - 正文章节使用清晰自然序命名（如 `第1章_项目理解与总体设计/第1章_项目理解与总体设计.md`）。
   - 配图说明（`第X章_图片绘制说明.md`）、大纲（`00_*.md`）、待确认清单（`01_*.md`）保持隔离，由 `typecraft.json` 的 `exclude` 自动排除，不混入成品正文。

## 二、全自动直出执行流程（6 步闭环）

### 步骤 1：初始化项目与排版方案

```bash
typecraft init . --preset bid-h1 --scaffold --json
typecraft preset list --json
```

- 自动创建 `typecraft.json` 及 `图片源文件/`、`图片_PNG/`、`交付输出/` 目录（`auto_render` 默认开启）。
- 如招标文件对页边距、字体、字号或标题级别有特殊要求，优先选用用户已保存方案（Web 与 CLI 共用）或直接修改 `typecraft.json` 中的 `"markdown"` 配置。

### 步骤 2：分章编写 Markdown 正文与《图片绘制说明》

- 按得分点逐条落为 Markdown 标题与表格，严禁编造招标文件未明确的确定参数。
- 每章同步产出 `第X章_图片绘制说明.md`（包含顶部《图片清单》总表与每张图的 6 段描述：基本信息、整体布局、图形组成、连接关系、视觉建议、绘制红线）。
- 确保正文内所有 `【此处插入图 编号 图名】` 独占段落且与配图说明逐字一致。

### 步骤 3：提取精确配图任务清单（防漏图、防错名）

```bash
typecraft manifest --only-pending --json
```

解析返回的 JSON：
- 若 `errors` 非空（如定位符误入表格/标题、图名冲突），**立即修复正文**并重跑至 `ok: true`。
- 按 `tasks` 列表获取每一张 `status == "missing_source"` 的图，严格使用其中的 `expected_drawio` 作为目标写入路径。

### 步骤 4：批量生成 `.drawio` 源文件并无头渲染高清 PNG

1. **生成 `.drawio`**：
   - 若当前环境安装了专门的 Draw.io / 图表绘制 Skill，优先调用该 Skill；否则读取并严格遵守 [references/drawio-quality-rules.md](./drawio-quality-rules.md) 直接生成高质量 `.drawio` XML。
   - 若待绘图数量较多（> 5 张），按章分批处理（或使用子代理并行生成），防止长上下文导致画质下降。
2. **批量无头渲染高清 PNG**：
   ```bash
   typecraft render --json
   ```
   - 自动调用本机 `draw.io` CLI（2.5x 倍率、12px 边距、按内容裁边）增量导出到 `图片_PNG/`，并自动校验每张 PNG 的尺寸与 CRC 完整性。

### 步骤 5：多模态视觉自检与自动返工（质量关口）

- 逐张（或分批）**直接读取 `图片_PNG/` 下新渲染的 PNG 图片**，对照 [references/drawio-quality-rules.md](./drawio-quality-rules.md) 的 5 条视觉清单检查：文字截断、元素重叠、连线穿字、图内重复大标题、A4 可读性。
- 发现任何视觉缺陷：直接修改对应的 `.drawio` 文件 → 重跑 `typecraft render --json`（增量，仅重导修改过的文件）→ 再次读图确认，直到所有图片达标。

### 步骤 6：全量预检并一步直出成品 Word

```bash
# 1. 最终预检（确认 0 错、0 缺图）
typecraft inspect --json

# 2. 一步直出成品（支持 --render 自动补渲染任何新改动的 .drawio，--force 允许覆盖重出）
typecraft pipeline --render --force --json
```

验收返回的 JSON：
- 确认 `"ok": true`、`output` 文件存在；
- 核对 `figure_report.inserted_count == figure_report.marker_count` 及 `figure_report.verification.remaining_markers == 0`；
- 向用户汇报成品 `.docx` 路径、章节顺序、插图数量与任何 `warnings`，并告知如需微调任意单张图，只需点名图号即可增量改图并几秒重出整本成品。

> **局部改图 / 改稿快速返工**：日后用户要求修改某张图（如“把图 2.1 改成三层架构”）时，只需改对应 `.drawio` → 跑 `typecraft render --json` → 看图复检 → 跑 `typecraft pipeline --force --json` 即可秒级更新整本成品。
