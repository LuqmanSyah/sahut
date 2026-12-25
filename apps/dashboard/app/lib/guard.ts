// Pemeriksa bentuk data. Tipe TypeScript diturunkan dari pemeriksanya, sehingga
// keduanya tidak bisa berbeda.
export type Guard<T> = (value: unknown) => value is T;
export type Infer<G> = G extends Guard<infer T> ? T : never;
type Shape = Record<string, Guard<unknown>>;

export const text: Guard<string> = (value) => typeof value === "string";
export const flag: Guard<boolean> = (value) => typeof value === "boolean";
export const count: Guard<number> = (value): value is number =>
  Number.isSafeInteger(value);

export function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function oneOf<const T extends string>(...options: T[]): Guard<T> {
  return (value): value is T => options.some((option) => option === value);
}

export function nullable<T>(guard: Guard<T>): Guard<T | null> {
  return (value): value is T | null => value === null || guard(value);
}

export function list<T>(guard: Guard<T>): Guard<T[]> {
  return (value): value is T[] =>
    Array.isArray(value) && value.every((item) => guard(item));
}

export function object<S extends Shape>(
  shape: S,
): Guard<{ [K in keyof S]: Infer<S[K]> }> {
  return (value): value is { [K in keyof S]: Infer<S[K]> } =>
    record(value) &&
    Object.entries(shape).every(([key, guard]) => guard(value[key]));
}
