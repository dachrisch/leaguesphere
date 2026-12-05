import { Fragment } from 'react';

// A deliberately small, safe subset: bold, italic and inline code. Model text
// is untrusted, so it becomes React text nodes and elements only — never HTML,
// images or links. Links still come exclusively from the app API.
const MARKERS = [
  { token: '**', tag: 'strong' },
  { token: '*', tag: 'em' },
  { token: '_', tag: 'em' },
  { token: '`', tag: 'code' },
];

function nextFree(text, char, from) {
  for (let index = from; index < text.length; index += 1) {
    if (text[index] !== char) continue;
    // A star that is part of ** (or an underscore of __) is not an italic
    // delimiter, and a doubled backtick is not inline code.
    if (text[index - 1] === char || text[index + 1] === char) continue;
    return index;
  }
  return -1;
}

function findNext(text, from) {
  const candidates = [];
  MARKERS.forEach(({ token, tag }) => {
    const start =
      token === '**' ? text.indexOf('**', from) : nextFree(text, token, from);
    if (start < 0) return;
    const contentStart = start + token.length;
    const end =
      token === '**'
        ? text.indexOf('**', contentStart)
        : nextFree(text, token, contentStart);
    if (end < 0 || end <= contentStart) return;
    candidates.push({
      start,
      contentStart,
      contentEnd: end,
      end: end + token.length,
      tag,
    });
  });
  candidates.sort((a, b) => a.start - b.start);
  return candidates[0] || null;
}

export function MarkdownBlock({ text }) {
  const value = typeof text === 'string' ? text : '';
  const lines = value.split('\n');
  return lines.map((line, index) => {
    const heading = line.match(/^#{1,3}\s+(.*)$/);
    const content = heading ? heading[1] : line;
    return (
      <span key={index}>
        {heading ? (
          <strong className="ls-chat-md-heading">
            <MarkdownText text={content} />
          </strong>
        ) : (
          <MarkdownText text={content} />
        )}
        {index < lines.length - 1 ? '\n' : ''}
      </span>
    );
  });
}

export function MarkdownText({ text }) {
  const value = typeof text === 'string' ? text : '';
  const nodes = [];
  let cursor = 0;
  let match = findNext(value, cursor);
  while (match) {
    if (match.start > cursor) nodes.push(value.slice(cursor, match.start));
    const Tag = match.tag;
    nodes.push(
      <Tag key={`${match.start}-${match.tag}`}>
        {value.slice(match.contentStart, match.contentEnd)}
      </Tag>,
    );
    cursor = match.end;
    match = findNext(value, cursor);
  }
  if (cursor < value.length) nodes.push(value.slice(cursor));
  return <Fragment>{nodes}</Fragment>;
}
