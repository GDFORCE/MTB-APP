import { useCallback, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { api } from '../api/client';

/**
 * Live unread-message count for the Messages tab badge.
 * Contract: GET /api/messaging/unread-count → { count }.
 * Re-fetches whenever the screen regains focus. Returns null while unknown or
 * on any error (endpoint may not be deployed yet) — callers hide the badge then.
 */
export function useMessageUnread(): number | null {
  const [count, setCount] = useState<number | null>(null);
  useFocusEffect(
    useCallback(() => {
      let active = true;
      api.get('/messaging/unread-count')
        .then(r => { if (active) setCount(typeof r.data?.count === 'number' ? r.data.count : null); })
        .catch(() => { if (active) setCount(null); });
      return () => { active = false; };
    }, []),
  );
  return count;
}
