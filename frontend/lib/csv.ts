const cell = (value: string | number) => {
  // A leading sign would make a spreadsheet run the text as a formula.
  const text = String(value).replace(/^(?=[=+\-@\t\r])/, "'");
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
};

/** Rows as a CSV file that a spreadsheet opens directly. */
export function csv(rows: (string | number)[][]): string {
  // Excel needs the mark at the start to read Italian letters.
  return `\uFEFF${rows.map((row) => row.map(cell).join(",")).join("\r\n")}\r\n`;
}
