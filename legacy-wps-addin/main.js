// WPS 加载项入口。WPS 会自动加载当前目录下的 index.html。
// 使用普通 script 顺序加载，兼容 wpsjs 的原生 JavaScript 模板。
document.write("<script type='text/javascript' src='js/utils.js'></script>");
document.write("<script type='text/javascript' src='js/config.js'></script>");
document.write("<script type='text/javascript' src='js/settings.js'></script>");
document.write("<script type='text/javascript' src='js/formatter.js'></script>");
document.write("<script type='text/javascript' src='js/ribbon.js'></script>");
