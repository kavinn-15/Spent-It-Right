import React, { useEffect, useState } from 'react'
import { api, formatINR } from '../services/api'

export default function CreatorExplorer({ plan, setPlan }) {
  const [creators, setCreators] = useState([])
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [overrideNote, setOverrideNote] = useState(null)

  useEffect(() => {
    let active = true
    setLoading(true)
    api
      .listCreators({ search, category, limit: 60 })
      .then((res) => {
        if (active) setCreators(res.creators || [])
      })
      .catch((err) => {
        if (active) setError(err.message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [search, category])

  async function handleOverride(code, action) {
    if (!plan) return
    setError(null)
    try {
      const res = await api.overrideCreator(plan.id, code, action)
      setPlan(res.plan)
      const delta = res.price_of_your_opinion?.views_delta || 0
      setOverrideNote(
        `Price of Your Opinion (${action} ${code}): predicted views changed by ${delta >= 0 ? '+' : ''}${delta.toLocaleString()}.`
      )
    } catch (err) {
      setError(err.message)
    }
  }

  const inPlanCodes = new Set((plan?.items || []).map((it) => it.creator_code))

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-wrap gap-3 items-center justify-between">
        <h2 className="text-lg font-semibold text-navy-900">Creator Explorer (Codes Only)</h2>
        <div className="flex flex-wrap gap-2">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search code (e.g. C0042)..."
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          />
          <input
            type="text"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            placeholder="Filter category..."
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>
      </div>

      {overrideNote && (
        <div className="p-3 rounded-lg bg-blue-50 border border-blue-200 text-sm text-navy-900">
          {overrideNote}
        </div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-sm text-red-700">
          {error}
        </div>
      )}

      {loading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading anonymised creators...</div>
      ) : creators.length === 0 ? (
        <div className="p-8 text-center text-sm text-slate-500">No creators match your filter.</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {creators.map((c) => {
            const selected = inPlanCodes.has(c.code)
            return (
              <div key={c.code} className="bg-white rounded-xl border border-slate-200 p-4 space-y-2">
                <div className="flex justify-between items-center">
                  <span className="font-bold text-navy-900">{c.code}</span>
                  <span className="text-xs px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                    {c.category}
                  </span>
                </div>
                <div className="text-xs text-slate-600 space-y-1">
                  <div>Past Subs (as of 2019-08-01): {Number(c.subs_as_of).toLocaleString()}</div>
                  <div>
                    Predicted Views: <span className="font-semibold text-navy-900">{Number(c.p50).toLocaleString()}</span>{' '}
                    ({Number(c.p10).toLocaleString()} – {Number(c.p90).toLocaleString()})
                  </div>
                  <div>Predicted Likes: {Number(c.likes).toLocaleString()}</div>
                  <div>SIMULATED Price: <span className="font-semibold">{formatINR(c.sim_price)}</span></div>
                  <div>Reliability: {(Number(c.reliability) * 100).toFixed(0)}% · Trend: {(Number(c.trend) * 100).toFixed(0)}%</div>
                </div>
                {plan && (
                  <div className="pt-2 flex gap-2">
                    <button
                      onClick={() => handleOverride(c.code, 'include')}
                      disabled={selected || plan.status === 'approved'}
                      className="flex-1 px-2 py-1.5 rounded bg-blue-600 text-white text-xs font-medium disabled:opacity-40"
                    >
                      {selected ? 'In Plan' : 'Include'}
                    </button>
                    <button
                      onClick={() => handleOverride(c.code, 'exclude')}
                      disabled={!selected || plan.status === 'approved'}
                      className="flex-1 px-2 py-1.5 rounded border border-slate-300 text-xs font-medium disabled:opacity-40"
                    >
                      Exclude
                    </button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
