import type { LucideIcon } from "lucide-react";

interface Props {
  title: string;
  icon: LucideIcon;
  aside?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}

/** A titled box. */
export function Card({ title, icon: Icon, aside, className = "", children }: Props) {
  return (
    <section className={`panel card ${className}`}>
      <header className="card-head">
        <Icon aria-hidden="true" />
        <h2>{title}</h2>
        {aside && <div className="card-aside">{aside}</div>}
      </header>
      {children}
    </section>
  );
}
