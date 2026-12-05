function csrfToken() {
  const input = document.querySelector(
    '#help-chat-csrf input[name="csrfmiddlewaretoken"]',
  );
  return input ? input.value : '';
}

async function request(url, { method = 'GET', body } = {}) {
  const headers = { Accept: 'application/json' };
  const init = { method, headers, credentials: 'same-origin' };

  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  if (method !== 'GET') {
    const token = csrfToken();
    if (token) headers['X-CSRFToken'] = token;
  }

  let response;
  try {
    response = await fetch(url, init);
  } catch {
    const error = new Error('network_error');
    error.status = 0;
    throw error;
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const error = new Error((data && data.error) || 'request_failed');
    error.status = response.status;
    error.code = data && data.error ? data.error : 'request_failed';
    throw error;
  }
  return data || {};
}

export function getJson(url) {
  return request(url);
}

export function postJson(url, body = {}) {
  return request(url, { method: 'POST', body });
}
