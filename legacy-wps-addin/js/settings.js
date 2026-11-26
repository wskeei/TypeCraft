// 配置和命名方案的持久化。
// WPS 中优先使用 PluginStorage；在独立浏览器预览任务窗格时退回 localStorage。
var WpsToolboxSettings = (function () {
    var CONFIG_KEY = "wpsDocumentToolbox.config.v2";
    var PRESETS_KEY = "wpsDocumentToolbox.presets.v1";
    var ACTIVE_PRESET_KEY = "wpsDocumentToolbox.activePreset.v1";
    var INITIAL_PRESET_NAME = "初始方案";

    function clone(value) {
        return JSON.parse(JSON.stringify(value));
    }

    function merge(base, overrides) {
        var result = clone(base);
        if (!overrides || typeof overrides !== "object") {
            return result;
        }

        Object.keys(overrides).forEach(function (key) {
            var value = overrides[key];
            if (
                value &&
                typeof value === "object" &&
                !Array.isArray(value) &&
                result[key] &&
                typeof result[key] === "object" &&
                !Array.isArray(result[key])
            ) {
                result[key] = merge(result[key], value);
            } else {
                result[key] = value;
            }
        });
        return result;
    }

    function getPluginStorage() {
        try {
            var app = getWpsApplication();
            return app && app.PluginStorage ? app.PluginStorage : null;
        } catch (error) {
            return null;
        }
    }

    function readFromStorage(key) {
        var storage = getPluginStorage();
        var value = null;

        try {
            if (storage && typeof storage.getItem === "function") {
                value = storage.getItem(key);
            } else if (storage && typeof storage.GetItem === "function") {
                value = storage.GetItem(key);
            }
        } catch (error) {
            value = null;
        }

        if (value !== null && typeof value !== "undefined" && value !== "") {
            return String(value);
        }

        try {
            if (typeof localStorage !== "undefined") {
                return localStorage.getItem(key);
            }
        } catch (error) {
            // 任务窗格的某些安全上下文禁止 localStorage，直接返回空值即可。
        }
        return null;
    }

    function writeToStorage(key, value) {
        var storage = getPluginStorage();
        var written = false;

        try {
            if (storage && typeof storage.setItem === "function") {
                storage.setItem(key, String(value));
                written = true;
            } else if (storage && typeof storage.SetItem === "function") {
                storage.SetItem(key, String(value));
                written = true;
            }
        } catch (error) {
            written = false;
        }

        if (!written) {
            try {
                if (typeof localStorage !== "undefined") {
                    localStorage.setItem(key, String(value));
                    written = true;
                }
            } catch (error) {
                written = false;
            }
        }
        return written;
    }

    function removeFromStorage(key) {
        var storage = getPluginStorage();
        var removed = false;

        try {
            if (storage && typeof storage.removeItem === "function") {
                storage.removeItem(key);
                removed = true;
            } else if (storage && typeof storage.RemoveItem === "function") {
                storage.RemoveItem(key);
                removed = true;
            }
        } catch (error) {
            removed = false;
        }

        try {
            if (typeof localStorage !== "undefined") {
                localStorage.removeItem(key);
                removed = true;
            }
        } catch (error) {
            // 忽略不可用的浏览器存储。
        }
        return removed;
    }

    function parseJson(value, fallback) {
        if (!value) {
            return fallback;
        }
        try {
            return JSON.parse(value);
        } catch (error) {
            return fallback;
        }
    }

    function normalizeConfig(config) {
        return merge(WpsToolboxDefaultConfig, config || {});
    }

    function load() {
        var stored = parseJson(readFromStorage(CONFIG_KEY), {});
        var config = normalizeConfig(stored);
        WpsToolboxConfig = config;
        return clone(config);
    }

    function save(config) {
        var normalized = normalizeConfig(config);
        WpsToolboxConfig = normalized;
        writeToStorage(CONFIG_KEY, JSON.stringify(normalized));
        return clone(normalized);
    }

    function readPresets() {
        var stored = parseJson(readFromStorage(PRESETS_KEY), {});
        return stored && typeof stored === "object" && !Array.isArray(stored)
            ? stored
            : {};
    }

    function savePreset(name, config) {
        var presetName = String(name || "").trim();
        if (!presetName) {
            throw new Error("请先填写方案名称。");
        }

        var presets = readPresets();
        presets[presetName] = normalizeConfig(config);
        writeToStorage(PRESETS_KEY, JSON.stringify(presets));
        return clone(presets[presetName]);
    }

    function getActivePresetName() {
        return String(readFromStorage(ACTIVE_PRESET_KEY) || "").trim() ||
            INITIAL_PRESET_NAME;
    }

    function setActivePresetName(name) {
        var presetName = String(name || "").trim() || INITIAL_PRESET_NAME;
        writeToStorage(ACTIVE_PRESET_KEY, presetName);
        return presetName;
    }

    function loadPreset(name) {
        var presets = readPresets();
        if (!Object.prototype.hasOwnProperty.call(presets, name)) {
            return null;
        }
        return normalizeConfig(presets[name]);
    }

    function deletePreset(name) {
        var presets = readPresets();
        if (Object.prototype.hasOwnProperty.call(presets, name)) {
            delete presets[name];
            writeToStorage(PRESETS_KEY, JSON.stringify(presets));
            if (getActivePresetName() === name) {
                setActivePresetName(INITIAL_PRESET_NAME);
            }
        }
    }

    function listPresetNames() {
        return Object.keys(readPresets()).sort(function (left, right) {
            return left.localeCompare(right);
        });
    }

    function reset() {
        removeFromStorage(CONFIG_KEY);
        removeFromStorage(ACTIVE_PRESET_KEY);
        WpsToolboxConfig = clone(WpsToolboxDefaultConfig);
        return clone(WpsToolboxConfig);
    }

    return {
        load: load,
        save: save,
        reset: reset,
        savePreset: savePreset,
        loadPreset: loadPreset,
        deletePreset: deletePreset,
        listPresetNames: listPresetNames,
        getActivePresetName: getActivePresetName,
        setActivePresetName: setActivePresetName,
        initialPresetName: INITIAL_PRESET_NAME
    };
}());

// 任务窗格打开时即恢复上次使用的配置；没有宿主对象时也不会阻塞解析器测试。
try {
    WpsToolboxSettings.load();
} catch (error) {
    WpsToolboxConfig = WpsToolboxDefaultConfig;
}
