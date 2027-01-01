'use strict';

const getCsrfToken = () =>
  document.querySelector('input[name="csrfmiddlewaretoken"]').value;

// Resolves with the JSON of the response. Rejects when the request fails, because
// fetch itself doesn't do that for statuses like 403 and 500.
const request = (url, method = 'GET', data) => {
  const options = { method, headers: { Accept: 'application/json' } };
  if (method !== 'GET') {
    options.headers['Content-Type'] = 'application/json';
    options.headers['X-CSRFToken'] = getCsrfToken();
    options.body = JSON.stringify(data);
  }
  return fetch(url, options).then((response) => {
    if (!response.ok) {
      throw new Error(`${method} ${url}: ${response.status}`);
    }
    return response.json();
  });
};

export default {
  get: (url) => request(url),
  post: (url, data) => request(url, 'POST', data),
  put: (url, data) => request(url, 'PUT', data),
};
