# TypeCraft · 成稿工作台（Web + AI-First CLI）

**TypeCraft** 是一个**脱离 WPS 插件生态、零第三方依赖、跨平台（macOS / Windows / Linux）**的本地文档成稿工具，同时提供**网页工作台**与**AI 友好命令行（CLI）**，将两个文档生产工序整合在一起：

1. **Markdown → 规范 Word（`.docx`）**：支持单文件 / 多章节 `.md`（或目录、通配符、标准输入）合并，自动清洗 Markdown 标记、映射 Word 内置标题样式（支持自动生成目录）、分离中/西文字体与字号、设置页面边距与行距缩进、按文字量智能分配表格列宽，并支持 **Web 与 CLI 共用命名排版方案**。
2. **DOCX 批量定点插图**：自动承接第一步生成的 `.docx`（也支持直接处理任意外部已排版 `.docx`），按正文定位符 `【此处插入图 编号 图名】` 严格匹配 PNG 文件，自适应版心等比例缩放嵌入图片和下一行图名；采用**字节级定点替换**，非目标段落与样式/页眉页脚等原有部件逐字节不变，写入前自动校验并输出报告。

全部处理均在本机离线完成，无需安装 Office/WPS 插件，无需联网。

## 快速开始

需要 **Python 3.10+**（无需 `pip install` 任何第三方包）。

### 快速转 Word

粘贴文字或提供单个文件时，一条命令即可生成标准 Word。无需初始化项目、启动网页或准备图片。

```bash
typecraft quick --plain -o 通知.docx --json <<'TEXT'
会议通知
请各部门周五前提交材料。
TEXT

typecraft quick 报告.md --json
typecraft quick 记录.txt -o 记录排版.docx
```

标准输入和 Markdown 文件默认解析 Markdown，纯文字用 `--plain` 保留 #、星号等符号，每个非空行一个正文段落。UTF-8 的 .txt 文件默认按纯文字处理，可用 `--markdown` 切换。默认输出为同目录同名 .docx，标准输入默认生成 output.docx。默认使用 default 方案，忽略项目配置，可用 `--preset` 指定方案。已有文件须显式传入 `--force` 才能覆盖。

已安装旧版 AI 技能的用户请更新仓库后重新运行下方安装脚本。

### 方式一：安装全局 CLI 与 Agent Skill（推荐给 AI 自动化成稿）

```bash
# macOS / Linux：安装全局 `typecraft` 命令并同步 Agent Skill 到 ~/.agents/skills/typecraft/
bash install_cli.sh

# 验证
typecraft --version
typecraft preset list
```

安装后，在**任意项目目录**都可以直接运行 `typecraft`，AI 写完 Markdown 和配图后也能自动预检、纠错并直出成品 `.docx`。

### 方式二：启动本地网页工作台

- **macOS**：双击 `启动工作台.command`
- **Windows**：双击 `启动工作台.bat`
- **命令行**：`typecraft gui` 或 `python3 launcher.py`

重复启动会自动复用正在运行的本地服务；闲置两小时后自动退出。网页工作台中保存/更新的命名排版方案会自动持久化到本机方案目录，**CLI 与 AI 可直接通过 `--preset <方案名>` 复用**。

## 命令行模式（AI 自动化 & 批处理）

所有子命令均支持 `--json` 输出结构化结果（错误时同样输出规范 JSON 并返回退出码 `2`），便于 AI 自动解析与自我修复。

