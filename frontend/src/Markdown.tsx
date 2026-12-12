import {
  isValidElement,
  useRef,
  useState,
  type ReactNode,
} from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import rehypeSanitize from "rehype-sanitize";
import "katex/dist/katex.min.css";
import "highlight.js/styles/github-dark-dimmed.css";
import type { ContentBlock } from "./types";
import { ImageBlock, MediaBlock } from "./Media";

function languageFrom(children: ReactNode): string {
  const child = Array.isArray(children) ? children[0] : children;
  if (isValidElement(child)) {
    const className = (child.props as { className?: string }).className || "";
    const match = /language-([\w-]+)/.exec(className);
    if (match) return match[1];
  }
  return "código";
}

function CopyablePre({ children }: { children?: ReactNode }) {
  const ref = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);
  const language = languageFrom(children);

  const copy = async () => {
    const text = ref.current?.innerText ?? "";
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard bloqueado por el navegador */
    }
  };

  return (
    <div className="code-block">
      <div className="code-block-head">
        <span>{language}</span>
        <button type="button" onClick={copy}>
          {copied ? "Copiado" : "Copiar"}
        </button>
      </div>
      <pre ref={ref}>{children}</pre>
    </div>
  );
}

const COMPONENTS: Components = {
  pre: ({ children }) => <CopyablePre>{children}</CopyablePre>,
  a: ({ href, children, ...props }) => {
    const external = Boolean(href && /^https?:\/\//i.test(href));
    return (
      <a
        href={href}
        target={external ? "_blank" : undefined}
        rel={external ? "noopener noreferrer" : undefined}
        {...props}
      >
        {children}
      </a>
    );
  },
  img: ({ src, alt }) => (
    <ImageBlock
      block={{
        type: "image",
        url: typeof src === "string" ? src : "",
        alt: alt || "Imagen",
      }}
    />
  ),
  table: ({ children }) => (
    <div className="markdown-table-wrap">
      <table>{children}</table>
    </div>
  ),
  input: ({ type, checked, ...props }) => (
    <input type={type} checked={checked} readOnly {...props} />
  ),
};

export function Markdown({
  content,
  className = "",
}: {
  content: string;
  className?: string;
}) {
  return (
    <div className={`markdown ${className}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[
          rehypeSanitize,
          rehypeKatex,
          [rehypeHighlight, { detect: true, ignoreMissing: true }],
        ]}
        components={COMPONENTS}
        skipHtml
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

export function MessageContent({
  content,
  blocks,
  role,
}: {
  content: string;
  blocks?: ContentBlock[];
  role: "user" | "assistant" | "system";
}) {
  if (role === "user") {
    return <div className="plain-message">{content}</div>;
  }

  const items: ContentBlock[] = blocks?.length
    ? blocks
    : [{ type: "text", text: content }];

  return (
    <div className="message-content">
      {items.map((block, index) => {
        if (block.type === "text") {
          if (!block.text?.trim()) return null;
          return <Markdown key={`text-${index}`} content={block.text} />;
        }
        return <MediaBlock key={`${block.type}-${index}`} block={block} />;
      })}
    </div>
  );
}
