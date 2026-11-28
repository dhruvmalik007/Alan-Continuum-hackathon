import { describe, expect, it } from 'vitest';

import { memberRef } from './member';
import { demoPairingCode, telegramDeepLink } from './pairing';

describe('demoPairingCode', () => {
  it('is deterministic from the member reference', () => {
    expect(demoPairingCode(memberRef('Jeanne', '1942'))).toBe('ALAN-7E03');
    expect(demoPairingCode(memberRef('Jeanne', '1942'))).toBe(
      demoPairingCode(memberRef('Jeanne', '1942')),
    );
  });

  it('differs for a different member', () => {
    expect(demoPairingCode(memberRef('Marie', '1938'))).not.toBe(
      demoPairingCode(memberRef('Jeanne', '1942')),
    );
  });
});

describe('telegramDeepLink', () => {
  it('builds a start link with the code encoded', () => {
    expect(telegramDeepLink('ALAN-7E03', 'alf_test_bot')).toBe(
      'https://t.me/alf_test_bot?start=ALAN-7E03',
    );
    expect(telegramDeepLink('A B', 'alf_test_bot')).toBe(
      'https://t.me/alf_test_bot?start=A%20B',
    );
  });
});
