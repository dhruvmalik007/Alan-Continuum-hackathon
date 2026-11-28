/**
 * Stable, opaque member reference — byte-identical to the Kotlin template.
 *
 * The Android app derives the ref from `name + birthYear` with Java's 31-based
 * string hash. Keeping the exact algorithm means a patient who installed the
 * previous build keeps the same history, and the two clients can be tested
 * against the same fixture.
 */
const ACCENTS: Record<string, string> = {
  é: 'e',
  è: 'e',
  ê: 'e',
  à: 'a',
  ç: 'c',
  ô: 'o',
  û: 'u',
};

export function normalisePatientName(raw: string): string {
  const lower = raw.trim().toLowerCase();
  let stripped = '';
  for (const char of lower) {
    stripped += ACCENTS[char] ?? char;
  }
  return Array.from(stripped)
    .filter((char) => /[\p{L}\p{N}]/u.test(char))
    .join('');
}

/** Java's `String.hashCode()`: `h = 31 * h + c`, signed 32-bit. */
export function javaStringHash(value: string): number {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = (Math.imul(31, hash) + value.charCodeAt(index)) | 0;
  }
  return hash;
}

export function memberRef(name: string, birthYear: string): string {
  const digest = javaStringHash(normalisePatientName(name) + birthYear.trim());
  return `mem_${(digest >>> 0).toString(16).padStart(8, '0')}`;
}
