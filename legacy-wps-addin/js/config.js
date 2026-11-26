// 工具箱的默认配置。
// 所有可调整的参数集中在这里，任务窗格会把用户保存的值合并到这份默认配置上。
var WpsToolboxDefaultConfig = {
    version: "0.2.0",
    fonts: {
        chinese: "宋体",
        western: "Times New Roman"
    },
    document: {
        // Markdown 的 #、##、###……分别套用哪个 WPS 标题样式。
        headingStyleMap: {
            1: 3,
            2: 4,
            3: 5,
            4: 6,
            5: 6,
            6: 6
        },
        headingFontSize: 10.5,
        headingSpaceBefore: 0,
        headingSpaceAfter: 0,
        headingFirstLineIndent: 0,
        headingLineSpacing: "1.5",
        headingLineSpacingPt: 22,

        bodyFontSize: 10.5,
        bodyFirstLineIndentChars: 2,
        bodyLineSpacing: "exactly",
        bodyLineSpacingPt: 22,
        bodySpaceBefore: 0,
        bodySpaceAfter: 0,

        codeFontSize: 10.5,
        codeLineSpacingPt: 22
    },
    table: {
        fontSize: 10.5,
        headerBold: true,
        topPadding: 0.8,
        bottomPadding: 0.8,
        leftPadding: 2.2,
        rightPadding: 2.2,
        minimumColumnWidthCm: 1.8,
        columnLoadExponent: 0.85
    }
};

// 兼容旧代码及 WPS 宏编辑器中直接调用 WpsToolboxConfig 的场景。
var WpsToolboxConfig = WpsToolboxDefaultConfig;
