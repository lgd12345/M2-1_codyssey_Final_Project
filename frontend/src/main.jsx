import React from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App.jsx'
import { MasterUsage } from './pages/MasterUsage.jsx'
import { createThemeController } from './theme.js'
import './app.css'
import './site.css'

const theme = createThemeController(window)
const master = ['/master', '/master/'].includes(window.location.pathname)
createRoot(document.getElementById('root')).render(master ? <MasterUsage /> : <App theme={theme} />)

if (import.meta.hot) import.meta.hot.dispose(() => theme.destroy())
