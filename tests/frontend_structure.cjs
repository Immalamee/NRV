const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { parse } = require("acorn");

const root = path.join(__dirname, "..", "frontend");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");

const modules = new Map();
const handlers = new Set();
const used = new Set();
const translations = new Set();
const locales = new Map();

function inspectMarkup(source, file) {
  for (const [, key] of source.matchAll(/(?:\btr\("|data-i18n(?:-placeholder|-value)?=")([\w-]+)"(?!\s*\+)/g))
    translations.add(key);
  assert.doesNotMatch(source, /\bon(?:click|input|change|mouseenter|mouseleave)\s*=\s*["']/i, file);
  for (const [, name] of source.matchAll(/data-(?:click|input|change|mouseenter|mouseleave)="([^"]+)"/g)) {
    if (!name.includes("$")) used.add(name);
  }
}

function keys(node) {
  const names = node.properties.map((p) => p.key.name ?? p.key.value);
  assert.equal(
    names.length,
    new Set(names).size,
    "Duplicate keys: " + names.filter((key, i) => names.indexOf(key) !== i),
  );
  return names.sort();
}

function inspect(file) {
  if (modules.has(file)) return modules.get(file);
  const source = fs.readFileSync(path.join(root, file), "utf8");
  inspectMarkup(source, file);
  const tree = parse(source, { ecmaVersion: "latest", sourceType: "module" });
  const names = new Set();
  // При циклическом импорте список экспортов нужен до обхода зависимостей
  for (const node of tree.body) {
    if (node.type === "ExportNamedDeclaration")
      for (const spec of node.specifiers) names.add(spec.exported.name);
    if (node.type !== "VariableDeclaration") continue;
    for (const decl of node.declarations) {
      if (file === "core/actions.js" && decl.id.name === "actions")
        keys(decl.init).forEach((name) => handlers.add(name));
      if (file.startsWith("locales/")) locales.set(file, keys(decl.init));
    }
  }
  modules.set(file, names);
  for (const node of tree.body) {
    if (node.type !== "ImportDeclaration") continue;
    const from = path.posix.join(path.posix.dirname(file), node.source.value);
    const available = inspect(from);
    for (const spec of node.specifiers)
      assert.ok(available.has(spec.imported.name), file + " imports " + spec.imported.name + " from " + from);
  }
  return names;
}

inspectMarkup(html, "index.html");
const entry = [...html.matchAll(/<script type="module" src="\/static\/([^"]+)"/g)].map((m) => m[1]);
assert.deepEqual(entry, ["app.js"]);
inspect(entry[0]);
for (const name of used) assert.ok(handlers.has(name), "Missing action " + name);
assert.equal(locales.size, 2);
const fallback = new Set(locales.get("locales/en.js"));
for (const key of [...translations, ...locales.get("locales/ru.js")])
  assert.ok(fallback.has(key), "Missing translation " + key);
for (const file of fs.readdirSync(root, { recursive: true })) {
  const name = file.split(path.sep).join("/");
  if (name.endsWith(".js") && !name.startsWith("vendor/"))
    assert.ok(modules.has(name), "Unreachable module " + name);
}
console.log(
  modules.size +
    " modules, " +
    handlers.size +
    " actions, " +
    locales.get("locales/ru.js").length +
    " translations",
);
