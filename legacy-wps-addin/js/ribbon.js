var gWpsToolboxRibbon = null;

// 这是整个加载项首先执行的回调。
function OnAddinLoad(ribbonUI) {
    gWpsToolboxRibbon = ribbonUI;
    var app = getWpsApplication();
    ensureApplicationEnums(app);
    return true;
}

function OnFormatMarkdown(control) {
    try {
        var config = WpsToolboxSettings.load();
        var result = WpsToolboxFormatter.formatSelection(config);
        showWpsMessage(
            "已处理 " + result.blockCount + " 个 Markdown 内容块（其中表格 " +
            result.tableCount + " 个）。",
            "Markdown 清洗排版完成"
        );
    } catch (error) {
        showWpsMessage(error && error.message ? error.message : String(error), "Markdown 排版失败");
    }
}

function OnOpenToolbox(control) {
    var app = getWpsApplication();
    if (!app || !app.CreateTaskPane) {
        showWpsMessage("当前 WPS 版本不支持任务窗格 API。", "无法打开工具箱");
        return;
    }

    try {
        var storage = app.PluginStorage;
        var taskPaneId = storage && storage.getItem("wpsToolbox.taskPaneId");
        if (taskPaneId) {
            var existingPane = app.GetTaskPane(taskPaneId);
            if (existingPane) {
                existingPane.Visible = !existingPane.Visible;
                return;
            }
        }

        var taskPane = app.CreateTaskPane(getUrlPath() + "/ui/taskpane.html");
        if (storage && taskPane.ID) {
            storage.setItem("wpsToolbox.taskPaneId", taskPane.ID);
        }
        taskPane.Visible = true;
    } catch (error) {
        showWpsMessage(error && error.message ? error.message : String(error), "无法打开工具箱");
    }
}

function OnGetEnabled(control) {
    // Markdown 排版要求当前存在文档；工具箱面板本身不要求文档存在。
    if (control && control.Id === "openToolboxButton") {
        return true;
    }

    var app = getWpsApplication();
    return !!(app && app.ActiveDocument);
}

function GetImage(control) {
    if (control && control.Id === "markdownFormatterButton") {
        return "images/formatter.svg";
    }
    return "images/toolbox.svg";
}
