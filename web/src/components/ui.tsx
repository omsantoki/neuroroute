import { useId, type ReactNode } from "react";

export function Arrow() {
  return (
    <span className="btn__arrow" aria-hidden="true">
      →
    </span>
  );
}

export function Caption({ num, children }: { num: string; children: ReactNode }) {
  return (
    <p className="caption">
      <span className="caption__num">{num}</span>
      <span className="caption__text">{children}</span>
    </p>
  );
}

export function Errata({ title = "Erratum", children }: { title?: string; children: ReactNode }) {
  return (
    <div className="errata" role="alert">
      <span className="errata__title">{title}</span>
      <p>{children}</p>
    </div>
  );
}

export function Footnotes({ notes }: { notes: ReactNode[] }) {
  if (!notes.length) return null;
  return (
    <ol className="footnotes">
      {notes.map((note, i) => (
        <li key={i}>
          <span>{note}</span>
        </li>
      ))}
    </ol>
  );
}

export interface PunchedOption<T extends string> {
  value: T;
  name: ReactNode;
  note?: ReactNode;
}

/** Radio group whose selected option is a punched hole through to the board. */
export function Punched<T extends string>({
  legend,
  options,
  value,
  onChange,
  stack = false,
  hideLegend = false,
}: {
  legend: string;
  options: PunchedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  stack?: boolean;
  hideLegend?: boolean;
}) {
  const name = useId();
  return (
    <fieldset style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}>
      <legend className={hideLegend ? "visually-hidden" : "label"}>{legend}</legend>
      <div className={`punched${stack ? " punched--stack" : ""}`}>
        {options.map((o) => (
          <label className="punched__option" key={o.value}>
            <input
              type="radio"
              name={name}
              value={o.value}
              checked={value === o.value}
              onChange={() => onChange(o.value)}
            />
            <span className="punched__hole" aria-hidden="true" />
            <span className="punched__text">
              <span className="punched__name">{o.name}</span>
              {o.note ? <span className="punched__note">{o.note}</span> : null}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function Check({
  checked,
  onChange,
  children,
  note,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: ReactNode;
  note?: ReactNode;
}) {
  return (
    <div className="punched">
      <label className="punched__option punched__option--square">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
        <span className="punched__hole" aria-hidden="true" />
        <span className="punched__text">
          <span className="punched__name">{children}</span>
          {note ? <span className="punched__note">{note}</span> : null}
        </span>
      </label>
    </div>
  );
}

export function Division({
  id,
  head,
  note,
  wide = false,
  children,
}: {
  id?: string;
  head: ReactNode;
  note?: ReactNode;
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <section className={`division${wide ? " division--wide" : ""}`} id={id} aria-labelledby={id ? `${id}-head` : undefined}>
      <h2 className="hang" id={id ? `${id}-head` : undefined}>
        {head}
        {note ? <small>{note}</small> : null}
      </h2>
      <div className="division__body">{children}</div>
    </section>
  );
}
