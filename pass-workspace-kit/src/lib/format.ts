const pad = (n: number, w = 2) => String(n).padStart(w, '0');

export { pad };

/** HH:MM:SS */
export const clock = (t: number) => { const d = new Date(t); return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds()); };

/** HH:MM */
export const hm = (t: number) => { const d = new Date(t); return pad(d.getHours()) + ':' + pad(d.getMinutes()); };

/** “12 Dec”, and the year if it is not this one. */
export const day = (at: number, now: number) => {
  const d = new Date(at);
  return d.getDate() + ' ' + d.toLocaleString('en', { month: 'short' }) + (d.getFullYear() === new Date(now).getFullYear() ? '' : ' ' + d.getFullYear());
};

/** “just now”, “5 min ago”, “3 h ago”, “yesterday”, “4 days ago”, “2 weeks ago”. */
export const ago = (at: number, now: number) => {
  const s = Math.max(0, now - at) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400) return Math.floor(s / 3600) + ' h ago';
  if (s < 2 * 86400) return 'yesterday';
  if (s < 7 * 86400) return Math.floor(s / 86400) + ' days ago';
  const w = Math.floor(s / (7 * 86400));
  return w + (w === 1 ? ' week ago' : ' weeks ago');
};

export const plural = (n: number, w: string) => n + ' ' + w + (n === 1 ? '' : 's');
