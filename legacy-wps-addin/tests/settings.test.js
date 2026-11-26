var assert = require("node:assert/strict");
var fs = require("node:fs");
var path = require("node:path");
var vm = require("node:vm");

var storedValues = {};
var pluginStorage = {
    getItem: function (key) {
        return Object.prototype.hasOwnProperty.call(storedValues, key)
            ? storedValues[key]
            : null;
    },
    setItem: function (key, value) {
        storedValues[key] = String(value);
    },
    removeItem: function (key) {
        delete storedValues[key];
    }
};

var context = {
    Math: Math,
    Number: Number,
    String: String,
    JSON: JSON,
    Object: Object,
    Array: Array,
    console: console,
    isFinite: isFinite,
    document: { location: "" },
    Application: { PluginStorage: pluginStorage }
};
vm.createContext(context);

["js/utils.js", "js/config.js", "js/settings.js"].forEach(function (file) {
    var source = fs.readFileSync(path.join(__dirname, "..", file), "utf8");
    vm.runInContext(source, context, { filename: file });
});

var config = context.WpsToolboxSettings.load();
assert.equal(config.fonts.chinese, "宋体");
config.document.bodyFontSize = 12;
context.WpsToolboxSettings.save(config);
assert.equal(
    context.WpsToolboxSettings.load().document.bodyFontSize,
    12
);

context.WpsToolboxSettings.savePreset("报告", config);
assert.equal(context.WpsToolboxSettings.listPresetNames().join(","), "报告");
assert.equal(
    context.WpsToolboxSettings.loadPreset("报告").document.bodyFontSize,
    12
);
assert.equal(
    context.WpsToolboxSettings.getActivePresetName(),
    "初始方案"
);
context.WpsToolboxSettings.setActivePresetName("报告");
assert.equal(
    context.WpsToolboxSettings.getActivePresetName(),
    "报告"
);
context.WpsToolboxSettings.deletePreset("报告");
assert.equal(context.WpsToolboxSettings.listPresetNames().length, 0);
assert.equal(
    context.WpsToolboxSettings.getActivePresetName(),
    "初始方案"
);

context.WpsToolboxSettings.reset();
assert.equal(
    context.WpsToolboxSettings.load().document.bodyFontSize,
    10.5
);

console.log("Settings persistence tests passed.");
