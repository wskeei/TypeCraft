# Draw.io 标书/正式文档出图质量红线

本参考规范用于指导 AI 在没有独立 Draw.io Skill（或与 Draw.io Skill 配合）时，直接生成高可读性、零重叠、适合 A4 Word 版心嵌入的 `.drawio` XML 文件。

## 1. 强约束（违背则必须返工）

1. **图内严禁绘制顶部大标题和图号**：TypeCraft 插入 Word 时会自动在图片正下方居中生成统一格式的“编号 图名”题注，图内再画标题会造成双标题。
2. **文件命名严格一致**：文件名必须与 `typecraft manifest --json` 给出的 `expected_drawio` 逐字一致（如 `图1.1_系统总体架构图.drawio`）。
3. **无压缩明文 XML**：使用标准 `<mxfile><diagram><mxGraphModel>...</mxGraphModel></diagram></mxfile>` 明文结构，便于局部修改和版本比对。

## 2. 画布与字号（适配 A4 版心 14.64 cm）

- **画布尺寸**：
  - 横向架构图/流程图推荐有效内容宽 `960~1160px`、高 `480~680px`（宽高比约 `1.6:1 ~ 2.0:1`）。
  - 纵向泳道/分层图推荐有效内容宽 `760~920px`、高 `640~900px`，避免细长条导致缩进 Word 后文字过小。
- **字号底线**：
  - 分区/泳道标题：`14px ~ 15px` 加粗；
  - 节点正文：`12px ~ 13px`（严禁小于 `11px`）；
  - 连线标签：`11px ~ 12px` 并设置 `labelBackgroundColor=#FFFFFF`。
- **字体**：统一 `fontFamily=Songti SC,SimSun,Times New Roman,serif;`（或 `Microsoft YaHei` 视项目风格一致，但全套标书必须统一）。

## 3. 防重叠与防连线穿字规则

- 节点宽高必须按文字量预留富余（每个汉字约 14px 宽，单行上下留白至少 12px），显式启用 `whiteSpace=wrap;html=1;`。
- 同排节点间距 `>= 28px`，分层/分泳道间距 `>= 36px`，外框容器与内部节点留白 `>= 20px`。
- 连线统一采用正交折线（`edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;`），必要时在 `<Array as="points">` 中指定明确拐点避开其他节点与文字。
- 使用克制的商务色板（推荐深蓝 `#1F4E79` / 浅蓝填充 `#EAF2F8`、青绿 `#1A7356` / 浅绿 `#E8F5F0`、深灰 `#334155` / 浅灰 `#F8FAFC`，警示/核心高亮用暖橙 `#D97706`），避免高饱和荧光色。

## 4. 视觉自检清单（`typecraft render` 导出 PNG 后必须逐项核对）

读取生成的 `.png` 图片后，检查以下 5 点：
1. 有无文字被框截断、换行异常或溢出边框？
2. 有无节点重叠、箭头压字、连线交叉混乱？
3. 图内是否误画了顶部大标题/图号？
4. 图中关键数据、模块名、术语是否与正文 Markdown 100% 一致？
5. 整体留白与纵横比缩放到 Word A4 宽度后文字是否清晰可读？

只要任意一项不合格，立刻修改对应 `.drawio` 文件，再运行 `typecraft render --json`（增量仅重渲染修改过的文件）并再次看图复检，直至全部通过。
