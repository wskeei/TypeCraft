// Markdown 清洗、段落排版和原生表格生成。
// 解析部分不依赖 WPS，任务窗格和自动化测试都可以复用它。
var WpsToolboxFormatter = (function () {
    function trimOuterPipes(line) {
        var text = String(line || "").trim();
        if (text.charAt(0) === "|") {
            text = text.substring(1);
        }
        if (text.charAt(text.length - 1) === "|") {
            text = text.substring(0, text.length - 1);
        }
        return text;
    }

    function splitMarkdownRow(line) {
        var text = trimOuterPipes(line);
        var cells = [];
        var current = "";
        var inCodeSpan = false;

        for (var i = 0; i < text.length; i += 1) {
            var character = text.charAt(i);

            if (character === "\\" && text.charAt(i + 1) === "|") {
                current += "|";
                i += 1;
                continue;
            }

            if (character === "\x60") {
                inCodeSpan = !inCodeSpan;
                current += character;
                continue;
            }

            if (character === "|" && !inCodeSpan) {
                cells.push(current.trim());
                current = "";
                continue;
            }

            current += character;
        }

        cells.push(current.trim());
        return cells;
    }

    function isSeparatorRow(cells) {
        if (!cells || cells.length === 0) {
            return false;
        }

        for (var i = 0; i < cells.length; i += 1) {
            if (!/^:?-{3,}:?$/.test(String(cells[i]).replace(/\s/g, ""))) {
                return false;
            }
        }
        return true;
    }

    function looksLikePipeRow(line) {
        return String(line || "").indexOf("|") !== -1 &&
            splitMarkdownRow(line).length >= 2;
    }

    function isHorizontalRule(line) {
        return /^(?:-{3,}|\*{3,}|_{3,})$/.test(
            String(line || "").replace(/\s/g, "")
        );
    }

    function isFence(line) {
        return /^\s{0,3}(\x60{3,}|~{3,})/.test(String(line || ""));
    }

    function cleanInlineMarkdown(value) {
        var text = String(value || "");

        // 图片先降级为替代文字，链接保留链接文字。
        text = text.replace(/!\[([^\]]*)\]\([^)]+\)/g, "$1");
        text = text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
        text = text.replace(/\x60([^\x60]*)\x60/g, "$1");
        text = text.replace(/~~(.*?)~~/g, "$1");
        text = text.replace(/(\*\*|__)(.*?)\1/g, "$2");
        text = text.replace(/(\*|_)(.*?)\1/g, "$2");
        text = text.replace(/\\([\\\x60*{}\[\]()#+.!_~>|-])/g, "$1");

        return text.trim();
    }

    function parseTable(lines, startIndex) {
        var header = splitMarkdownRow(lines[startIndex]);
        var separator = splitMarkdownRow(lines[startIndex + 1]);
        var rows = [];
        var columnCount = Math.max(header.length, separator.length);
        var index = startIndex + 2;

        rows.push(header);
        while (index < lines.length) {
            var line = String(lines[index] || "").trim();
            if (!line || !looksLikePipeRow(line)) {
                break;
            }
            if (!isSeparatorRow(splitMarkdownRow(line))) {
                rows.push(splitMarkdownRow(line));
            }
            index += 1;
        }

        for (var rowIndex = 0; rowIndex < rows.length; rowIndex += 1) {
            columnCount = Math.max(columnCount, rows[rowIndex].length);
            while (rows[rowIndex].length < columnCount) {
                rows[rowIndex].push("");
            }
            for (var cellIndex = 0; cellIndex < rows[rowIndex].length; cellIndex += 1) {
                rows[rowIndex][cellIndex] = cleanInlineMarkdown(
                    rows[rowIndex][cellIndex]
                );
            }
        }

        var columnLoads = [];
        for (var columnIndex = 0; columnIndex < columnCount; columnIndex += 1) {
            columnLoads[columnIndex] = 0;
        }

        for (var r = 0; r < rows.length; r += 1) {
            while (rows[r].length < columnCount) {
                rows[r].push("");
            }
            for (var c = 0; c < columnCount; c += 1) {
                columnLoads[c] += visualLength(rows[r][c]);
            }
        }

        return {
            block: {
                type: "table",
                rows: rows,
                columnCount: columnCount,
                columnLoads: columnLoads
            },
            nextIndex: index
        };
    }

    function parseMarkdown(markdown) {
        var lines = normalizeLineBreaks(markdown).split("\n");
        var blocks = [];
        var inFence = false;

        for (var i = 0; i < lines.length;) {
            var rawLine = String(lines[i] || "");
            var line = rawLine.trim();

            if (isFence(line)) {
                inFence = !inFence;
                i += 1;
                continue;
            }

            if (inFence) {
                if (line) {
                    blocks.push({ type: "code", text: rawLine.replace(/^\s{0,3}/, "") });
                }
                i += 1;
                continue;
            }

            if (!line || isHorizontalRule(line)) {
                i += 1;
                continue;
            }

            if (
                i + 1 < lines.length &&
                looksLikePipeRow(line) &&
                isSeparatorRow(splitMarkdownRow(lines[i + 1]))
            ) {
                var tableResult = parseTable(lines, i);
                blocks.push(tableResult.block);
                i = tableResult.nextIndex;
                continue;
            }

            var headingMatch = line.match(/^#{1,6}\s+(.+?)\s*#*$/);
            if (headingMatch) {
                blocks.push({
                    type: "heading",
                    level: headingMatch[0].match(/^#+/)[0].length,
                    text: cleanInlineMarkdown(headingMatch[1])
                });
                i += 1;
                continue;
            }

            var body = line
                .replace(/^>\s?/, "")
                .replace(/^[-*+]\s+/, "")
                .replace(/^\[[ xX]\]\s+/, "");
            body = cleanInlineMarkdown(body);
            if (body) {
                blocks.push({ type: "body", text: body });
            }
            i += 1;
        }

        return blocks;
    }

    function visualLength(text) {
        var value = String(text || "");
        var length = 0;

        for (var i = 0; i < value.length; i += 1) {
            var code = value.charCodeAt(i);
            if (
                code > 255 ||
                (code >= 0x2e80 && code <= 0x9fff) ||
                (code >= 0xff00 && code <= 0xffef)
            ) {
                length += 2;
            } else {
                length += 1;
            }
        }
        return length;
    }

    function paragraphFormatOf(paragraph) {
        if (!paragraph) {
            return null;
        }
        return paragraph.Format || paragraph.ParagraphFormat || null;
    }

    function applyChineseEnglishFont(target, size, config) {
        if (!target) {
            return;
        }

        var font = target.Font || target;
        var fonts = config.fonts;
        setIfSupported(font, "Name", fonts.western);
        setIfSupported(font, "NameAscii", fonts.western);
        setIfSupported(font, "NameOther", fonts.western);
        setIfSupported(font, "NameBi", fonts.western);
        setIfSupported(font, "NameFarEast", fonts.chinese);
        setIfSupported(font, "Size", Number(size));
    }

    function applyLineSpacing(paragraphFormat, mode, exactPoints, app) {
        if (!paragraphFormat) {
            return;
        }

        var spacingMode = String(mode || "single");
        if (spacingMode === "exactly") {
            setIfSupported(
                paragraphFormat,
                "LineSpacingRule",
                getWpsEnum(app, "wdLineSpaceExactly")
            );
            setIfSupported(paragraphFormat, "LineSpacing", Number(exactPoints));
        } else if (spacingMode === "1.5") {
            setIfSupported(
                paragraphFormat,
                "LineSpacingRule",
                getWpsEnum(app, "wdLineSpace1pt5")
            );
        } else {
            setIfSupported(
                paragraphFormat,
                "LineSpacingRule",
                getWpsEnum(app, "wdLineSpaceSingle")
            );
        }
    }

    function applyNormalStyle(paragraph, app) {
        if (paragraph) {
            setIfSupported(paragraph, "Style", getWpsEnum(app, "wdStyleNormal"));
        }
    }

    function formatHeading(paragraph, block, config, app) {
        var documentConfig = config.document;
        var mappedLevel = Number(documentConfig.headingStyleMap[block.level]) || 6;
        mappedLevel = clamp(mappedLevel, 1, 6);
        setIfSupported(
            paragraph,
            "Style",
            getWpsEnum(app, "wdStyleHeading" + mappedLevel)
        );
        applyChineseEnglishFont(paragraph.Range || paragraph, documentConfig.headingFontSize, config);

        var format = paragraphFormatOf(paragraph);
        setIfSupported(format, "SpaceBefore", Number(documentConfig.headingSpaceBefore));
        setIfSupported(format, "SpaceAfter", Number(documentConfig.headingSpaceAfter));
        setIfSupported(format, "FirstLineIndent", Number(documentConfig.headingFirstLineIndent));
        setIfSupported(format, "CharacterUnitFirstLineIndent", 0);
        applyLineSpacing(
            format,
            documentConfig.headingLineSpacing,
            documentConfig.headingLineSpacingPt,
            app
        );
    }

    function formatBody(paragraph, config, app) {
        var documentConfig = config.document;
        applyNormalStyle(paragraph, app);
        applyChineseEnglishFont(paragraph.Range || paragraph, documentConfig.bodyFontSize, config);

        var format = paragraphFormatOf(paragraph);
        setIfSupported(
            format,
            "CharacterUnitFirstLineIndent",
            Number(documentConfig.bodyFirstLineIndentChars)
        );
        setIfSupported(format, "SpaceBefore", Number(documentConfig.bodySpaceBefore));
        setIfSupported(format, "SpaceAfter", Number(documentConfig.bodySpaceAfter));
        applyLineSpacing(
            format,
            documentConfig.bodyLineSpacing,
            documentConfig.bodyLineSpacingPt,
            app
        );
    }

    function formatCodeParagraph(paragraph, config, app) {
        var documentConfig = config.document;
        applyNormalStyle(paragraph, app);
        applyChineseEnglishFont(paragraph.Range || paragraph, documentConfig.codeFontSize, config);

        var format = paragraphFormatOf(paragraph);
        setIfSupported(format, "CharacterUnitFirstLineIndent", 0);
        setIfSupported(format, "FirstLineIndent", 0);
        setIfSupported(format, "SpaceBefore", 0);
        setIfSupported(format, "SpaceAfter", 0);
        applyLineSpacing(format, "exactly", documentConfig.codeLineSpacingPt, app);
    }

    function insertFormattedParagraph(document, position, block, config, app) {
        var insertionRange = document.Range(position, position);
        insertionRange.InsertAfter(String(block.text || "") + "\r");

        var endPosition = position + String(block.text || "").length + 1;
        var paragraphRange = document.Range(position, endPosition);
        var paragraph = null;
        try {
            paragraph = paragraphRange.Paragraphs.Item(1);
        } catch (error) {
            paragraph = paragraphRange;
        }

        if (block.type === "heading") {
            formatHeading(paragraph, block, config, app);
        } else if (block.type === "code") {
            formatCodeParagraph(paragraph, config, app);
        } else {
            formatBody(paragraph, config, app);
        }

        return endPosition;
    }

    function writeCell(cell, value) {
        var cellRange = cell && cell.Range;
        if (!cellRange) {
            return;
        }
        try {
            if (typeof cellRange.InsertAfter === "function") {
                cellRange.InsertAfter(String(value || ""));
            } else {
                cellRange.Text = String(value || "");
            }
        } catch (error) {
            setIfSupported(cellRange, "Text", String(value || ""));
        }
    }

    function getUsableWidth(document) {
        try {
            var pageSetup = document.PageSetup;
            var pageWidth = Number(pageSetup.PageWidth);
            var leftMargin = Number(pageSetup.LeftMargin);
            var rightMargin = Number(pageSetup.RightMargin);
            var usableWidth = pageWidth - leftMargin - rightMargin;
            if (isFiniteNumber(usableWidth) && usableWidth > 0) {
                return usableWidth;
            }
        } catch (error) {
            // 回退到常见 A4 版心宽度。
        }
        return centimetersToPoints(16);
    }

    function setColumnWidths(table, document, columnLoads, tableConfig, app) {
        var columnCount = columnLoads.length;
        if (!columnCount) {
            return;
        }

        var usableWidth = getUsableWidth(document);
        var minimumWidth = centimetersToPoints(
            Math.max(0.1, Number(tableConfig.minimumColumnWidthCm) || 1.8)
        );
        if (minimumWidth * columnCount > usableWidth * 0.9) {
            minimumWidth = Math.max(20, usableWidth * 0.9 / columnCount);
        }

        var remainingWidth = Math.max(0, usableWidth - minimumWidth * columnCount);
        var exponent = Number(tableConfig.columnLoadExponent);
        if (!isFiniteNumber(exponent) || exponent <= 0) {
            exponent = 0.85;
        }

        var weights = [];
        var totalWeight = 0;
        for (var i = 0; i < columnCount; i += 1) {
            var load = Math.max(1, Number(columnLoads[i]) || 1);
            var weight = Math.pow(load, exponent);
            weights.push(weight);
            totalWeight += weight;
        }

        setIfSupported(
            table,
            "PreferredWidthType",
            getWpsEnum(app, "wdPreferredWidthPoints")
        );
        setIfSupported(table, "PreferredWidth", usableWidth);

        for (var columnIndex = 1; columnIndex <= columnCount; columnIndex += 1) {
            var width = minimumWidth;
            if (totalWeight > 0) {
                width += remainingWidth * weights[columnIndex - 1] / totalWeight;
            }

            try {
                if (table.Columns && table.Columns.Item(columnIndex)) {
                    table.Columns.Item(columnIndex).Width = width;
                }
            } catch (error) {
                // 部分版本只接受 PreferredWidth，忽略单列宽度失败。
            }
        }
    }

    function formatTable(table, document, block, config, app) {
        var tableConfig = config.table;
        var range = table.Range;
        applyChineseEnglishFont(range, tableConfig.fontSize, config);

        var paragraphFormat = range && (range.ParagraphFormat || range.Format);
        setIfSupported(
            paragraphFormat,
            "Alignment",
            getWpsEnum(app, "wdAlignParagraphCenter")
        );
        applyLineSpacing(paragraphFormat, "single", 0, app);

        try {
            if (range && range.Cells) {
                for (var cellIndex = 1; cellIndex <= range.Cells.Count; cellIndex += 1) {
                    var cell = range.Cells.Item(cellIndex);
                    setIfSupported(
                        cell,
                        "VerticalAlignment",
                        getWpsEnum(app, "wdCellAlignVerticalCenter")
                    );
                    var cellParagraphFormat = cell.Range &&
                        (cell.Range.ParagraphFormat || cell.Range.Format);
                    setIfSupported(
                        cellParagraphFormat,
                        "Alignment",
                        getWpsEnum(app, "wdAlignParagraphCenter")
                    );
                    applyLineSpacing(cellParagraphFormat, "single", 0, app);
                }
            }
        } catch (error) {
            // 单元格逐个设置失败时，整体表格格式仍然保留。
        }

        if (tableConfig.headerBold) {
            try {
                setIfSupported(table.Rows.Item(1).Range.Font, "Bold", true);
            } catch (error) {
                // 空表或宿主不暴露 Rows.Item 时忽略。
            }
        }

        setIfSupported(table, "TopPadding", Number(tableConfig.topPadding));
        setIfSupported(table, "BottomPadding", Number(tableConfig.bottomPadding));
        setIfSupported(table, "LeftPadding", Number(tableConfig.leftPadding));
        setIfSupported(table, "RightPadding", Number(tableConfig.rightPadding));
        setIfSupported(table, "AllowAutoFit", true);
        setIfSupported(table.Borders, "Enable", true);
        setIfSupported(
            table.Rows,
            "HeightRule",
            getWpsEnum(app, "wdRowHeightAuto")
        );
        setIfSupported(
            table.Rows,
            "Alignment",
            getWpsEnum(app, "wdAlignRowCenter")
        );

        try {
            if (typeof table.AutoFitBehavior === "function") {
                table.AutoFitBehavior(getWpsEnum(app, "wdAutoFitWindow"));
            }
        } catch (error) {
            // 没有 AutoFitBehavior 的旧版 WPS 继续使用固定列宽。
        }

        setIfSupported(table, "AllowAutoFit", false);
        setColumnWidths(table, document, block.columnLoads, tableConfig, app);
    }

    function insertTable(document, position, block, config, app) {
        var insertionRange = document.Range(position, position);
        var table = document.Tables.Add(
            insertionRange,
            block.rows.length,
            block.columnCount
        );

        for (var rowIndex = 1; rowIndex <= block.rows.length; rowIndex += 1) {
            for (var columnIndex = 1; columnIndex <= block.columnCount; columnIndex += 1) {
                var value = block.rows[rowIndex - 1][columnIndex - 1] || "";
                writeCell(table.Cell(rowIndex, columnIndex), value);
            }
        }

        formatTable(table, document, block, config, app);

        var nextPosition = position + 1;
        try {
            nextPosition = Number(table.Range.End);
            if (!isFiniteNumber(nextPosition) || nextPosition <= position) {
                nextPosition = position + 1;
            }
        } catch (error) {
            // 保留回退位置。
        }
        return nextPosition;
    }

    function formatSelection(config) {
        var app = getWpsApplication();
        if (!app || !app.ActiveDocument) {
            throw new Error("请先打开一个 WPS 文字文档。");
        }

        var selection = app.Selection;
        if (!selection || !selection.Range) {
            throw new Error("无法读取当前选区，请先选中 Markdown 内容。");
        }

        var selectedRange = selection.Range;
        var source = String(selectedRange.Text || "");
        if (!source.trim()) {
            throw new Error("请先选中要清洗和排版的 Markdown 内容。");
        }

        var blocks = parseMarkdown(source);
        if (!blocks.length) {
            throw new Error("选区中没有识别到可排版的 Markdown 内容。");
        }

        var activeConfig = config;
        if (!activeConfig && typeof WpsToolboxSettings !== "undefined") {
            activeConfig = WpsToolboxSettings.load();
        }
        activeConfig = activeConfig || WpsToolboxConfig;
        WpsToolboxConfig = activeConfig;
        ensureApplicationEnums(app);

        var position = Number(selectedRange.Start);
        try {
            selectedRange.Text = "";
        } catch (error) {
            if (typeof selectedRange.Delete === "function") {
                selectedRange.Delete();
            } else {
                throw error;
            }
        }

        var paragraphCount = 0;
        var tableCount = 0;
        for (var i = 0; i < blocks.length; i += 1) {
            if (blocks[i].type === "table") {
                position = insertTable(
                    app.ActiveDocument,
                    position,
                    blocks[i],
                    activeConfig,
                    app
                );
                tableCount += 1;
            } else {
                position = insertFormattedParagraph(
                    app.ActiveDocument,
                    position,
                    blocks[i],
                    activeConfig,
                    app
                );
                paragraphCount += 1;
            }
        }

        return {
            blockCount: blocks.length,
            paragraphCount: paragraphCount,
            tableCount: tableCount
        };
    }

    return {
        parseMarkdown: parseMarkdown,
        splitMarkdownRow: splitMarkdownRow,
        cleanInlineMarkdown: cleanInlineMarkdown,
        visualLength: visualLength,
        formatSelection: formatSelection
    };
}());
