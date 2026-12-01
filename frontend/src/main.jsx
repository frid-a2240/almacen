import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './theme/fonts.css'
import { ThemeModeProvider } from './context/ThemeModeContext.jsx'
import App from './App.jsx'
import { AuthProvider } from './context/AuthContext.jsx'
import LectorEtiquetaNfc from './components/LectorEtiquetaNfc.jsx'
import ActualizacionDialog from './components/ActualizacionDialog.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ThemeModeProvider>
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <AuthProvider>
          <App />
          {/* Fuera de App: se ven aunque no haya sesión iniciada */}
          <LectorEtiquetaNfc />
          <ActualizacionDialog />
        </AuthProvider>
      </BrowserRouter>
    </ThemeModeProvider>
  </StrictMode>,
)
