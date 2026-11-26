// 工具箱任务窗格：编辑、保存和套用排版配置。
(function () {
    function byId(id) {
        return document.getElementById(id);
    }

    function valueOf(id, fallback) {
        var element = byId(id);
        return element ? element.value : fallback;
    }

    function checkedOf(id, fallback) {
        var element = byId(id);
        return element ? !!element.checked : fallback;
    }

    function setValue(id, value) {
        var element = byId(id);
        if (element) {
            element.value = String(value);
        }
    }

    function setChecked(id, value) {
        var element = byId(id);
        if (element) {
            element.checked = !!value;
        }
    }

    function setFontSize(id, value) {
        setValue(id, value);
        var preset = byId(id + "-preset");
        if (!preset) {
            return;
        }
        var target = String(value);
        var hasPreset = false;
        for (var i = 0; i < preset.options.length; i += 1) {
            if (preset.options[i].value === target) {
                hasPreset = true;
                break;
            }
        }
        preset.value = hasPreset ? target : "";
    }

    function updateSpacingControls() {
        var bodyInput = byId("body-line-spacing-pt");
        var headingInput = byId("heading-line-spacing-pt");
        if (bodyInput) {
            bodyInput.disabled = valueOf("body-line-spacing", "exactly") !== "exactly";
        }
        if (headingInput) {
            headingInput.disabled =
                valueOf("heading-line-spacing", "1.5") !== "exactly";
        }
    }

    function numberOf(id, fallback, minimum, maximum) {
        var value = Number(valueOf(id, fallback));
        if (!isFiniteNumber(value)) {
            return fallback;
        }
        return clamp(value, minimum, maximum);
    }

    function setStatus(message, isError) {
        var status = byId("status-message");
        if (!status) {
            return;
        }
        status.textContent = message;
        status.className = isError ? "status error" : "status";
    }

    function setCurrentScheme(name) {
        var schemeName = String(name || "").trim() ||
            WpsToolboxSettings.initialPresetName;
        var currentScheme = byId("current-scheme");
        var appliedScheme = byId("applied-scheme");
        if (currentScheme) {
            currentScheme.textContent = schemeName;
        }
        if (appliedScheme) {
            appliedScheme.textContent = schemeName;
        }
    }

    function renderConfig(config) {
        var documentConfig = config.document;
        var tableConfig = config.table;

        setValue("chinese-font", config.fonts.chinese);
        setValue("western-font", config.fonts.western);
        setFontSize("heading-font-size", documentConfig.headingFontSize);
        setFontSize("body-font-size", documentConfig.bodyFontSize);
        setFontSize("code-font-size", documentConfig.codeFontSize);
        setFontSize("table-font-size", tableConfig.fontSize);

        setValue("body-indent", documentConfig.bodyFirstLineIndentChars);
        setValue("body-line-spacing", documentConfig.bodyLineSpacing);
        setValue("body-line-spacing-pt", documentConfig.bodyLineSpacingPt);
        setValue("code-line-spacing-pt", documentConfig.codeLineSpacingPt);
        setValue("heading-line-spacing", documentConfig.headingLineSpacing);
        setValue("heading-space-before", documentConfig.headingSpaceBefore);
        setValue("heading-space-after", documentConfig.headingSpaceAfter);
        setValue("heading-first-indent", documentConfig.headingFirstLineIndent);
        setValue("heading-line-spacing-pt", documentConfig.headingLineSpacingPt);
        setValue("body-space-before", documentConfig.bodySpaceBefore);
        setValue("body-space-after", documentConfig.bodySpaceAfter);

        for (var level = 1; level <= 6; level += 1) {
            setValue(
                "heading-style-" + level,
                documentConfig.headingStyleMap[level]
            );
        }

        setChecked("table-header-bold", tableConfig.headerBold);
        setValue("table-top-padding", tableConfig.topPadding);
        setValue("table-bottom-padding", tableConfig.bottomPadding);
        setValue("table-left-padding", tableConfig.leftPadding);
        setValue("table-right-padding", tableConfig.rightPadding);
        setValue("table-min-width", tableConfig.minimumColumnWidthCm);
        setValue("table-width-exponent", tableConfig.columnLoadExponent);
        updateSpacingControls();
        setCurrentScheme(WpsToolboxSettings.getActivePresetName());
    }

    function readConfigFromForm() {
        var config = WpsToolboxSettings.load();
        var documentConfig = config.document;
        var tableConfig = config.table;

        config.fonts.chinese = String(valueOf("chinese-font", config.fonts.chinese)).trim() ||
            config.fonts.chinese;
        config.fonts.western = String(valueOf("western-font", config.fonts.western)).trim() ||
            config.fonts.western;

        documentConfig.headingFontSize = numberOf(
            "heading-font-size", documentConfig.headingFontSize, 1, 72
        );
        documentConfig.bodyFontSize = numberOf(
            "body-font-size", documentConfig.bodyFontSize, 1, 72
        );
        documentConfig.codeFontSize = numberOf(
            "code-font-size", documentConfig.codeFontSize, 1, 72
        );
        tableConfig.fontSize = numberOf(
            "table-font-size", tableConfig.fontSize, 1, 72
        );

        documentConfig.bodyFirstLineIndentChars = numberOf(
            "body-indent", documentConfig.bodyFirstLineIndentChars, 0, 20
        );
        documentConfig.bodyLineSpacing = String(
            valueOf("body-line-spacing", documentConfig.bodyLineSpacing)
        );
        documentConfig.bodyLineSpacingPt = numberOf(
            "body-line-spacing-pt", documentConfig.bodyLineSpacingPt, 1, 100
        );
        documentConfig.codeLineSpacingPt = numberOf(
            "code-line-spacing-pt", documentConfig.codeLineSpacingPt, 1, 100
        );
        documentConfig.headingLineSpacing = String(
            valueOf("heading-line-spacing", documentConfig.headingLineSpacing)
        );
        documentConfig.headingLineSpacingPt = numberOf(
            "heading-line-spacing-pt", documentConfig.headingLineSpacingPt, 1, 100
        );
        documentConfig.headingSpaceBefore = numberOf(
            "heading-space-before", documentConfig.headingSpaceBefore, 0, 200
        );
        documentConfig.headingSpaceAfter = numberOf(
            "heading-space-after", documentConfig.headingSpaceAfter, 0, 200
        );
        documentConfig.headingFirstLineIndent = numberOf(
            "heading-first-indent", documentConfig.headingFirstLineIndent, 0, 200
        );
        documentConfig.bodySpaceBefore = numberOf(
            "body-space-before", documentConfig.bodySpaceBefore, 0, 200
        );
        documentConfig.bodySpaceAfter = numberOf(
            "body-space-after", documentConfig.bodySpaceAfter, 0, 200
        );

        for (var level = 1; level <= 6; level += 1) {
            documentConfig.headingStyleMap[level] = numberOf(
                "heading-style-" + level,
                documentConfig.headingStyleMap[level],
                1,
                6
            );
        }

        tableConfig.headerBold = checkedOf(
            "table-header-bold", tableConfig.headerBold
        );
        tableConfig.topPadding = numberOf(
            "table-top-padding", tableConfig.topPadding, 0, 50
        );
        tableConfig.bottomPadding = numberOf(
            "table-bottom-padding", tableConfig.bottomPadding, 0, 50
        );
        tableConfig.leftPadding = numberOf(
            "table-left-padding", tableConfig.leftPadding, 0, 50
        );
        tableConfig.rightPadding = numberOf(
            "table-right-padding", tableConfig.rightPadding, 0, 50
        );
        tableConfig.minimumColumnWidthCm = numberOf(
            "table-min-width", tableConfig.minimumColumnWidthCm, 0.1, 20
        );
        tableConfig.columnLoadExponent = numberOf(
            "table-width-exponent", tableConfig.columnLoadExponent, 0.1, 3
        );

        return config;
    }

    function refreshPresets(selectedName) {
        var select = byId("preset-select");
        if (!select) {
            return;
        }

        var names = WpsToolboxSettings.listPresetNames();
        select.innerHTML = "";
        var placeholder = document.createElement("option");
        placeholder.value = "";
        placeholder.textContent = "请选择方案（默认：初始方案）";
        select.appendChild(placeholder);
        if (!names.length) {
            return;
        }

        names.forEach(function (name) {
            var option = document.createElement("option");
            option.value = name;
            option.textContent = name;
            select.appendChild(option);
        });
        if (selectedName && names.indexOf(selectedName) !== -1) {
            select.value = selectedName;
        } else {
            select.value = "";
        }
    }

    function saveCurrentConfig() {
        var config = readConfigFromForm();
        WpsToolboxSettings.save(config);
        var schemeName = WpsToolboxSettings.setActivePresetName(
            WpsToolboxSettings.initialPresetName
        );
        setCurrentScheme(schemeName);
        refreshPresets(WpsToolboxSettings.initialPresetName);
        setStatus("当前设置已保存。当前方案：" + schemeName + "。");
        return config;
    }

    function bindEvents() {
        [
            "heading-font-size",
            "body-font-size",
            "code-font-size",
            "table-font-size"
        ].forEach(function (id) {
            var preset = byId(id + "-preset");
            if (preset) {
                preset.addEventListener("change", function () {
                    if (preset.value !== "") {
                        setValue(id, preset.value);
                    }
                });
            }
        });

        byId("body-line-spacing").addEventListener(
            "change",
            updateSpacingControls
        );
        byId("heading-line-spacing").addEventListener(
            "change",
            updateSpacingControls
        );

        byId("apply-format-button").addEventListener("click", function () {
            try {
                var config = readConfigFromForm();
                WpsToolboxSettings.save(config);
                var schemeName = String(valueOf("preset-select", "")).trim() ||
                    WpsToolboxSettings.initialPresetName;
                schemeName = WpsToolboxSettings.setActivePresetName(schemeName);
                setCurrentScheme(schemeName);
                var result = WpsToolboxFormatter.formatSelection(config);
                setStatus(
                    "已完成：" + result.blockCount + " 个内容块，" +
                    result.tableCount + " 个表格。当前应用方案：" + schemeName + "。"
                );
            } catch (error) {
                setStatus(error && error.message ? error.message : String(error), true);
            }
        });

        byId("save-config-button").addEventListener("click", function () {
            try {
                saveCurrentConfig();
            } catch (error) {
                setStatus(error && error.message ? error.message : String(error), true);
            }
        });

        byId("save-preset-button").addEventListener("click", function () {
            try {
                var name = String(valueOf("preset-name", "")).trim();
                var config = readConfigFromForm();
                WpsToolboxSettings.savePreset(name, config);
                WpsToolboxSettings.save(config);
                WpsToolboxSettings.setActivePresetName(name);
                setCurrentScheme(name);
                refreshPresets(name);
                setStatus("方案“" + name + "”已保存。当前方案：" + name + "。");
            } catch (error) {
                setStatus(error && error.message ? error.message : String(error), true);
            }
        });

        byId("load-preset-button").addEventListener("click", function () {
            var name = valueOf("preset-select", "");
            var config = WpsToolboxSettings.loadPreset(name);
            if (!config) {
                setStatus("请先选择一个已保存方案。", true);
                return;
            }
            renderConfig(config);
            WpsToolboxSettings.save(config);
            WpsToolboxSettings.setActivePresetName(name);
            setCurrentScheme(name);
            setStatus("方案“" + name + "”已载入，请点击“应用到选区”。");
        });

        byId("delete-preset-button").addEventListener("click", function () {
            var name = valueOf("preset-select", "");
            if (!name) {
                setStatus("请先选择一个已保存方案。", true);
                return;
            }
            WpsToolboxSettings.deletePreset(name);
            refreshPresets();
            var schemeName = WpsToolboxSettings.getActivePresetName();
            setCurrentScheme(schemeName);
            setStatus("方案“" + name + "”已删除。当前方案：" + schemeName + "。");
        });

        byId("reset-config-button").addEventListener("click", function () {
            var config = WpsToolboxSettings.reset();
            renderConfig(config);
            refreshPresets(WpsToolboxSettings.initialPresetName);
            setStatus("已恢复默认设置。");
        });
    }

    window.onload = function () {
        try {
            renderConfig(WpsToolboxSettings.load());
            refreshPresets(WpsToolboxSettings.getActivePresetName());
            bindEvents();
            setStatus("设置已加载。");
        } catch (error) {
            setStatus(error && error.message ? error.message : String(error), true);
        }
    };
}());
