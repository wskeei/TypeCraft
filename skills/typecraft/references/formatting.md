# 排版方案

可选 standard（标准）、official（公文风格）、report（汇报）、meeting（会议纪要）、academic（学术）、minimal（极简）、bid（标书），或用户保存的方案。使用 --preset 指定。仅用户明确要求修改长期默认值时运行 typecraft quick --set-default 方案名。

## CLI 命令速查

| 命令 | 用途 | 常用参数 |
|---|---|---|
| `typecraft init [dir]` | 初始化 `typecraft.json` 与标准目录 | `--preset`、`--sources`、`--images`、`--output`、`--scaffold`、`--force` |
| `typecraft manifest [inputs...]` | 提取待绘/待渲染图片任务清单 | `--sources`、`--images`、`--only-pending`、`-o`、`--json` |
| `typecraft render [sources...]` | 无头批量渲染 `.drawio`/`.mmd`/`.svg` → PNG | `-o`、`--scale`、`--border`、`--transparent`、`--force`、`--drawio-bin`、`--json` |
| `typecraft inspect [inputs...]` | 预检正文定位符与 PNG 匹配 | `--images`、`-r`、`--exclude`、`--json` |
| `typecraft pipeline [inputs...]` | 渲染 + 排版 + 插图一步直出成品 | `--render`、`--images`、`-o`、`--preset`、`--check`、`--force`、`--no-report`、`--json` |
| `typecraft md [inputs...]` | 仅 Markdown 转 Word | `-o`、`--preset`、`--config`、`-r`、`--exclude`、`--force`、`--json` |
| `typecraft figures <doc> <imgs>` | 仅对已有 DOCX 批量插图 | `-o`、`--config`、`--check`、`--force`、`--no-report`、`--report-dir`、`--json` |
| `typecraft preset <action>` | 管理 Web/CLI 共用方案 | `list`、`show <name>`、`save <name> --from <json>`、`delete <name>` |
