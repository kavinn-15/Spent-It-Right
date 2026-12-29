import React, { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../services/api'

export default function EvaluationDashboard() {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    api
      .getEvaluation()
      .then(setData)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false))
  }, [])

  if (loading) return <div className="p-8 text-center text-sm text-slate-500">Loading evaluation metrics...</div>
  if (error) return <div className="p-4 rounded-lg bg-red-50 text-sm text-red-700">{error}</div>
  if (!data || data.status !== 'ready') {
    return (
      <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-600">
        Evaluation results: not yet run.
      </div>
    )
  }

  const m = data.metrics
  const lgb = m.lightgbm_test || {}
  const base = m.baseline_recent_average || {}
  const bySize = Object.entries(m.by_creator_size || {}).map(([name, val]) => ({
    name,
    coverage: Number((val.coverage_80 * 100).toFixed(1)),
    log_mae: val.log_mae,
  }))

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">LightGBM Test MAE (views)</div>
          <div className="text-xl font-bold text-navy-900 mt-1">{Number(lgb.mae || 0).toLocaleString()}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">LightGBM Log MAE</div>
          <div className="text-xl font-bold text-navy-900 mt-1">{lgb.log_mae}</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Measured 80% Coverage</div>
          <div className="text-xl font-bold text-blue-700 mt-1">{(Number(lgb.coverage_80 || 0) * 100).toFixed(1)}%</div>
        </div>
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <div className="text-xs text-slate-500">Mean 80% Interval Width</div>
          <div className="text-xl font-bold text-navy-900 mt-1">{Number(lgb.mean_width || 0).toLocaleString()}</div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h3 className="text-sm font-semibold text-navy-900 mb-3">Test Comparison vs Baselines</h3>
          <table className="w-full text-xs text-left">
            <thead>
              <tr className="border-b border-slate-200 text-slate-500">
                <th className="py-2">Method</th>
                <th>MAE (views)</th>
                <th>RMSE</th>
                <th>Log MAE</th>
                <th>80% Coverage</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-slate-100 font-semibold">
                <td className="py-2">Our LightGBM (Conformal)</td>
                <td>{Number(lgb.mae || 0).toLocaleString()}</td>
                <td>{Number(lgb.rmse || 0).toLocaleString()}</td>
                <td>{lgb.log_mae}</td>
                <td>{(Number(lgb.coverage_80 || 0) * 100).toFixed(1)}%</td>
              </tr>
              <tr className="border-b border-slate-100">
                <td className="py-2">Creator Recent Average</td>
                <td>{Number(base.mae || 0).toLocaleString()}</td>
                <td>{Number(base.rmse || 0).toLocaleString()}</td>
                <td>{base.log_mae}</td>
                <td>n/a</td>
              </tr>
              <tr>
                <td className="py-2">Gemini Guess (200 sample)</td>
                <td colSpan={4} className="text-slate-500">{m.baseline_gemini_200?.status || 'not yet run'}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5">
          <h3 className="text-sm font-semibold text-navy-900 mb-3">80% Coverage by Creator Size (%)</h3>
          <div className="h-48">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bySize}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} />
                <Tooltip />
                <Bar dataKey="coverage" fill="#2563eb" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="bg-white rounded-xl border border-slate-200 p-5">
        <h3 className="text-sm font-semibold text-navy-900 mb-2">Known Limitations</h3>
        <ul className="list-disc pl-5 space-y-1 text-xs text-slate-600">
          {data.limitations?.map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ul>
      </div>
    </div>
  )
}
