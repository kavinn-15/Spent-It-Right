import React, { useEffect, useState } from 'react'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { api, formatINR } from '../services/api'

const BUCKET_COLORS = ['#2563eb', '#f59e0b', '#64748b']

export default function CampaignPlan({ plan, setPlan }) {
  const [scenarios, setScenarios] = useState([])
  const [flipCode, setFlipCode] = useState('')
  const [flipResult, setFlipResult] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!plan) return
    api.getScenarios(plan.id).then((res) => setScenarios(res.scenarios || [])).catch(() => {})
    if (!flipCode && plan.items?.length) setFlipCode(plan.items[0].creator_code)
  }, [plan?.id])

  if (!plan) {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-600">
        No plan generated yet. Start in the Campaign Workspace to build a plan.
      </div>
    )
  }

  const totals = plan.totals || {}
  const bucketData = [
    { name: 'Spend Now', value: Number(totals.spend_now || 0) },
    { name: 'Check First', value: Number(totals.check_first || 0) },
    { name: 'Hold Back', value: Number(totals.hold_back || 0) },
  ]
  const interval = totals.approx_interval || [0, 0]

  async function handleApprove() {
    setBusy(true)
    setError(null)
    try {
      setPlan(await api.approvePlan(plan.id))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleCheck(code) {
    setBusy(true)
    setError(null)
    try {
      setPlan(await api.markItemChecked(plan.id, code))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleExport() {
    const data = await api.exportPlan(plan.id)
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `spend-it-right-plan-v${plan.version}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  async function handleFlipPoint() {
    if (!flipCode) return
    try {
      setFlipResult(await api.getFlipPoint(plan.id, flipCode))
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="space-y-6">
      {error && (
        <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs text-red-700">{error}</div>
      )}

      {/* Summary tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Total Budget (v{plan.version})</div>
          <div className="text-xl font-bold text-navy-900 mt-1">{formatINR(plan.budget)}</div>
          <div className="text-xs text-blue-700 mt-1 uppercase font-medium">Status: {plan.status}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Predicted Views (excl. Hold Back)</div>
          <div className="text-xl font-bold text-navy-900 mt-1">
            {Number(totals.total_expected_views || 0).toLocaleString()}
          </div>
          <div className="text-xs text-slate-500 mt-1">
            Approx. 80% interval: {Number(interval[0]).toLocaleString()} – {Number(interval[1]).toLocaleString()}
          </div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Spend Now / Check First</div>
          <div className="text-sm font-semibold text-navy-900 mt-1">
            {formatINR(totals.spend_now)} / {formatINR(totals.check_first)}
          </div>
          <div className="text-xs text-slate-500 mt-1">All prices SIMULATED</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4 flex flex-col justify-between">
          <div>
            <div className="text-xs text-slate-500">Hold Back Reserve</div>
            <div className="text-xl font-bold text-navy-900 mt-1">{formatINR(totals.hold_back)}</div>
          </div>
          <div className="flex gap-2 mt-2">
            <button
              onClick={handleApprove}
              disabled={busy || plan.status === 'approved'}
              className="flex-1 px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium disabled:opacity-40"
            >
              {plan.status === 'approved' ? 'Approved (Locked)' : 'Approve Plan'}
            </button>
            <button
              onClick={handleExport}
              className="px-3 py-1.5 rounded-lg border border-slate-300 text-xs font-medium"
            >
              Export
            </button>
          </div>
        </div>
      </div>

      {/* Buckets + Donut */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h3 className="text-sm font-semibold text-navy-900 mb-3">Budget Buckets (Exact Sum)</h3>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={bucketData} dataKey="value" nameKey="name" innerRadius={45} outerRadius={75}>
                  {bucketData.map((_, i) => (
                    <Cell key={i} fill={BUCKET_COLORS[i % BUCKET_COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(v) => formatINR(v)} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="space-y-1 text-xs mt-2">
            {bucketData.map((b, i) => (
              <div key={b.name} className="flex justify-between">
                <span className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full" style={{ background: BUCKET_COLORS[i] }} />
                  {b.name}
                </span>
                <span className="font-semibold">{formatINR(b.value)}</span>
              </div>
            ))}
          </div>
        </div>

        {/* Creator Allocation Table */}
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 overflow-x-auto">
          <h3 className="text-sm font-semibold text-navy-900 mb-3">Selected Creators</h3>
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2">Code</th>
                <th>Posts</th>
                <th>SIMULATED Amount</th>
                <th>Predicted Views (80% Interval)</th>
                <th>Bucket / Status</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {plan.items?.map((it) => (
                <tr key={it.creator_code} className="border-b border-slate-100">
                  <td className="py-2 font-semibold">{it.creator_code}</td>
                  <td>{it.posts}</td>
                  <td>{formatINR(it.amount)}</td>
                  <td>
                    {Number(it.p50).toLocaleString()} ({Number(it.p10).toLocaleString()} – {Number(it.p90).toLocaleString()})
                  </td>
                  <td>
                    <span className="px-2 py-0.5 rounded bg-slate-100 font-medium">
                      {it.bucket}{it.check_done ? ' (Checked)' : ''}
                    </span>
                  </td>
                  <td>
                    {it.bucket === 'Check First' && !it.check_done && plan.status !== 'approved' && (
                      <button
                        onClick={() => handleCheck(it.creator_code)}
                        className="text-blue-600 hover:underline font-medium"
                      >
                        Mark Checked
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-[11px] text-slate-500 mt-3">
            Pilot release rule: release Hold Back reserve only if first post reaches predicted median views.
          </p>
        </div>
      </div>

      {/* Scenarios + Flip Point */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h3 className="text-sm font-semibold text-navy-900 mb-3">Strategy Scenarios</h3>
          <div className="space-y-2 text-xs">
            {scenarios.map((s) => (
              <div key={s.strategy} className="flex justify-between p-2.5 rounded bg-slate-50">
                <span className="font-semibold">{s.strategy}</span>
                <span>{s.creator_count} creators · {Number(s.total_expected_views).toLocaleString()} views</span>
                <span>Spend Now {formatINR(s.spend_now)}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-navy-900">Flip Point Sensitivity (F17)</h3>
          <div className="flex gap-2">
            <input
              type="text"
              value={flipCode}
              onChange={(e) => setFlipCode(e.target.value.toUpperCase())}
              placeholder="Creator code e.g. C0042"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <button
              onClick={handleFlipPoint}
              className="px-3 py-1.5 rounded-lg bg-blue-600 text-white text-xs font-medium"
            >
              Check Flip Point
            </button>
          </div>
          {flipResult && (
            <div className="p-3 rounded bg-slate-50 text-xs text-navy-900">
              <strong>{flipResult.creator_code}:</strong> {flipResult.message}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
