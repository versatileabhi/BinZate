import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BrowserEndpointDiscovery } from './discovery';

describe('BrowserEndpointDiscovery', () => {
  let values: Map<string, string>;
  beforeEach(() => {
    values = new Map();
    vi.stubGlobal('localStorage', { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => values.set(key, value), removeItem: (key: string) => values.delete(key) });
  });
  afterEach(() => vi.unstubAllGlobals());

  it('persists and resolves the paired laptop endpoint', () => {
    const discovery = new BrowserEndpointDiscovery();
    discovery.save('http://192.168.1.25:8000/');
    expect(discovery.resolve()).toEqual({ apiBase: 'http://192.168.1.25:8000', source: 'saved' });
    expect(discovery.supportsMdnsEnumeration).toBe(false);
  });
});
