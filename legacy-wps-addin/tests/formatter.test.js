var assert = require("node:assert/strict");
var fs = require("node:fs");
var path = require("node:path");
var vm = require("node:vm");

var context = {
    Math: Math,
    Number: Number,
    String: String,
    JSON: JSON,
    Object: Object,
    Array: Array,
    console: console,
    isFinite: isFinite,
    document: { location: "" }
};
vm.createContext(context);

["js/utils.js", "js/config.js", "js/formatter.js"].forEach(function (file) {
    var source = fs.readFileSync(path.join(__dirname, "..", file), "utf8");
    vm.runInContext(source, context, { filename: file });
});

var tick = String.fromCharCode(96);
var source =
    "# **项目标题**\n" +
    "\n" +
    "正文有 **加粗**、[链接](https://example.com) 和 " + tick + "代码" + tick + "。\n" +
    "- [x] 已完成的任务\n" +
    "\n" +
    "| 名称 | 说明 | 备注 |\n" +
    "|:---|:---:|---:|\n" +
    "| 基础配置表 | 系统默认参数说明 | A\\|B |\n" +
    "| 代码 | " + tick + "a|b" + tick + " | ~~旧内容~~ |\n" +
    "\n" +
    tick + tick + tick + "javascript\n" +
    "const answer = 42;\n" +
    "console.log(answer);\n" +
    tick + tick + tick + "\n";

var blocks = context.WpsToolboxFormatter.parseMarkdown(source);
assert.equal(
    blocks.map(function (block) { return block.type; }).join("|"),
    "heading|body|body|table|code|code"
);
assert.equal(blocks[0].level, 1);
assert.equal(blocks[0].text, "项目标题");
assert.equal(blocks[1].text, "正文有 加粗、链接 和 代码。");
assert.equal(blocks[2].text, "已完成的任务");
assert.equal(blocks[3].rows.length, 3);
assert.equal(blocks[3].rows[1][2], "A|B");
assert.equal(blocks[3].rows[2][1], "a|b");
assert.equal(blocks[3].rows[2][2], "旧内容");
assert.equal(blocks[4].text, "const answer = 42;");
assert.equal(blocks[5].text, "console.log(answer);");
assert.equal(
    context.WpsToolboxFormatter.splitMarkdownRow(
        "| A\\|B | " + tick + "C|D" + tick + " | E |"
    ).join("|"),
    "A|B|" + tick + "C|D" + tick + "|E"
);
assert.equal(context.WpsToolboxFormatter.visualLength("中A"), 3);

console.log("Markdown formatter parser tests passed.");
