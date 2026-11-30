import type { Source } from "../api/stories.ts";
import { safeUrl, sourceName } from "../stories/sources.ts";

interface ExternalLinkProps {
  href: string;
  children: React.ReactNode;
  className?: string;
}

/** A link to another site, opened in a new tab without handing it a reference to ours. */
export function ExternalLink({ href, children, className }: ExternalLinkProps) {
  const url = safeUrl(href);
  if (!url) return <span className={className}>{children}</span>;
  return (
    <a className={className} href={url} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  );
}

/** Compact source links, e.g. after a claim: "Ziņu Paraugs, Piemēra novada dome". */
export function SourceLinks({ ids, sources }: { ids: number[]; sources: Map<number, Source> }) {
  const cited = ids.flatMap((id) => {
    const source = sources.get(id);
    return source ? [source] : [];
  });
  return (
    <span className="source-links">
      {cited.map((source, index) => (
        <span key={source.id}>
          {index > 0 && ", "}
          <ExternalLink href={source.url}>{sourceName(source)}</ExternalLink>
        </span>
      ))}
    </span>
  );
}
