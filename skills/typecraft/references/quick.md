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

自动识别 UTF-8 文本、Markdown 和混合输入。根据首行标题或源文件名命名，无标题的标准输入使用 output.docx。默认写入源目录或当前目录，重名自动追加 (2)、(3)。单文档可用 `-o` 指定名称，只有显式 `--force` 才覆盖。快速转换忽略项目配置。

```bash
typecraft quick a.txt b.md --out-dir 成品 --json
typecraft quick --set-default meeting
typecraft quick 论文.md --preset academic --markdown --json --verbose
```

- 默认自动识别通知、总结等标题，中文分级标题、落款和日期。规则可能误判。用 `--plain` 保留字面符号，每个非空行作为正文。用 `--markdown` 关闭中文结构推断并强制解析 Markdown。
- 方案有 standard（初始默认）、official（公文风格）、report、meeting、academic、minimal、bid，也支持已保存的自定义方案。公文和学术模板提供基础排版，具体规范需自行核对。
- 支持基本加粗、斜体、删除线、行内代码、引用、表格、HTTP(S) 链接、原生列表和缩进子列表。使用 `<!-- pagebreak -->` 单独一行分页。`$x+y$` 写入可编辑 Word 线性公式，不解析完整 LaTeX。CLI 文件模式支持源目录内相对路径的 PNG，网页和标准输入仅保留图片说明。
- 单份 JSON 返回 ok 和 output，批量返回 ok 和 files 数组。添加 `--verbose` 查看格式和统计。批量独立转换不合并，合并使用 `typecraft md`。
