import React, { useEffect, useState } from 'react'
import { api } from '../services/api'

export default function AgentIntelligence({ plan }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState(null)

  useEffect(() => {
    if (!plan) return
    setLoading(true)
    api
      .getAgents(plan.id)
      .then(setData)
      .finally(() => setLoading(false))
  }, [plan?.id])

  if (!plan) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-600">
        Generate a campaign plan first to inspect agent findings and conflict verdicts.
      </div>
    )
  }

  async function handleAsk(e) {
    e.preventDefault()
    if (!question.trim()) return
    const res = await api.sendMessage(plan.id, question)
    setAnswer(res.reply)
    setQuestion('')
  }

  const findings = data?.findings || []
  const byAgent = {
    trend_scout: findings.filter((f) => f.agent === 'trend_scout').slice(0, 8),
    influencer_intel: findings.filter((f) => f.agent === 'influencer_intel').slice(0, 8),
    campaign_auditor: findings.filter((f) => f.agent === 'campaign_auditor').slice(0, 8),
  }

  return (
    <div className="space-y-6">
      <div className="bg-white rounded-xl border border-slate-200 p-5">
        <h2 className="text-lg font-semibold text-navy-900 mb-2">Agent Intelligence & Ask Why</h2>
        <form onSubmit={handleAsk} className="flex gap-2">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder='Ask e.g. "Why not C0042?"'
            className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button type="submit" className="px-4 py-2 rounded-lg bg-blue-600 text-white text-sm font-medium">
            Ask Why
          </button>
        </form>
        {answer && (
          <div className="mt-3 p-3 rounded-lg bg-blue-50 border border-blue-200 text-sm text-navy-900">
            {answer}
          </div>
        )}
      </div>

      {loading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading agent verdicts...</div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {[
            ['Trend Scout (Historical)', byAgent.trend_scout],
            ['Influencer Intel (LightGBM)', byAgent.influencer_intel],
            ['Campaign Auditor (Rules & Trust)', byAgent.campaign_auditor],
          ].map(([title, list]) => (
            <div key={title} className="bg-white rounded-xl border border-slate-200 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-navy-900">{title}</h3>
              {list.length === 0 ? (
                <p className="text-xs text-slate-500">No findings recorded.</p>
              ) : (
                list.map((f) => (
                  <div key={f.id} className="p-3 rounded-lg bg-slate-50 border border-slate-200 text-xs space-y-1">
                    <div className="flex justify-between font-semibold">
                      <span>{f.creator_code || 'Campaign-wide'}</span>
                      <span className="uppercase text-blue-700">
                        {f.verdict} ({f.severity})
                      </span>
                    </div>
                    <p className="text-slate-700">{f.message}</p>
                    <div className="text-[11px] text-slate-500">As of {f.as_of_date}</div>
                  </div>
                ))
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
