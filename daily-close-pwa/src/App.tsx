import { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Providers } from '@/components/providers';
import { DailyCloseApp } from '@/components/daily-close-app';
import { PublicStatement } from '@/components/views/public-statement';

type PublicRoute = {
  retailerId: string;
  signature: string;
};

function parsePublicRoute(): PublicRoute | null {
  if (typeof window === 'undefined') return null;

  const rawHash = window.location.hash || '';
  if (rawHash.startsWith('#/shop/')) {
    const hashBody = rawHash.slice('#/shop/'.length);
    const [pathPart, queryPart = ''] = hashBody.split('?');
    const retailerId = decodeURIComponent(pathPart.replace(/^\/+|\/+$/g, '').split('/')[0] ?? '');
    if (retailerId) {
      const hashParams = new URLSearchParams(queryPart);
      const searchParams = new URLSearchParams(window.location.search);
      const signature = (hashParams.get('sig') ?? searchParams.get('sig') ?? '').trim();
      return { retailerId, signature };
    }
  }

  const pathname = window.location.pathname || '';
  const pathMatch = pathname.match(/^(?:\/app)?\/shop\/([^/?#]+)/);
  if (pathMatch && pathMatch[1]) {
    const retailerId = decodeURIComponent(pathMatch[1]);
    const searchParams = new URLSearchParams(window.location.search);
    const signature = (searchParams.get('sig') ?? '').trim();
    return { retailerId, signature };
  }

  return null;
}

export function App() {
  const [publicRoute, setPublicRoute] = useState<PublicRoute | null>(() => parsePublicRoute());
  const [swUpdateWaiting, setSwUpdateWaiting] = useState(false);

  useEffect(() => {
    const syncRoute = () => setPublicRoute(parsePublicRoute());
    const onSwUpdate = () => setSwUpdateWaiting(true);
    window.addEventListener('hashchange', syncRoute);
    window.addEventListener('popstate', syncRoute);
    window.addEventListener('dc:sw-update', onSwUpdate);
    return () => {
      window.removeEventListener('hashchange', syncRoute);
      window.removeEventListener('popstate', syncRoute);
      window.removeEventListener('dc:sw-update', onSwUpdate);
    };
  }, []);

  const applySwUpdate = () => {
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.getRegistration().then((reg) => {
        if (reg?.waiting) {
          reg.waiting.postMessage('SKIP_WAITING');
        }
        window.location.reload();
      }).catch(() => window.location.reload());
      return;
    }
    window.location.reload();
  };

  return (
    <Providers>
      {swUpdateWaiting && (
        <div className="sw-update-toast" role="status">
          <span>New version of DailyClose is ready</span>
          <button type="button" onClick={applySwUpdate}>
            <RefreshCw className="size-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>
      )}
      {publicRoute ? (
        <PublicStatement retailerId={publicRoute.retailerId} signature={publicRoute.signature} />
      ) : (
        <DailyCloseApp />
      )}
    </Providers>
  );
}
