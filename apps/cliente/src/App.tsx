import { Routes, Route } from 'react-router'
import Home from './pages/Home'
import RastreoPublico from './pages/Rastreo'

export default function App() {
  return (
    <Routes>
      <Route path="/rastreo/:token" element={<RastreoPublico />} />
      {/* "/confirmar?token=" (enlace del correo) lo atiende Home; cualquier otra dirección vuelve al inicio */}
      <Route path="*" element={<Home />} />
    </Routes>
  )
}
