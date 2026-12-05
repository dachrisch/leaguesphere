/**
 * Search Engine Utility
 *
 * Provides functionality for parsing search queries with "dork" syntax
 * and matching gameday objects against them.
 */

import type { GamedayListEntry } from '../types';

interface SearchFilters {
  [key: string]: string;
}

interface ParsedQuery {
  text: string;
  filters: SearchFilters;
}

/**
 * Parses a raw search string into text content and specific filters.
 * Example: "final season:2026" -> { text: "final", filters: { season: "2026" } }
 */
export function parseSearchQuery(query: string): ParsedQuery {
  const filters: SearchFilters = {};
  const textParts: string[] = [];

  // Regex to match key:value pairs, supporting quotes
  const regex = /(\w+):(?:"([^"]+)"|(\S+))/g;
  
  let match;
  let lastIndex = 0;

  // Extract all filters
  while ((match = regex.exec(query)) !== null) {
    const key = match[1].toLowerCase();
    const value = match[2] || match[3];
    filters[key] = value;

    // Add text before this match
    const preText = query.slice(lastIndex, match.index).trim();
    if (preText) textParts.push(preText);
    
    lastIndex = regex.lastIndex;
  }

  // Add remaining text
  const remaining = query.slice(lastIndex).trim();
  if (remaining) textParts.push(remaining);

  return {
    text: textParts.join(' '),
    filters
  };
}

/**
 * Checks if a gameday matches the given search query.
 */
export function matchGameday(gameday: GamedayListEntry, query: string): boolean {
  if (!query) return true;

  const { text, filters } = parseSearchQuery(query);

  // Check text match (wildcard on name, league, address)
  if (text && !matchesText(gameday, text)) return false;

  // Check specific filters
  for (const [key, value] of Object.entries(filters)) {
    const matcher = FILTER_MATCHERS[key];
    const matchesFilter = matcher ? matcher(gameday, value.toLowerCase()) : false;
    if (!matchesFilter) return false;
  }

  return true;
}

/** Text (non-dork) match against name, league and address. */
function matchesText(gameday: GamedayListEntry, text: string): boolean {
  const lowerText = text.toLowerCase();
  return (
    gameday.name.toLowerCase().includes(lowerText) ||
    (gameday.league_display?.toLowerCase() || '').includes(lowerText) ||
    (gameday.address?.toLowerCase() || '').includes(lowerText)
  );
}

type FilterMatcher = (gameday: GamedayListEntry, lowerValue: string) => boolean;

/**
 * Table-driven per-filter matchers. An unknown key has no matcher and is
 * treated as a non-match (strict), matching the original switch's default.
 */
const FILTER_MATCHERS: Record<string, FilterMatcher> = {
  season: (gameday, lowerValue) =>
    (gameday.season_display?.toLowerCase() || '').includes(lowerValue),
  league: (gameday, lowerValue) =>
    (gameday.league_display?.toLowerCase() || '').includes(lowerValue),
  status: (gameday, lowerValue) => gameday.status.toLowerCase() === lowerValue,
  author: (gameday, lowerValue) =>
    (gameday.author_display?.toLowerCase() || '').includes(lowerValue),
  id: (gameday, lowerValue) => gameday.id.toString() === lowerValue,
};
