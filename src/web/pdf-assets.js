// 只分发离线阅读器使用的模块、字体、字符映射和许可文件。
import { cpSync } from "node:fs";
for (const asset of [
  "legacy/build/pdf.min.mjs",
  "legacy/build/pdf.worker.min.mjs",
  "cmaps",
  "standard_fonts",
  "LICENSE",
])
  cpSync("node_modules/pdfjs-dist/" + asset, "dist/pdfjs/" + asset, {
    recursive: true,
  });
