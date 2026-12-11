const escapeHtml = (value) =>
  String(value).replace(
    /[&<>"']/g,
    (ch) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[ch],
  );

function closingDelimiter(source, delimiter, from) {
  for (
    let index = source.indexOf(delimiter, from);
    index >= 0;
    index = source.indexOf(delimiter, index + delimiter.length)
  ) {
    let backslashes = 0;
    while (source[index - backslashes - 1] === "\\") backslashes++;
    if (backslashes % 2 === 0) return index;
  }
  return -1;
}

function inlineMath(state, silent) {
  const pos = state.pos;
  const source = state.src;
  let open, close;
  if (source.startsWith("\\(", pos)) [open, close] = ["\\(", "\\)"];
  else if (source.startsWith("\\[", pos)) [open, close] = ["\\[", "\\]"];
  else if (source.startsWith("$$", pos)) open = close = "$$";
  else if (source[pos] === "$" && !/\s/.test(source[pos + 1] || " ")) open = close = "$";
  else return false;
  const start = pos + open.length;
  const end = closingDelimiter(source, close, start);
  if (end <= start || end + close.length > state.posMax) return false;
  const formula = source.slice(start, end);
  // В строке «$5 или $10» второй доллар тоже обозначает цену
  if (
    open === "$" &&
    (/\s$|[\r\n]/.test(formula) || /\d/.test(source[end + 1] || "") || source[end + 1] === "$")
  )
    return false;
  if (!silent) {
    const token = state.push("hub_math", "", 0);
    token.content = formula;
    token.markup = source.slice(pos, end + close.length);
    token.meta = { display: open === "$$" || open === "\\[" };
  }
  state.pos = end + close.length;
  return true;
}

function blockMath(state, start, end, silent) {
  const line = (n) => state.src.slice(state.bMarks[n] + state.tShift[n], state.eMarks[n]);
  const first = line(start);
  const open = first.startsWith("$$") ? "$$" : first.startsWith("\\[") ? "\\[" : null;
  if (!open || state.sCount[start] - state.blkIndent >= 4) return false;
  const close = open === "$$" ? "$$" : "\\]";
  const lines = [first.slice(open.length)];
  let last = start;
  let index = closingDelimiter(lines[0], close, 0);
  while (index < 0 && ++last < end) {
    if (state.sCount[last] < state.blkIndent || /^\s*(?:\x60{3,}|~{3,})/.test(line(last))) return false;
    lines.push(line(last));
    index = closingDelimiter(lines.at(-1), close, 0);
  }
  if (
    index < 0 ||
    lines
      .at(-1)
      .slice(index + close.length)
      .trim()
  )
    return false;
  if (!silent) {
    const token = state.push("hub_math", "", 0);
    token.block = true;
    token.map = [start, last + 1];
    token.markup = open + lines.join("\n");
    lines[lines.length - 1] = lines.at(-1).slice(0, index);
    token.content = lines.join("\n").trim();
    token.meta = { display: true };
    state.line = last + 1;
  }
  return true;
}

let markdown;
let fontFailed = false;
function assetsAvailable() {
  if (!globalThis.markdownit || !globalThis.katex || fontFailed) return false;
  try {
    return Boolean(globalThis.document.getElementById("hubMathStyles")?.sheet?.cssRules.length);
  } catch {
    return false;
  }
}
globalThis.document.fonts?.addEventListener("loadingerror", (event) => {
  if (fontFailed || !event.fontfaces.some((font) => /^KaTeX_/.test(font.family))) return;
  fontFailed = true;
  globalThis.dispatchEvent(new Event("nrv-hub-renderer-fallback"));
});

function render(text) {
  const plain = () => '<span class="hub-answer-plain">' + escapeHtml(text) + "</span>";
  if (!assetsAvailable() || text.length > 100000) return plain();
  try {
    if (!markdown) {
      markdown = globalThis.markdownit({ html: false, breaks: true });
      markdown.validateLink = (url) => /^(?:https?:|mailto:)/i.test(url);
      markdown.renderer.rules.image = (tokens, index) => escapeHtml(tokens[index].content);
      markdown.inline.ruler.before("escape", "hub_math", inlineMath);
      markdown.block.ruler.before("paragraph", "hub_math", blockMath);
      markdown.renderer.rules.hub_math = (tokens, index) => {
        const token = tokens[index];
        let html;
        try {
          if (token.content.length > 4000) throw new Error("Formula too long");
          html = globalThis.katex.renderToString(token.content, {
            displayMode: token.meta.display,
            output: "htmlAndMathml",
            trust: false,
            throwOnError: true,
            strict: "error",
            maxExpand: 200,
            maxSize: 20,
          });
        } catch {
          html = '<code class="hub-math-fallback">' + escapeHtml(token.markup) + "</code>";
        }
        return token.block ? '<div class="hub-math-block">' + html + "</div>\n" : html;
      };
    }
    return markdown.render(text);
  } catch {
    return plain();
  }
}

const nrvRenderHubAnswer = (text) => render(String(text ?? ""));
const nrvHubRenderingAvailable = assetsAvailable;

export { nrvHubRenderingAvailable, nrvRenderHubAnswer };
