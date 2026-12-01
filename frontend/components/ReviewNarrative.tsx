/** Keep the saved paragraphs and line breaks, including coverage and follow-up notes. */
export function ReviewNarrative({ text, moreLabel }: { text: string; moreLabel?: string }) {
  const paragraphs = text.trim().split(/\r?\n[\t ]*\r?\n+/).filter(Boolean);
  const paragraph = (body: string, index: number) => (
    <p key={index} className="whitespace-pre-line break-words [overflow-wrap:anywhere]">{body}</p>
  );
  return (
    <div className="max-w-prose space-y-3 text-sm leading-relaxed">
      {moreLabel && paragraphs.length > 1
        ? (
          <>
            {paragraph(paragraphs[0], 0)}
            <details>
              <summary className="cursor-pointer font-semibold">{moreLabel}</summary>
              <div className="mt-3 space-y-3">{paragraphs.slice(1).map(paragraph)}</div>
            </details>
          </>
        )
        : paragraphs.map(paragraph)}
    </div>
  );
}
