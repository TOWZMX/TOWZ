import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import './index.css'
import App from './App.tsx'
import { iniciarColaOffline } from './services/colaEnvio'
import { hayApi } from './services/api'
import { iniciarPush } from './services/pushNativo'

if (hayApi) { iniciarColaOffline(); iniciarPush() }

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
