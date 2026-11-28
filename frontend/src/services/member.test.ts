import { describe, expect, it } from 'vitest';

import { javaStringHash, memberRef, normalisePatientName } from './member';

describe('javaStringHash', () => {
  it('matches the Java String.hashCode fixtures', () => {
    expect(javaStringHash('hello')).toBe(99162322);
    expect(javaStringHash('test')).toBe(3556498);
    expect(javaStringHash('jeanne1942')).toBe(2114164101);
  });
});

describe('normalisePatientName', () => {
  it('lowercases, strips accents, punctuation and spaces', () => {
    expect(normalisePatientName('  Anne-Sophie Élise ')).toBe('annesophieelise');
    expect(normalisePatientName('JEANNE')).toBe('jeanne');
  });
});

describe('memberRef', () => {
  it('matches the Kotlin template for the reference patient', () => {
    expect(memberRef('Jeanne', '1942')).toBe('mem_7e039585');
  });

  it('is stable across case, spacing and accents', () => {
    expect(memberRef('  JEANNE ', ' 1942 ')).toBe(memberRef('Jeanne', '1942'));
    expect(memberRef('Élise', '1950')).toBe(memberRef('elise', '1950'));
  });

  it('does not merge two patients with the same name but a different year', () => {
    expect(memberRef('Jeanne', '1942')).not.toBe(memberRef('Jeanne', '1943'));
    expect(memberRef('Marie', '1938')).toBe('mem_c4cee887');
  });
});
