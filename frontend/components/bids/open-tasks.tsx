import { ListTodo, TriangleAlert } from "lucide-react";
import Link from "next/link";

import { useT } from "#i18n";
import { formatDate } from "@/lib/format";
import { describeAlerts, TASK_ALERTS, TASK_STATUS, taskTitle } from "@/lib/tasks";
import { splitTitle } from "@/lib/titles";
import type { OpenTask } from "@/lib/types";

/** Above the bids: how many tasks need attention now. */
export function TaskAlerts({ tasks }: { tasks: OpenTask[] }) {
  const t = useT();
  const text = describeAlerts(t, tasks);
  if (!text) return null;
  return (
    <p className="panel task-alerts" role="status">
      <TriangleAlert aria-hidden="true" />
      <strong>{text}</strong>
      <Link href="/bids?view=tasks">{t("See the tasks")}</Link>
    </p>
  );
}

/** The open tasks of all running bids, closest date first. */
export function OpenTasks({ tasks }: { tasks: OpenTask[] }) {
  const t = useT();
  if (!tasks.length) return <p className="hint">{t("No open tasks. Add them on the page of a tender you follow.")}</p>;
  return (
    <section className="panel open-tasks">
      <h2>
        <ListTodo aria-hidden="true" /> {t("Open tasks")} <span className="muted">{tasks.length}</span>
      </h2>
      <ul>
        {tasks.map((task) => (
          <li key={task.id} data-alert={task.alert ?? undefined}>
            <div>
              <strong>{taskTitle(t, task)}</strong>
              <Link href={`/tenders/${encodeURIComponent(task.tender_id)}`} prefetch={false} lang="it">
                {splitTitle(task.tender_title, task.buyer).name}
              </Link>
              {task.notes && <span className="hint">{task.notes}</span>}
            </div>
            <span className={`task-status status-${task.status}`}>{t(TASK_STATUS[task.status])}</span>
            <span>{task.person || <span className="muted">{t("Nobody yet")}</span>}</span>
            <span>
              {task.due ? formatDate(t, task.due) : <span className="muted">{t("No date")}</span>}
              {task.alert && <span className="task-alert">{t(TASK_ALERTS[task.alert])}</span>}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
