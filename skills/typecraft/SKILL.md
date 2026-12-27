---
name: typecraft
description: >-
  将粘贴的文字、纯文本、TXT 或 Markdown 快速排版成 Word (.docx)，也支持多章节合并、
  标书写作、Draw.io 配图和批量插图。Use for text or Markdown to Word conversion.
---

# TypeCraft 成稿工作台

已有文字、TXT 或 Markdown 转 Word，直接调用一次 `typecraft quick --json`。粘贴内容原样通过标准输入传入（使用带引号且与正文不冲突的 heredoc），文件直接追加路径。多文件默认分别生成。根据 output 或 files 中的路径交付并结束。无需初始化、配图、预检、读取其他说明或再次验证。要求保留字面符号时加 --plain。

找不到命令时用 `python3 <TYPECRAFT_REPO>/cli.py`。仅按需求读取以下说明。

- [输出路径、批量与格式选项](references/quick.md)
- [模板和多章节合并](references/formatting.md)，合并用 typecraft md
- [已有 Word 插图](references/figures.md)
- [写作、制图及完整成稿](references/autopilot.md)
