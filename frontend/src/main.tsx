import {createRoot} from 'react-dom/client'
import {BrowserRouter, Routes, Route, Link} from 'react-router-dom'
import {Shell} from './components/layout/Shell'
import {ErrorBoundary, Card} from './components/ui'
import {CaseProvider} from './context/Cases'
import {Library, Home} from './pages/Library'
import {Settings,Agents} from './pages/Settings'
import {Knowledge} from './pages/Knowledge'
import {Workspace} from './pages/Workspace'
import './styles/app.css'
import './styles/workspace.css'

createRoot(document.getElementById('root')!).render(
  <ErrorBoundary><BrowserRouter><CaseProvider><Routes>
    <Route element={<Shell/>}>
      <Route index element={<Home/>}/>
      <Route path="cases" element={<Library/>}/>
      <Route path="workspace/:id?" element={<Workspace/>}/>
      <Route path="agents" element={<Agents/>}/>
      <Route path="knowledge" element={<Knowledge/>}/>
      <Route path="settings" element={<Settings/>}/>
      <Route path="*" element={<Card className="empty"><h1>Page not found</h1><Link className="link" to="/">Home</Link></Card>}/>
    </Route>
  </Routes></CaseProvider></BrowserRouter></ErrorBoundary>
)
