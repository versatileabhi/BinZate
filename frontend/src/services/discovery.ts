export interface DiscoveryEndpoint {
  apiBase: string;
  source: 'saved' | 'browser-origin';
}

export interface EndpointDiscoveryProvider {
  resolve(): DiscoveryEndpoint | null;
  save(apiBase: string): void;
  supportsMdnsEnumeration: boolean;
}

const endpointKey = 'binzate.laptopEndpoint';

function browserOriginEndpoint(): string | null {
  if (typeof window === 'undefined') return null;
  return `${window.location.protocol}//${window.location.hostname}:8000`;
}

/** Browser fallback deliberately uses a saved endpoint; it cannot enumerate mDNS services. */
export class BrowserEndpointDiscovery implements EndpointDiscoveryProvider {
  supportsMdnsEnumeration = false;

  resolve(): DiscoveryEndpoint | null {
    const saved = typeof localStorage === 'undefined' ? null : localStorage.getItem(endpointKey);
    if (saved) return { apiBase: saved.replace(/\/$/, ''), source: 'saved' };
    const current = browserOriginEndpoint();
    return current ? { apiBase: current, source: 'browser-origin' } : null;
  }

  save(apiBase: string): void {
    if (typeof localStorage !== 'undefined') localStorage.setItem(endpointKey, apiBase.replace(/\/$/, ''));
  }

  currentOrigin(): string | null { return browserOriginEndpoint(); }
}

export const endpointDiscovery: EndpointDiscoveryProvider & { currentOrigin?: () => string | null } = new BrowserEndpointDiscovery();

