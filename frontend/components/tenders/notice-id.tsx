import { SOURCES, sourceOf } from "@/lib/source";

/** Where the notice comes from and its number there. */
export function NoticeId({ id }: { id: string }) {
  const source = sourceOf(id);
  return (
    <span className="notice-id">
      <span className="source" data-source={source}>
        {SOURCES[source]}
      </span>
      <span className="code">{id}</span>
    </span>
  );
}
