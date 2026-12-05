/** Chave do cache de telas guardado no aparelho (ver main.jsx). */
export const CACHE_KEY = 'resultfit-cache'

/** Sair da conta não pode deixar dado de aluno pra trás no aparelho. */
export function clearPersistedCache() {
  try { localStorage.removeItem(CACHE_KEY) } catch {}
}
