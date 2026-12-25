import { useEffect, useMemo, useState } from 'react';
import { fetchCharactersAsOf, getCachedCharactersAsOf } from '../services/api';
import { computeChapterDelta } from '../services/codex';
import type { CharacterAsOf, CharacterDelta } from '../types/knowledge';

export function useCodex(
  bookId: string | null,
  activeChapterId: string | null,
  prevChapterId: string | null,
) {
  const initialChars =
    bookId && activeChapterId ? (getCachedCharactersAsOf(bookId, activeChapterId) ?? []) : [];
  const initialPrev =
    bookId && prevChapterId ? getCachedCharactersAsOf(bookId, prevChapterId) : null;

  const [characters, setCharacters] = useState<CharacterAsOf[]>(initialChars);
  const [prevCharacters, setPrevCharacters] = useState<CharacterAsOf[] | null>(initialPrev);
  const [loadedChapterId, setLoadedChapterId] = useState<string | null>(
    initialChars.length > 0 ? activeChapterId : null,
  );
  const [loading, setLoading] = useState(
    Boolean(bookId && activeChapterId && initialChars.length === 0),
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!bookId || !activeChapterId) {
      setCharacters([]);
      setPrevCharacters(null);
      setLoadedChapterId(null);
      setLoading(false);
      return;
    }

    const cachedCurrent = getCachedCharactersAsOf(bookId, activeChapterId);
    const cachedPrev = prevChapterId ? getCachedCharactersAsOf(bookId, prevChapterId) : null;
    if (cachedCurrent && (!prevChapterId || cachedPrev !== null)) {
      setCharacters(cachedCurrent);
      setPrevCharacters(cachedPrev);
      setLoadedChapterId(activeChapterId);
      setLoading(false);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);

    const currentReq = fetchCharactersAsOf(bookId, activeChapterId, controller.signal);
    const prevReq = prevChapterId
      ? fetchCharactersAsOf(bookId, prevChapterId, controller.signal).catch(() => null)
      : Promise.resolve(null);

    Promise.all([currentReq, prevReq])
      .then(([currentList, prevList]) => {
        setCharacters(currentList);
        setPrevCharacters(prevList);
        setLoadedChapterId(activeChapterId);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setError(err instanceof Error ? err.message : 'Unknown error');
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [bookId, activeChapterId, prevChapterId]);

  // Compute delta against loadedChapterId so switching chapters never briefly shows mismatched deltas
  const deltaMap: Record<string, CharacterDelta> = useMemo(
    () => computeChapterDelta(characters, prevCharacters, loadedChapterId),
    [characters, prevCharacters, loadedChapterId],
  );

  const isStale = Boolean(activeChapterId && loadedChapterId !== activeChapterId);

  return { characters, deltaMap, loading, isStale, error };
}
