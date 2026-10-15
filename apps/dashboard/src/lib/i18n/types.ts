/** A message is plain text with `{name}` placeholders, or a plural set chosen
 *  by Intl.PluralRules on the `count` parameter. */
export type Plural = { zero?: string; one: string; other: string };
export type Msg = string | Plural;

/** The German half of a namespace must have exactly the English keys. */
export type Translation<T> = { [K in keyof T]: Msg };

export type Params = Record<string, string | number>;
