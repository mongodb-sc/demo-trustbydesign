/** Wraps the first occurrence of `quote` in `<mark>`; plain text when there is no match. */
export function Highlight({ text, quote }: { text: string; quote?: string | null }) {
  const at = quote ? text.indexOf(quote) : -1
  if (!quote || at < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded bg-yellow-200 px-0.5">{quote}</mark>
      {text.slice(at + quote.length)}
    </>
  )
}
