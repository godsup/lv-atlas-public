/**
 * Oxlint JS plugin (ESLint-compatible API) that keeps user-facing text out of JSX, so every
 * UI string lives in src/locales/*.json. The brief requires that from day one, and it is
 * what makes adding Russian later a translation job rather than a code change.
 *
 * Flags:
 *   - JSX text:                         <p>Hello</p>
 *   - string literals rendered as text: <p>{"Hello"}</p>
 *   - user-facing attributes:           <img alt="Map" />, <button aria-label="Close">
 * Text without letters ("—", "·", " ") is allowed. Strings hidden inside expressions
 * (cond ? "a" : "b") are not caught; code review covers those.
 */

const HAS_LETTER = /\p{L}/u;

const USER_FACING_ATTRIBUTES = new Set([
  "alt",
  "aria-description",
  "aria-label",
  "aria-placeholder",
  "aria-roledescription",
  "aria-valuetext",
  "label",
  "placeholder",
  "title",
]);

function attributeName(node) {
  const { name } = node;
  return name.type === "JSXNamespacedName" ? `${name.namespace.name}:${name.name.name}` : name.name;
}

function literalText(node) {
  if (!node) return null;
  if (node.type === "Literal" && typeof node.value === "string") return node.value;
  if (node.type === "TemplateLiteral" && node.expressions.length === 0) {
    return node.quasis.map((quasi) => quasi.value.cooked ?? "").join("");
  }
  return null;
}

const noLiteral = {
  meta: {
    type: "problem",
    docs: { description: "Disallow hardcoded user-facing text in JSX; use the locale files." },
    messages: {
      text: 'Hardcoded UI text "{{text}}": add it to src/locales/*.json and render it with t().',
      attribute: 'Hardcoded text in "{{name}}": add it to src/locales/*.json and use t().',
    },
    schema: [],
  },
  create(context) {
    return {
      JSXText(node) {
        const text = node.value.trim();
        if (HAS_LETTER.test(text)) {
          context.report({ node, messageId: "text", data: { text: text.slice(0, 40) } });
        }
      },
      JSXExpressionContainer(node) {
        const parentType = node.parent?.type;
        if (parentType !== "JSXElement" && parentType !== "JSXFragment") return;
        const text = literalText(node.expression);
        if (text && HAS_LETTER.test(text)) {
          context.report({ node, messageId: "text", data: { text: text.trim().slice(0, 40) } });
        }
      },
      JSXAttribute(node) {
        const name = attributeName(node);
        if (!USER_FACING_ATTRIBUTES.has(name) || !node.value) return;
        const value =
          node.value.type === "JSXExpressionContainer" ? node.value.expression : node.value;
        const text = literalText(value);
        if (text && HAS_LETTER.test(text)) {
          context.report({ node, messageId: "attribute", data: { name } });
        }
      },
    };
  },
};

export default {
  meta: { name: "ui-strings" },
  rules: { "no-literal": noLiteral },
};
