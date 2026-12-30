"use client";

import { ListTodo, Plus, X } from "lucide-react";
import Link from "next/link";
import { useOptimistic, useState } from "react";

import { rich, useT } from "#i18n";
import { Card } from "@/components/ui/card";
import { ProgressBar } from "@/components/ui/progress-bar";
import { formatDate } from "@/lib/format";
import { fromDocuments, isLate, TASK_STATUS, taskTitle } from "@/lib/tasks";
import type { Task, TaskStatus, TenderDetail } from "@/lib/types";
import { type TaskChange, useBid } from "@/lib/use-bid";

type Step = { id: number; change: TaskChange | null };

function apply(tasks: Task[], { id, change }: Step): Task[] {
  if (!change) return tasks.filter((task) => task.id !== id);
  const { status, ...rest } = change;
  const done = status ? status === "done" : change.done;
  return tasks.map((task) =>
    task.id === id
      ? {
          ...task,
          ...rest,
          status: status ?? (done === undefined ? task.status : done ? "done" : "todo"),
          ...(done === undefined ? {} : { done_at: done ? "now" : null, done_by: "" }),
        }
      : task,
  );
}

/** What to prepare for this bid, who does it and by when. */
export function Checklist({ tender, base }: { tender: TenderDetail; base: string }) {
  const t = useT();
  const { busy, error, addTasks, changeTask, removeTask } = useBid(tender.tender_id);
  const [tasks, show] = useOptimistic(tender.tasks, apply);
  const [title, setTitle] = useState("");
  const suggested = tender.suggested_tasks;
  const people = [...new Set(tasks.map((task) => task.person).filter(Boolean))];

  return (
    <Card
      title={t("Checklist")}
      icon={ListTodo}
      className="checklist"
      aside={
        tasks.length > 0 && (
          <ProgressBar
            label={t("Tasks done")}
            word={t("done")}
            progress={{ checked: tasks.filter((task) => task.done_at).length, total: tasks.length }}
          />
        )
      }
    >
      {!tasks.length && (
        <p className="hint">{t("Nothing here yet. Add the suggested tasks below, or write your own.")}</p>
      )}
      <datalist id="task-people">
        {people.map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
      <ul className="task-list">
        {tasks.map((task) => (
          <TaskRow
            key={task.id}
            task={task}
            base={base}
            onChange={(change) => changeTask(task.id, change, () => show({ id: task.id, change }))}
            onRemove={() => removeTask(task.id, () => show({ id: task.id, change: null }))}
          />
        ))}
      </ul>
      <form
        className="action-row"
        onSubmit={(event) => {
          event.preventDefault();
          if (title.trim()) addTasks([{ title }], () => setTitle(""));
        }}
      >
        <input
          type="text"
          aria-label={t("New task")}
          placeholder={t("Write your own task")}
          maxLength={300}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
        <button type="submit" className="button" disabled={busy || !title.trim()}>
          <Plus aria-hidden="true" />
          {t("Add")}
        </button>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {suggested.length > 0 && (
        <details className="suggested" open={!tender.tasks.length || undefined}>
          <summary>{rich(t, "Suggested tasks {0}", <span className="muted">{suggested.length}</span>)}</summary>
          <p className="hint">
            {t(
              "From the documents and from the usual steps of an Italian tender. Check in the documents which ones you need.",
            )}
          </p>
          <ul>
            {suggested.map((item) => (
              <li key={item.key}>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={t("Add: {0}", taskTitle(t, item))}
                  disabled={busy}
                  onClick={() => addTasks([item])}
                >
                  <Plus aria-hidden="true" />
                </button>
                <TaskText task={item} base={base} />
              </li>
            ))}
          </ul>
          <button type="button" className="button" disabled={busy} onClick={() => addTasks(suggested)}>
            {t("Add all {0}", suggested.length)}
          </button>
        </details>
      )}
    </Card>
  );
}

function TaskText({ task, base }: { task: { key: string; title: string; detail: string }; base: string }) {
  const t = useT();
  return (
    <span className="task-text">
      <span>{taskTitle(t, task)}</span>
      {(task.detail || fromDocuments(task.key)) && (
        <span className="hint">
          {t(task.detail)}{" "}
          {fromDocuments(task.key) && <Link href={`${base}/requirements?r=${task.key}`}>{t("See the page")}</Link>}
        </span>
      )}
    </span>
  );
}

/** The status and the notes of a task. The first words of a note show without opening it. */
function TaskMore({ task, onChange }: { task: Task; onChange: (change: TaskChange) => void }) {
  const t = useT();
  const name = taskTitle(t, task);
  return (
    <details className="task-more">
      <summary>
        <span className={`task-status status-${task.status}`}>{t(TASK_STATUS[task.status])}</span>
        {task.notes ? <span className="task-note">{task.notes}</span> : t("Add a note")}
      </summary>
      <div>
        <select
          aria-label={t("Status: {0}", name)}
          value={task.status}
          onChange={(event) => onChange({ status: event.target.value as TaskStatus })}
        >
          {Object.entries(TASK_STATUS).map(([status, text]) => (
            <option key={status} value={status}>
              {t(text)}
            </option>
          ))}
        </select>
        <textarea
          key={task.notes}
          rows={2}
          maxLength={2000}
          aria-label={t("Notes: {0}", name)}
          placeholder={t("Notes")}
          defaultValue={task.notes}
          onBlur={(event) => {
            const notes = event.target.value.trim();
            if (notes !== task.notes) onChange({ notes });
          }}
        />
      </div>
    </details>
  );
}

function TaskRow({
  task,
  base,
  onChange,
  onRemove,
}: {
  task: Task;
  base: string;
  onChange: (change: TaskChange) => void;
  onRemove: () => void;
}) {
  const t = useT();
  const done = Boolean(task.done_at);
  return (
    <li data-done={done} data-late={isLate(task)}>
      <input
        type="checkbox"
        aria-label={t("Done: {0}", taskTitle(t, task))}
        checked={done}
        onChange={(event) => onChange({ done: event.target.checked })}
      />
      <div>
        <TaskText task={task} base={base} />
        {done && task.done_by && (
          <span className="hint">
            {task.done_by}, {formatDate(t, task.done_at)}
          </span>
        )}
      </div>
      <input
        key={`person ${task.person}`}
        type="text"
        list="task-people"
        aria-label={t("Who does it: {0}", taskTitle(t, task))}
        placeholder={t("Who?")}
        maxLength={60}
        defaultValue={task.person}
        onBlur={(event) => {
          const person = event.target.value.trim();
          if (person !== task.person) onChange({ person });
        }}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
      <input
        key={`due ${task.due}`}
        type="date"
        aria-label={t("Ready by: {0}", taskTitle(t, task))}
        defaultValue={task.due ?? ""}
        onBlur={(event) => {
          // An unfinished date reads as empty. Only a really emptied field removes the date.
          const due = event.target.value || null;
          if (due !== task.due && !event.target.validity.badInput) onChange({ due });
        }}
      />
      <button
        type="button"
        className="icon-button"
        aria-label={t("Remove: {0}", taskTitle(t, task))}
        onClick={onRemove}
      >
        <X aria-hidden="true" />
      </button>
      <TaskMore task={task} onChange={onChange} />
    </li>
  );
}
