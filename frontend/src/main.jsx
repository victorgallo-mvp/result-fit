import React from 'react'
import ReactDOM from 'react-dom/client'
import { QueryClient, defaultShouldDehydrateQuery } from '@tanstack/react-query'
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client'
import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister'
import { CACHE_KEY } from '@/lib/cache'
import { Toaster } from 'sonner'
import App from './App'
import { registerSW } from 'virtual:pwa-register'
import './index.css'

// PWA: instala o service worker e recarrega sozinho quando sai uma versão nova
registerSW({
  immediate: true,
  onNeedRefresh() { window.location.reload() },
})

const DIA = 1000 * 60 * 60 * 24

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      // o último dado conhecido fica guardado 24h: a tela abre na hora com ele
      // e atualiza por trás, em vez de mostrar esqueleto a cada troca de aba
      gcTime: DIA,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

// Só as telas principais vão pro aparelho. Busca digitada e ficha de aluno ficam
// de fora, senão cada tecla da busca vira uma lista inteira guardada.
const TELAS_GUARDADAS = ['today', 'dashboard', 'frequencia-mes', 'avaliacoes', 'birthdays']
const shouldDehydrateQuery = (query) => {
  if (!defaultShouldDehydrateQuery(query)) return false
  const [nome, , busca] = query.queryKey
  if (nome === 'students') return !busca
  return TELAS_GUARDADAS.includes(nome)
}

// guarda o cache no aparelho, pra abrir o app já com a última lista
const persister = createSyncStoragePersister({
  storage: window.localStorage,
  key: CACHE_KEY,
  throttleTime: 1000,
})

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <PersistQueryClientProvider
      client={queryClient}
      // buster = versão do build: app novo não lê cache no formato antigo
      persistOptions={{ persister, maxAge: DIA, buster: __APP_BUILD__, dehydrateOptions: { shouldDehydrateQuery } }}
    >
      <App />
      <Toaster
        position="top-center"
        toastOptions={{
          style: { background: '#1C2235', color: '#E8EEFF', border: '1px solid #232B3E' },
        }}
      />
    </PersistQueryClientProvider>
  </React.StrictMode>
)
