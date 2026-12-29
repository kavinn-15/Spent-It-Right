import React, { useEffect, useState } from 'react'
import { api } from './services/api'
import CampaignWorkspace from './pages/CampaignWorkspace'
import CreatorExplorer from './pages/CreatorExplorer'
import CampaignPlan from './pages/CampaignPlan'
import AgentIntelligence from './pages/AgentIntelligence'
import EvaluationDashboard from './pages/EvaluationDashboard'

const NAV = [
  { id: 'workspace', label: 'Campaign Workspace' },
  { id: 'creators', label: 'Creator Explorer' },
  { id: 'plan', label: 'Campaign Plan' },
  { id: 'agents', label: 'Agent Intelligence' },
  { id: 'evaluation', label: 'Evaluation Dashboard' },
]

export default function App() {
  const [page, setPage] = useState('workspace')
  const [plan, setPlan] = useState(null)
  const [backendStatus, setBackendStatus] = useState('waking')

  useEffect(() => {
    api
      .health()
      .then(() => setBackendStatus('ready'))
      .catch(() => setBackendStatus('offline'))
  }, [])

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-slate-50 text-navy-900">
      {/* Left navigation */}
      <aside className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-slate-200 p-4 flex flex-col justify-between">
        <div>
          <div className="mb-6">
            <h1 className="text-lg font-bold text-navy-900">Spend It Right</h1>
            <p className="text-xs text-slate-500">Creator Campaign Copilot</p>
          </div>
          <nav className="flex md:flex-col gap-1 overflow-x-auto">
            {NAV.map((n) => (
              <button
                key={n.id}
                onClick={() => setPage(n.id)}
                className={`text-left px-3 py-2 rounded-lg text-sm font-medium whitespace-nowrap ${
                  page === n.id
                    ? 'bg-blue-50 text-blue-700'
                    : 'text-slate-600 hover:bg-slate-100'
                }`}
              >
                {n.label}
              </button>
            ))}
          </nav>
        </div>
        <div className="hidden md:block pt-4 border-t border-slate-200 text-xs text-slate-500">
          Backend: <span className="font-semibold uppercase">{backendStatus}</span>
        </div>
      </aside>

      {/* Main area */}
      <main className="flex-1 flex flex-col">
        <header className="bg-white border-b border-slate-200 px-6 py-3 flex flex-wrap gap-2 items-center justify-between text-xs">
          <div className="flex items-center gap-3">
            <span className="px-2.5 py-1 rounded bg-blue-50 text-blue-700 font-semibold">
              Simulated Today: 2019-08-01
            </span>
            <span className="text-slate-500">
              All sponsorship prices are SIMULATED · Historical YouNiverse data
            </span>
          </div>
          {backendStatus === 'waking' && (
            <span className="text-amber-700 font-medium">Backend waking up...</span>
          )}
        </header>

        <div className="p-6 flex-1">
          {page === 'workspace' && (
            <CampaignWorkspace plan={plan} setPlan={setPlan} onNavigate={setPage} />
          )}
          {page === 'creators' && <CreatorExplorer plan={plan} setPlan={setPlan} />}
          {page === 'plan' && <CampaignPlan plan={plan} setPlan={setPlan} />}
          {page === 'agents' && <AgentIntelligence plan={plan} />}
          {page === 'evaluation' && <EvaluationDashboard />}
        </div>
      </main>
    </div>
  )
}
