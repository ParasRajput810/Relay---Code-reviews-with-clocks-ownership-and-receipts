import { useEffect, useMemo, useRef, useState } from 'react';
import type { BitbucketMember } from '../lib/types';
import { Avatar } from './Primitives';

/**
 * Type-to-search people picker, the same shape as Bitbucket's own
 * "Add users or groups" dialog.
 *
 * A long checkbox list is fine for eight people and unusable for eighty.
 * Searching is what makes this work at team scale.
 */
export function PeoplePicker({
  people,
  loading,
  error,
  onAdd,
  onSearch,
  busy,
}: {
  people: BitbucketMember[];
  loading: boolean;
  error: string | null;
  onAdd: (accountIds: string[]) => Promise<void> | void;
  /** Called with the search term so the server can query Jira's directory.
   *  Debounced - a request per keystroke would hammer Jira. */
  onSearch?: (term: string) => void;
  busy?: boolean;
}) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<BitbucketMember[]>([]);
  const [highlight, setHighlight] = useState(0);
  const boxRef = useRef<HTMLDivElement>(null);

  const pickedIds = useMemo(() => new Set(picked.map((p) => p.account_id)), [picked]);

  const matches = useMemo(() => {
    const q = query.trim().toLowerCase();
    return people
      .filter((p) => !p.in_relay && !pickedIds.has(p.account_id))
      .filter(
        (p) =>
          !q ||
          p.display_name.toLowerCase().includes(q) ||
          (p.nickname ?? '').toLowerCase().includes(q) ||
          (p.email ?? '').toLowerCase().includes(q),
      )
      .slice(0, 10);
  }, [people, query, pickedIds]);

  useEffect(() => setHighlight(0), [query]);

  // Debounce the server search. Jira's directory is a remote call, so firing
  // one per keystroke would be both slow and rude.
  useEffect(() => {
    if (!onSearch) return;
    const id = setTimeout(() => onSearch(query.trim()), 300);
    return () => clearTimeout(id);
  }, [query, onSearch]);

  // Close on outside click, the way a native combobox behaves.
  useEffect(() => {
    function onClick(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, []);

  const choose = (person: BitbucketMember) => {
    setPicked((prev) => [...prev, person]);
    setQuery('');
    setOpen(false);
  };

  const drop = (id: string) =>
    setPicked((prev) => prev.filter((p) => p.account_id !== id));

  return (
    <div style={{ display: 'grid', gap: 12 }}>
      <div ref={boxRef} style={{ position: 'relative' }}>
        <input
          value={query}
          disabled={!!error}
          placeholder={
            error ? 'Unavailable' : 'Type a name to search Jira and Bitbucket…'
          }
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (!open) return;
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setHighlight((h) => Math.min(h + 1, matches.length - 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setHighlight((h) => Math.max(h - 1, 0));
            } else if (e.key === 'Enter' && matches[highlight]) {
              e.preventDefault();
              choose(matches[highlight]);
            } else if (e.key === 'Escape') {
              setOpen(false);
            }
          }}
          style={{ width: '100%' }}
        />

        {open && matches.length > 0 && (
          <div
            style={{
              position: 'absolute',
              top: 'calc(100% + 4px)',
              left: 0,
              right: 0,
              zIndex: 30,
              background: 'var(--surface)',
              border: '1px solid var(--hairline-strong)',
              borderRadius: 'var(--r-md)',
              overflow: 'hidden',
              boxShadow: '0 18px 40px -20px rgba(0,0,0,0.8)',
            }}
          >
            {matches.map((person, i) => (
              <button
                key={person.account_id}
                onMouseEnter={() => setHighlight(i)}
                onClick={() => choose(person)}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  width: '100%',
                  padding: '10px 12px',
                  textAlign: 'left',
                  background:
                    i === highlight ? 'var(--surface-2)' : 'transparent',
                  borderLeft:
                    i === highlight
                      ? '2px solid var(--brand)'
                      : '2px solid transparent',
                }}
              >
                <Avatar
                  user={{
                    id: person.account_id,
                    display_name: person.display_name,
                    avatar_url: person.avatar_url,
                  }}
                  size={26}
                />
                <span style={{ fontSize: 13, fontWeight: 600 }}>
                  {person.display_name}
                </span>
                {person.nickname && (
                  <span style={{ fontSize: 11, color: 'var(--ink-5)' }}>
                    {person.nickname}
                  </span>
                )}
              </button>
            ))}
          </div>
        )}

        {open && loading && (
          <div
            style={{
              position: 'absolute',
              top: 'calc(100% + 4px)',
              left: 0,
              right: 0,
              zIndex: 30,
              padding: '12px 14px',
              background: 'var(--surface)',
              border: '1px solid var(--hairline-strong)',
              borderRadius: 'var(--r-md)',
              fontSize: 12,
              color: 'var(--ink-4)',
            }}
          >
            Searching…
          </div>
        )}

        {open && query && matches.length === 0 && !loading && (
          <div
            style={{
              position: 'absolute',
              top: 'calc(100% + 4px)',
              left: 0,
              right: 0,
              zIndex: 30,
              padding: '12px 14px',
              background: 'var(--surface)',
              border: '1px solid var(--hairline-strong)',
              borderRadius: 'var(--r-md)',
              fontSize: 12,
              color: 'var(--ink-4)',
            }}
          >
            Nobody matching "{query}". They may already be in Relay, or you can
            add them by hand above.
          </div>
        )}
      </div>

      {picked.length > 0 && (
        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {picked.map((person) => (
            <span
              key={person.account_id}
              className="badge-token silver"
              style={{ gap: 8, paddingLeft: 4 }}
            >
              <Avatar
                user={{
                  id: person.account_id,
                  display_name: person.display_name,
                  avatar_url: person.avatar_url,
                }}
                size={18}
              />
              {person.display_name}
              <button
                onClick={() => drop(person.account_id)}
                style={{ color: 'inherit', opacity: 0.6, fontSize: 14 }}
                aria-label={`Remove ${person.display_name}`}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <button
          className="btn btn-primary"
          disabled={picked.length === 0 || busy}
          onClick={async () => {
            await onAdd(picked.map((p) => p.account_id));
            setPicked([]);
          }}
        >
          {busy
            ? 'Adding…'
            : `Add ${picked.length || ''} ${picked.length === 1 ? 'person' : 'people'}`.trim()}
        </button>
        {picked.length > 0 && (
          <button className="btn btn-quiet" onClick={() => setPicked([])}>
            Clear
          </button>
        )}
      </div>
    </div>
  );
}