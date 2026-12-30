import { Check, CircleHelp, type LucideIcon, TriangleAlert, X } from "lucide-react";

import { useT } from "#i18n";
import type { Status } from "@/lib/types";

const MARKS: Record<Status, { icon: LucideIcon; word: string }> = {
  pass: { icon: Check, word: "Good" },
  fail: { icon: X, word: "Problem" },
  review: { icon: TriangleAlert, word: "Check" },
  unknown: { icon: CircleHelp, word: "Not known" },
  not_applicable: { icon: CircleHelp, word: "Not known" },
};

interface Props {
  status: Status;
  /** What is read out instead of the usual word for this mark. */
  word?: string;
  children: React.ReactNode;
}

/** One line of a list with its mark. The word behind the mark is read out. */
export function Point({ status, word, children }: Props) {
  const t = useT();
  const { icon: Icon, word: usual } = MARKS[status];
  return (
    <li className={`point point-${status}`}>
      <Icon aria-hidden="true" />
      <div>
        <span className="sr-only">{t(word ?? usual)}: </span>
        {children}
      </div>
    </li>
  );
}
