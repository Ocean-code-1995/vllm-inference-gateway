import { useState, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { createLowlight } from "lowlight";
import type { RootContent } from "hast";
import { Check, Copy } from "lucide-react";

import python from "highlight.js/lib/languages/python";
import json from "highlight.js/lib/languages/json";
import bash from "highlight.js/lib/languages/bash";
import javascript from "highlight.js/lib/languages/javascript";
import typescript from "highlight.js/lib/languages/typescript";
import sql from "highlight.js/lib/languages/sql";

const highlighter = createLowlight({
  python,
  json,
  bash,
  javascript,
  typescript,
  sql,
});

function highlighted(node: RootContent, index: number): ReactNode {
  if (node.type === "text") return node.value;
  if (node.type !== "element") return null;
  const classes = node.properties.className;
  return (
    <span
      key={index}
      className={Array.isArray(classes) ? classes.join(" ") : undefined}
    >
      {node.children.map(highlighted)}
    </span>
  );
}

function CodeBlock({ source, language }: { source: string; language: string }) {
  const [copied, setCopied] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(source);
      setCopied("Copied");
    } catch {
      setCopied("Copy failed");
    }
  }
  return (
    <figure className="code">
      <figcaption>
        <span>{language || "plain text"}</span>
        <button type="button" onClick={() => void copy()}>
          {copied === "Copied" ? <Check size={14} /> : <Copy size={14} />}{" "}
          {copied || "Copy code"}
        </button>
      </figcaption>
      <pre>
        <code>
          {highlighter.registered(language)
            ? highlighter.highlight(language, source).children.map(highlighted)
            : source}
        </code>
      </pre>
    </figure>
  );
}
export function Markdown({ source }: { source: string }) {
  if (/^\s*[[{]/.test(source)) {
    try {
      JSON.parse(source);
      return <CodeBlock source={source} language="json" />;
    } catch {
      // Keep incomplete or malformed JSON readable as it streams.
      if (
        /^\s*\{/.test(source) ||
        /^\s*\[\s*(?:$|["{[\d-]|true|false|null)/.test(source)
      )
        return <CodeBlock source={source} language="" />;
    }
  }
  return (
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      skipHtml
      components={{
        img: () => null,
        a: ({ children }) => <span>{children}</span>,
        pre: ({ node, children }) => {
          const code = node?.children[0];
          if (code?.type !== "element" || code.tagName !== "code")
            return <pre>{children}</pre>;
          const classes = code.properties.className;
          const language = Array.isArray(classes)
            ? String(
                classes.find((x) => String(x).startsWith("language-")) || "",
              ).slice(9)
            : "";
          const text = code.children
            .map((x) => (x.type === "text" ? x.value : ""))
            .join("")
            .replace(/\n$/, "");
          return <CodeBlock source={text} language={language} />;
        },
      }}
    >
      {source}
    </ReactMarkdown>
  );
}
