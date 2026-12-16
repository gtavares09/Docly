import { JsonSchema } from '../core/models';

export const TYPE_LABELS: Record<string, string> = {
  string: 'string',
  integer: 'int',
  number: 'number',
  boolean: 'boolean',
  object: 'object',
  array: 'array',
};

export function schemaType(s: JsonSchema | null | undefined): string {
  if (!s) return 'string';
  let t = s.type;
  if (Array.isArray(t)) t = t.find((x) => x !== 'null') ?? 'string';
  if (!t) {
    if (s.properties) return 'object';
    if (s.items) return 'array';
    if (s.oneOf || s.anyOf) return 'mixed';
    return 'string';
  }
  return t;
}

/** Rótulo legível: "array of objects", "int32", "string · date-time" etc. */
export function typeLabel(s: JsonSchema | null | undefined): string {
  const t = schemaType(s);
  if (t === 'array') {
    const inner = schemaType(s?.items);
    return `array of ${inner === 'object' ? 'objects' : inner + 's'}`;
  }
  if (s?.format) return `${TYPE_LABELS[t] ?? t} · ${s.format}`;
  return TYPE_LABELS[t] ?? t;
}

export function isComplex(s: JsonSchema | null | undefined): boolean {
  const t = schemaType(s);
  return (t === 'object' && !!s?.properties && Object.keys(s.properties).length > 0) || (t === 'array' && schemaType(s?.items) === 'object' && !!s?.items?.properties);
}

export function childProps(s: JsonSchema | null | undefined): [string, JsonSchema][] {
  if (!s) return [];
  const target = schemaType(s) === 'array' ? s.items : s;
  return Object.entries(target?.properties ?? {});
}

export function isRequired(parent: JsonSchema | null | undefined, name: string): boolean {
  const target = schemaType(parent) === 'array' ? parent?.items : parent;
  return !!target?.required?.includes(name);
}

export function sampleFromSchema(s: JsonSchema | null | undefined, depth = 0): unknown {
  if (!s || depth > 8) return null;
  if (s.example !== undefined) return s.example;
  if (s.default !== undefined) return s.default;
  if (s.enum?.length) return s.enum[0];
  if (s.oneOf?.length) return sampleFromSchema(s.oneOf[0], depth + 1);
  if (s.anyOf?.length) return sampleFromSchema(s.anyOf[0], depth + 1);
  const t = schemaType(s);
  if (t === 'object') {
    return Object.fromEntries(Object.entries(s.properties ?? {}).map(([k, v]) => [k, sampleFromSchema(v, depth + 1)]));
  }
  if (t === 'array') {
    const item = sampleFromSchema(s.items, depth + 1);
    return item === null ? [] : [item];
  }
  if (t === 'integer' || t === 'number') return 0;
  if (t === 'boolean') return true;
  const byFormat: Record<string, string> = { 'date-time': '2026-01-01T12:00:00Z', date: '2026-01-01', email: 'usuario@exemplo.com', uuid: '3fa85f64-5717-4562-b3fc-2c963f66afa6', uri: 'https://exemplo.com' };
  return byFormat[s.format ?? ''] ?? 'string';
}

export function formatValue(v: unknown): string {
  if (v === undefined) return '';
  if (typeof v === 'string') return v;
  return JSON.stringify(v);
}

export function prettyJson(text: string): string {
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
