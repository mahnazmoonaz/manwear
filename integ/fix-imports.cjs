// استفاده: node fix-imports.cjs <پوشهٔ ماژول> [فایل‌های اضافه...]
// هر import نسبی که به فایل نمی‌رسد را به تنها فایل هم‌نام داخل ماژول وصل می‌کند. فایلی نمی‌سازد و جابه‌جا نمی‌کند.
const fs = require("fs"), path = require("path");
const [root, ...extra] = process.argv.slice(2);
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]));
const strip = (f) => f.replace(/\.(ts|tsx)$/, "");
const files = walk(root).filter((f) => /\.(ts|tsx)$/.test(f) && !/\.d\.ts$/.test(f));
const byBase = {};
for (const f of files) (byBase[path.basename(strip(f))] ||= []).push(strip(f));
const exists = (p) => ["", ".ts", ".tsx", "/index.ts", "/index.tsx"].some((x) => fs.existsSync(p + x) && fs.statSync(p + x).isFile());
let fixed = 0, bad = 0;
for (const file of [...files, ...extra]) {
  const src = fs.readFileSync(file, "utf8");
  const out = src.replace(/(from\s+|import\s+)(["'])(\.{1,2}\/[^"']*)\2/g, (m, pre, q, spec) => {
    const dir = path.dirname(file);
    if (exists(path.resolve(dir, spec))) return m;
    if (/\.(css|svg|png|json)$/.test(spec)) { console.log(`✗ فایل وجود ندارد (اصلاح دستی لازم): ${file}  ←  ${spec}`); bad++; return m; }
    const c = byBase[path.basename(spec)];
    if (!c || c.length !== 1) { console.log(`✗ بدون هدف یکتا: ${file}  ←  ${spec}`); bad++; return m; }
    let rel = path.relative(dir, c[0]).split(path.sep).join("/");
    if (!rel.startsWith(".")) rel = "./" + rel;
    console.log(`✓ ${path.relative(process.cwd(), file)}: ${spec}  →  ${rel}`);
    fixed++;
    return `${pre}${q}${rel}${q}`;
  });
  if (out !== src) fs.writeFileSync(file, out);
}
console.log(`\nاصلاح‌شده: ${fixed} | حل‌نشده: ${bad}`);
