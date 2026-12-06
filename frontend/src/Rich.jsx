import ReactMarkdown from "react-markdown";

export const TS = /\[(\d{1,2}:\d{2}(?::\d{2})?)\]/g;
export const toSeconds = (t) => t.split(":").reduce((a, n) => a * 60 + Number(n), 0);

// Markdown text where [mm:ss] becomes a button that seeks the player
export default function Rich({ text, onSeek }) {
  const md = text.replace(TS, (_, t) => `[${t}](#ts-${toSeconds(t)})`);
  return (
    <div className="md">
      <ReactMarkdown
        urlTransform={(u) => u}
        components={{
          a: ({ href, children }) =>
            href?.startsWith("#ts-") ? (
              <button className="ts" onClick={() => onSeek(Number(href.slice(4)))}>{children}</button>
            ) : (
              <a href={href} target="_blank" rel="noreferrer">{children}</a>
            ),
        }}
      >
        {md}
      </ReactMarkdown>
    </div>
  );
}