```bash
# 0. 在标书/文档项目目录初始化 typecraft.json（可选 --scaffold 创建 图片源文件/、图片_PNG/、交付输出/）
typecraft init . --preset bid-h1 --scaffold

# 1. 提取精确配图任务清单（锁定缺失图号、期望 .drawio 与 .png 路径，支持断点续画）
typecraft manifest --only-pending --json

# 2. 调用本机 draw.io / rsvg-convert 批量无头导出高清 PNG（默认 2.5x 倍率、增量跳过未修改文件）
typecraft render --json

# 3. 写完正文与导图后预检：检查占位符位置/格式与 PNG 编号、图名、文件完整性
typecraft inspect 第1章.md 第2章.md --images ./图片_PNG --json

# 4. 一步全自动流水线：增量渲染 .drawio → Markdown 排版 → 批量插图直出成品 Word
typecraft pipeline --render --force --json
typecraft pipeline 第1章.md 第2章.md --images ./图片_PNG -o 交付输出/技术方案成品.docx --preset bid-h1 --force --json

# 5. 仅将多个 Markdown（或整个目录）排版合并为 Word
typecraft md ./chapters -r --exclude "*图片绘制说明*" -o output.docx --preset bid-h1 --force

# 6. 仅对已有 DOCX 检查或执行批量插图
typecraft figures output.docx ./图片_PNG --check --json
typecraft figures output.docx ./图片_PNG -o output_已插图.docx --force --no-report

# 7. 管理 Web 与 CLI 共用的命名排版方案
typecraft preset list
typecraft preset show bid-h1
typecraft preset save 我的标书方案 --from examples/markdown_config.example.json --force
```

### 配置加载优先级

1. 命令行显式指定 `--config` / `--md-config` / `--fig-config`
2. 命令行指定 `--preset <名称>`（优先读取用户方案目录 `~/.config/typecraft/presets/`，其次内置方案 `default` / `bid-h1` / `bid-subchapter`）
3. 当前目录自动发现的 `typecraft.json`
4. 内置默认配置

## 推荐工作流（Web 工作台）

### 第一步：Markdown 转 Word
1. 拖入一个或多个 `.md` 文件（可上下调整合并顺序），或切换到“直接粘贴 Markdown 文本”。
2. 调整页面与页边距、中/西文字体与字号、标题映射、行距缩进与表格参数，并可保存为命名方案（与 CLI 实时互通）。
3. 点击**“生成 Word 文档”**；如需继续插图，直接点击**“继续批量插图 →”**自动带入第二步。

### 第二步：批量插图
1. 承接第一步生成的 `.docx`，或拖入任意外部已排版的 `.docx`。
2. 选择包含 PNG 图片的文件夹（默认递归子文件夹）：
   - 正文定位符（独占普通段落）：`【此处插入图 1.1 系统总体架构图】`
   - 图片命名：`图1.1_系统总体架构图.png`（兼容 `1.1_图名.png`、`图1.1 图名.png` 等）
3. 点击**“检查匹配”**核对缩略图与自适应尺寸，通过后点击**“生成插图文档”**。

## 目录结构

```text
.
├── core/
│   ├── config.py             # 排版方案（含页面边距）与插图配置校验
│   ├── markdown_parser.py    # Markdown 清洗解析与插图定位符识别
│   ├── docx_builder.py       # 纯标准库 Transitional DOCX 生成器
│   ├── figure_inserter.py    # 字节级定点插图与写前校验引擎
│   ├── inspector.py          # Markdown 占位符与 PNG 预检引擎
│   └── presets.py            # Web 与 CLI 共用方案存储与项目配置发现
├── web/                      # 本地网页工作台（工序一 / 工序二 / 最近生成）
├── skills/typecraft/SKILL.md # 配套 AI Agent Skill（端到端自动写稿成稿）
├── docs/标书制作标准工作流.md # AI 辅助编标 + Draw.io 出图 + TypeCraft 自动化 SOP
├── examples/                 # 排版方案与插图配置 JSON 示例
├── tests/                    # 核心引擎、HTTP 服务、预设与 CLI 全量测试
├── cli.py                    # 全局命令行入口（typecraft）
├── server.py                 # 127.0.0.1 本机 HTTP 服务
├── launcher.py               # macOS / Windows / Linux 跨平台启动器
├── pyproject.toml            # 标准 Python 包元数据
├── install_cli.sh            # 一键安装全局 `typecraft` 命令与 Skill
├── 启动工作台.command         # macOS 双击启动器
└── 启动工作台.bat             # Windows 双击启动器
```

## 运行测试

```bash
node --check web/app.js
python3 -m unittest discover -s tests -v
```
