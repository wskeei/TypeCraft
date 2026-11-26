// npm 在部分 macOS 环境中会丢失 7za 的可执行权限。
// wpsjs 的离线构建需要调用它，因此在构建前安全地补回权限。
var fs = require("fs");

if (process.platform !== "win32") {
    try {
        var sevenZip = require("7zip-bin");
        if (sevenZip.path7za && fs.existsSync(sevenZip.path7za)) {
            fs.chmodSync(sevenZip.path7za, 0o755);
        }
    } catch (error) {
        // 在线构建不依赖 7za；具体构建阶段会给出更明确的错误信息。
    }
}
