import { QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, use, useEffect, useState } from 'react';
import { toast } from '../ui/toast';
import { api } from './client';
import type { Box, BoxConfig, ServerState } from './types';

export const queryClient = new QueryClient({
  // Everything is reloaded when the server reports a change.
  defaultOptions: { queries: { staleTime: Infinity, retry: false, placeholderData: (old: unknown) => old } },
});

const STATE = ['state'];
export const useStateQuery = (live: boolean) => useQuery({ queryKey: STATE, queryFn: api.state, refetchInterval: live ? false : 5000 });
export const useEvents = (days: number, cat?: number) => useQuery({ queryKey: ['events', days, cat], queryFn: () => api.events(days, cat) });
export const useMonths = (cat: number) => useQuery({ queryKey: ['months', cat], queryFn: () => api.months(cat) });

/** Listens for changes on the server. Returns whether it can be reached. */
export function useLiveUpdates(): boolean {
  const client = useQueryClient();
  const [live, setLive] = useState(false);
  useEffect(() => {
    let source: EventSource, reload: ReturnType<typeof setTimeout>, again: ReturnType<typeof setTimeout>;
    const listen = () => {
      source = new EventSource('api/stream');
      source.onmessage = () => {
        setLive(true);
        clearTimeout(reload);
        reload = setTimeout(() => client.invalidateQueries(), 120);
      };
      source.onerror = () => {
        setLive(false);
        if (source.readyState === EventSource.CLOSED) again = setTimeout(listen, 3000);
      };
    };
    listen();
    return () => {
      source.close();
      clearTimeout(reload);
      clearTimeout(again);
    };
  }, [client]);
  return live;
}

export const ServerContext = createContext<ServerState | null>(null);
export function useServer(): ServerState {
  const state = use(ServerContext);
  if (!state) throw new Error('used outside of ServerContext');
  return state;
}

/** Sends something to the server, then reloads. Shows errors, and done if it worked. */
export function useSend<T = void>(send: (input: T) => Promise<unknown>, done?: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSuccess: () => done && toast(done),
    onError: (err) => toast(err.message),
    onSettled: () => client.invalidateQueries(),
  });
}

/** Saves box settings one after another, each based on the result of the one before it. */
export function useChangeBox(box: Box) {
  const client = useQueryClient();
  const { mutateAsync } = useMutation({
    scope: { id: 'box settings' },
    mutationFn: (change: (config: BoxConfig) => Partial<BoxConfig & { name: string }>) => {
      const now = client.getQueryData<ServerState>(STATE)?.boxes.find((b) => b.sn === box.sn) ?? box;
      return api.changeBox(box.sn, change(now.config));
    },
    onSuccess: () => toast('Saved.'),
    onError: (err) => toast(err.message),
    onSettled: () => client.invalidateQueries({ queryKey: STATE }),
  });
  return (change: Parameters<typeof mutateAsync>[0]) => mutateAsync(change).catch(() => undefined);
}
