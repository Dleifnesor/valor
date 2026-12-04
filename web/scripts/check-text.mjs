// check-text.mjs: fail when the UI could print "undefined", "null" or "[object Object]".
// TypeScript's own checks allow `${x}` and "a" + x for any x, so a missing API field slips through as the word
// "undefined" (decella showed "failed · undefined/undefined tests"). This walks every template literal and every
// string `+` in src/ with the type checker and reports each value that may be undefined, null or an object.
// Run: node scripts/check-text.mjs (part of `npm run build`). Fix a report with a fallback (x ?? "–"), a check
// before formatting, or a formatter that takes the whole object.
import ts from "typescript";
import { relative } from "node:path";

const config = ts.getParsedCommandLineOfConfigFile("tsconfig.json", {}, { ...ts.sys, onUnRecoverableConfigFileDiagnostic: () => {} });
const program = ts.createProgram(config.fileNames, config.options);
const checker = program.getTypeChecker();
const problems = [];
// PRINTABLE: objects whose own toString() is the text we want (a URL's query string)
const PRINTABLE = new Set(["URLSearchParams", "URL"]);

// why(): what makes this type unsafe to print, or null when every part of it prints as text
function why(type) {
  for (const part of type.isUnion() ? type.types : [type]) {
    const f = part.flags;
    if (f & (ts.TypeFlags.Undefined | ts.TypeFlags.Void)) return "may be undefined";
    if (f & ts.TypeFlags.Null) return "may be null";
    if (f & (ts.TypeFlags.Object | ts.TypeFlags.NonPrimitive) && !PRINTABLE.has(checker.typeToString(part))) {
      return `is an object (${checker.typeToString(part)})`;
    }
  }
  return null;
}

// report(): note one unsafe value with its file:line and source text
function report(node, reason) {
  const file = node.getSourceFile();
  const { line } = file.getLineAndCharacterOfPosition(node.getStart());
  problems.push(`${relative(process.cwd(), file.fileName)}:${line + 1}  ${node.getText().slice(0, 90)}  ${reason}`);
}

const isText = (node) => !!(checker.getTypeAtLocation(node).flags & ts.TypeFlags.StringLike);

function visit(node) {
  if (ts.isTemplateSpan(node)) {
    const reason = why(checker.getTypeAtLocation(node.expression));
    if (reason) report(node.expression, reason);
  } else if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.PlusToken
             && (isText(node.left) || isText(node.right))) {
    for (const side of [node.left, node.right]) {
      const reason = why(checker.getTypeAtLocation(side));
      if (reason) report(side, reason);
    }
  }
  ts.forEachChild(node, visit);
}

for (const file of program.getSourceFiles()) {
  if (!file.isDeclarationFile && file.fileName.includes("/src/")) visit(file);
}
if (problems.length) {
  console.error(`check-text: ${problems.length} value(s) could show up as undefined/null/[object Object]:\n  ` + problems.join("\n  "));
  process.exit(1);
}
console.log("check-text: every value written into text is a string, number or boolean");
