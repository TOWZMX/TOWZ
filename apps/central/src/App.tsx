import { Routes, Route } from 'react-router'
import Home from './pages/Home'
import PaginaCuenta from './pages/PaginaCuenta'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route path="/restablecer" element={<PaginaCuenta modo="restablecer" app="central" />} />
      <Route path="/confirmar" element={<PaginaCuenta modo="confirmar" app="central" />} />
    </Routes>
  )
}
