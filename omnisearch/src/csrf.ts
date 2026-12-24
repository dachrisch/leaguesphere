export function readCsrfToken(doc: Document = document): string {
  const input = doc.querySelector<HTMLInputElement>(
    'input[name="csrfmiddlewaretoken"]'
  );
  if (input && input.value) {
    return input.value;
  }
  const match = doc.cookie
    .split(';')
    .map((part) => part.trim())
    .find((part) => part.startsWith('csrftoken='));
  if (!match) {
    return '';
  }
  return match.slice('csrftoken='.length);
}

/** POST items (Abmelden) are CSRF-protected forms, never plain links. */
export function submitPostForm(url: string, doc: Document = document): void {
  const form = doc.createElement('form');
  form.method = 'post';
  form.action = url;
  const token = doc.createElement('input');
  token.type = 'hidden';
  token.name = 'csrfmiddlewaretoken';
  token.value = readCsrfToken(doc);
  form.appendChild(token);
  doc.body.appendChild(form);
  form.submit();
  form.remove();
}
