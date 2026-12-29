import React, { useState } from 'react'
import { api, formatINR } from '../services/api'

const EXAMPLE_PROMPT =
  'I have ₹10 lakh to promote a skincare brand targeting young adults. Build a campaign using suitable creators while minimizing financial risk.'

export default function CampaignWorkspace({ plan, setPlan, onNavigate }) {
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [clarification, setClarification] = useState(null)
  const [versions, setVersions] = useState([])

  async function handleSend(textToSend) {
    const msg = (textToSend ?? input).trim()
    if (!msg) return
    setLoading(true)
    setError(null)
    try {
      if (!plan) {
        const res = await api.createCampaign(msg)
        if (res.needs_clarification) {
          setClarification(res)
        } else {
          setClarification(null)
          setPlan(res.plan)
          const vers = await api.getPlanVersions(res.plan.id)
          setVersions(vers)
        }
      } else {
        const res = await api.sendMessage(plan.id, msg)
        setPlan(res.plan)
        const vers = await api.getPlanVersions(res.plan.id)
        setVersions(vers)
      }
      setInput('')
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function handleStrategyChoice(strategy) {
    if (!clarification) return
    setLoading(true)
    setError(null)
    try {
      const res = await api.createCampaign(clarification.brief.objective || EXAMPLE_PROMPT, strategy)
      setClarification(null)
      if (res.plan) {
        setPlan(res.plan)
        setVersions(await api.getPlanVersions(res.plan.id))
      }
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      {/* Chat panel */}
      <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 flex flex-col min-h-[520px]">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-navy-900">Campaign Workspace</h2>
          {!plan && (
            <button
              onClick={() => handleSend(EXAMPLE_PROMPT)}
              disabled={loading}
              className="text-xs px-3 py-1.5 rounded-lg bg-blue-50 text-blue-700 hover:bg-blue-100 font-medium"
            >
              Use Example Request
            </button>
          )}
        </div>

        <div className="flex-1 overflow-y-auto space-y-3 mb-4 max-h-[380px]">
          {!plan && !clarification && (
            <div className="p-4 rounded-lg bg-slate-50 border border-slate-200 text-sm text-slate-600">
              Describe your campaign goal, budget (e.g. ₹10 lakh), audience, and any limits in plain language.
            </div>
          )}

          {clarification && (
            <div className="p-4 rounded-lg bg-blue-50 border border-blue-200 space-y-3">
              <p className="text-sm font-medium text-navy-900">{clarification.question}</p>
              <div className="flex flex-wrap gap-2">
                {['Safer', 'Balanced', 'Higher Upside'].map((s) => (
                  <button
                    key={s}
                    onClick={() => handleStrategyChoice(s)}
                    className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {plan?.messages?.map((m) => (
            <div
              key={m.id}
              className={`p-3 rounded-lg text-sm ${
                m.role === 'user'
                  ? 'bg-blue-600 text-white ml-12'
                  : 'bg-slate-100 text-navy-900 mr-12'
              }`}
            >
              <div className="text-[11px] opacity-75 mb-1 uppercase">{m.role}</div>
              <div>{m.text}</div>
            </div>
          ))}
        </div>

        {error && (
          <div className="mb-3 p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">
            Error: {error}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault()
            handleSend()
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              plan
                ? 'Revise plan: e.g. "Cut to ₹6,00,000" or "Why not C0042?"'
                : 'e.g. I have ₹10 lakh to promote a skincare brand...'
            }
            className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            type="submit"
            disabled={loading}
            className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium hover:bg-blue-700 disabled:opacity-50"
          >
            {loading ? 'Working...' : 'Send'}
          </button>
        </form>
      </div>

      {/* Live brief + summary + versions */}
      <div className="space-y-4">
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h3 className="text-sm font-semibold text-navy-900 mb-3">Live Brief & Assumptions</h3>
          {plan ? (
            <div className="space-y-2 text-sm">
              <div className="flex justify-between">
                <span className="text-slate-500">Status</span>
                <span className="font-medium uppercase text-blue-700">{plan.status} (v{plan.version})</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Budget</span>
                <span className="font-semibold">{formatINR(plan.budget)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Strategy</span>
                <span className="font-medium">{plan.scenario}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Predicted Views (SIMULATED)</span>
                <span className="font-semibold">
                  {Number(plan.totals?.total_expected_views || 0).toLocaleString()}
                </span>
              </div>
              <div className="pt-2 flex flex-wrap gap-1.5">
                <span className="px-2 py-0.5 rounded bg-slate-100 text-xs">15% Reserve</span>
                <span className="px-2 py-0.5 rounded bg-slate-100 text-xs">30% Max/Creator</span>
                <span className="px-2 py-0.5 rounded bg-slate-100 text-xs">Prices: SIMULATED</span>
              </div>
              <button
                onClick={() => onNavigate('plan')}
                className="w-full mt-3 px-3 py-2 rounded-lg bg-blue-600 text-white text-xs font-medium hover:bg-blue-700"
              >
                Open Full Campaign Plan
              </button>
            </div>
          ) : (
            <p className="text-xs text-slate-500">No active plan yet. Submit a goal to generate v1.</p>
          )}
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h3 className="text-sm font-semibold text-navy-900 mb-2">Version History</h3>
          {versions.length === 0 ? (
            <p className="text-xs text-slate-500">Versions appear here as you revise.</p>
          ) : (
            <ul className="space-y-2 text-xs">
              {versions.map((v) => (
                <li key={v.id} className="flex justify-between items-center p-2 rounded bg-slate-50">
                  <span>
                    v{v.version} · {v.scenario} ({v.status})
                  </span>
                  <button
                    onClick={async () => setPlan(await api.getPlan(v.id))}
                    className="text-blue-600 hover:underline font-medium"
                  >
                    Load
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  )
}
