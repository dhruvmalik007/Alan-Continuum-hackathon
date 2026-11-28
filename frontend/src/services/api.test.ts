import { describe, expect, it, vi } from 'vitest';

vi.mock('./session', () => ({
  getDevToken: vi.fn(async () => null),
  setDevToken: vi.fn(async () => undefined),
}));

import { DEMO_MODE, checkMember, createPairing, friendlyError, ApiError } from './api';
import { memberRef } from './member';

describe('demo mode contract', () => {
  it('is on when no API URL is configured', () => {
    expect(DEMO_MODE).toBe(true);
  });

  it('accepts the member without a server call', async () => {
    await expect(checkMember(memberRef('Jeanne', '1942'))).resolves.toBeUndefined();
  });

  it('returns a deterministic, copyable pairing code', async () => {
    const pairing = await createPairing(memberRef('Jeanne', '1942'), 'Jeanne');

    expect(pairing.code).toBe('ALAN-7E03');
    expect(pairing.deepLink).toBe(
      'https://t.me/alan_continuum_bot?start=ALAN-7E03',
    );
    expect(pairing.detail).toContain('Mode démo');
  });

  it('never hides an ApiError behind a generic message', () => {
    expect(friendlyError(new ApiError(422, 'Document illisible.'))).toBe(
      'Document illisible.',
    );
  });
});
