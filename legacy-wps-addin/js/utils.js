// WPS 的不同版本对枚举值的暴露方式略有差异。
// 统一从这里取值，避免业务代码直接依赖 wdAlignParagraphCenter 等裸常量。
var WPS_Enum = {
    wdCollapseEnd: 0,
    wdCollapseStart: 1,
    wdAlignParagraphCenter: 1,
    wdCellAlignVerticalCenter: 1,
    wdAlignRowCenter: 1,
    wdLineSpaceSingle: 0,
    wdLineSpace1pt5: 1,
    wdLineSpaceExactly: 4,
    wdRowHeightAuto: 0,
    wdWord8TableBehavior: 0,
    wdAutoFitFixed: 0,
    wdAutoFitWindow: 2,
    wdPreferredWidthPoints: 3,
    wdAdjustNone: 0,
    wdStyleNormal: -1,
    wdStyleHeading1: -2,
    wdStyleHeading2: -3,
    wdStyleHeading3: -4,
    wdStyleHeading4: -5,
    wdStyleHeading5: -6,
    wdStyleHeading6: -7
};

function getWpsApplication() {
    if (typeof window !== "undefined") {
        if (window.Application) {
            return window.Application;
        }
        if (window.wps) {
            return window.wps;
        }
    }

    if (typeof Application !== "undefined") {
        return Application;
    }
    if (typeof wps !== "undefined") {
        return wps;
    }
    return null;
}

function ensureApplicationEnums(app) {
    if (!app) {
        return;
    }

    try {
        if (typeof app.Enum !== "object") {
            app.Enum = WPS_Enum;
        }
    } catch (error) {
        // 某些版本的 Enum 是只读对象；业务代码仍会使用本地回退值。
    }
}

function getWpsEnum(app, name) {
    try {
        if (app && app.Enum && typeof app.Enum[name] !== "undefined") {
            return app.Enum[name];
        }
    } catch (error) {
        // 使用下面的兼容回退值。
    }

    return typeof WPS_Enum[name] !== "undefined" ? WPS_Enum[name] : 0;
}

function setIfSupported(target, propertyName, value) {
    if (!target) {
        return false;
    }

    try {
        target[propertyName] = value;
        return true;
    } catch (error) {
        return false;
    }
}

function centimetersToPoints(value) {
    // 1 cm = 28.3464567 pt。加载项中直接使用这个换算可减少对宿主全局函数的依赖。
    return Number(value) * 28.3464567;
}

function getUrlPath() {
    var url = decodeURI(String(document.location));
    var slashIndex = url.lastIndexOf("/");
    return slashIndex >= 0 ? url.substring(0, slashIndex) : url;
}

function showWpsMessage(message, title) {
    var text = title ? title + "\n\n" + message : message;
    if (typeof alert === "function") {
        alert(text);
    }
}

function normalizeLineBreaks(text) {
    return String(text || "")
        .replace(/\r\n/g, "\n")
        .replace(/\r/g, "\n");
}

function isFiniteNumber(value) {
    return typeof value === "number" && isFinite(value);
}

function clamp(value, minimum, maximum) {
    return Math.max(minimum, Math.min(maximum, value));
}
