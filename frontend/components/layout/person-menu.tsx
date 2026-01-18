"use client";

import { UserRound } from "lucide-react";
import { useRef } from "react";

import { initials, setPersonName, usePerson } from "@/lib/person";

/** Who is working here. There is no login, so this is only a label for the history. */
export function PersonMenu() {
  const person = usePerson();
  const menu = useRef<HTMLDetailsElement>(null);
  const close = () => menu.current?.removeAttribute("open");
  return (
    <details
      ref={menu}
      className="person"
      onKeyDown={(event) => event.key === "Escape" && close()}
      onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && close()}
    >
      <summary aria-label={person ? `Your name: ${person}` : "Set your name"} title={person || "Set your name"}>
        {person ? initials(person) : <UserRound aria-hidden="true" />}
      </summary>
      <form
        key={person}
        className="panel"
        onSubmit={(event) => {
          event.preventDefault();
          setPersonName(String(new FormData(event.currentTarget).get("name")));
          close();
        }}
      >
        <label className="field-label" htmlFor="person-name">
          Your name
        </label>
        <input id="person-name" name="name" type="text" maxLength={60} autoComplete="name" defaultValue={person} />
        <p className="hint">Shown beside your checks and changes. It is kept in this browser and is not a login.</p>
        <button type="submit" className="button primary">
          Save
        </button>
      </form>
    </details>
  );
}
