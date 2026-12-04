import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/roboto'
import '@fontsource-variable/roboto/wght-italic.css'
import '@fontsource-variable/roboto-condensed'
import '@fontsource-variable/roboto-slab'
import './index.css'
import App from './App.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
