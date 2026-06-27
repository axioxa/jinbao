import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Activity,
  BarChart3,
  BrainCircuit,
  CheckCircle2,
  Gauge,
  Loader2,
  Play,
  RefreshCw,
  ShieldAlert,
  Target,
} from 'lucide-react'
import { useState } from 'react'
import { createResearchBrief, getResearchOverview, runResearchBacktest } from '../lib/api'

const STRATEGIES = [
  { value: 'ma_cross', label: '均线交叉' },
  { value: 'macd_trend', label: 'MACD 趋势' },
  { value: 'rsi_reversion', label: 'RSI 回归' },
  { value: 'boll_breakout', label: '布林突破' },
]

function formatPercent(value) {
  if (!Number.isFinite(Number(value))) return '暂无'
  return `${Number(value) >= 0 ? '+' : ''}${Number(value).toFixed(2)}%`
}

function formatNumber(value, digits = 2) {
  if (!Number.isFinite(Number(value))) return '暂无'
  return Number(value).toFixed(digits)
}

function toneClass(tone) {
  if (tone === 'positive') return 'border-red-400/30 bg-red-500/10 text-red-100'
  if (tone === 'negative') return 'border-emerald-400/30 bg-emerald-500/10 text-emerald-100'
  if (tone === 'warning') return 'border-amber-300/30 bg-amber-400/10 text-amber-100'
  return 'border-slate-500/20 bg-slate-700/25 text-slate-100'
}

function MetricTile({ icon: Icon, label, value }) {
  return (
    <div className="rounded-lg border border-slate-600/25 bg-slate-900/45 p-4">
      <Icon className="mb-3 text-amber-300" size={19} />
      <p className="m-0 text-xs font-bold uppercase tracking-wide text-slate-400">{label}</p>
      <strong className="mt-1 block text-xl leading-normal text-slate-50">{value}</strong>
    </div>
  )
}

function CapabilityStrip({ capabilities }) {
  const items = capabilities?.items || []
  return (
    <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {items.map((item) => (
        <div
          className="flex min-h-16 items-center justify-between gap-3 rounded-lg border border-slate-600/20 bg-slate-900/35 px-4 py-3"
          key={item.key}
        >
          <span>
            <strong className="block text-sm text-slate-100">{item.label}</strong>
            <small className="block leading-normal text-slate-400">{item.detail}</small>
          </span>
          <span className={item.available ? 'text-emerald-300' : 'text-slate-500'}>
            <CheckCircle2 size={18} />
          </span>
        </div>
      ))}
    </div>
  )
}

function SignalRow({ item, onPickStock }) {
  const firstSignal = item.signals?.[0]
  return (
    <article className="grid gap-4 border-t border-slate-700/60 py-4 lg:grid-cols-[1.1fr_0.8fr_1.3fr_auto] lg:items-center">
      <div>
        <button
          className="text-left text-lg font-bold leading-normal text-slate-50 hover:text-amber-200"
          onClick={() => onPickStock?.(item.symbol)}
          type="button"
        >
          {item.name} <span className="text-sm font-semibold text-slate-400">{item.symbol}</span>
        </button>
        <p className="m-0 mt-1 text-sm text-slate-400">
          {formatNumber(item.price, 2)} · {formatPercent(item.change_percent)} · {item.source}
        </p>
      </div>
      <div>
        <div className="flex items-center gap-3">
          <strong className="text-2xl leading-normal text-amber-100">{formatNumber(item.score, 1)}</strong>
          <span className="text-sm text-slate-300">{item.stance}</span>
        </div>
        <div className="mt-2 h-2 overflow-hidden rounded-lg bg-slate-800">
          <div className="h-full bg-amber-300" style={{ width: `${Math.max(0, Math.min(100, item.score || 0))}%` }} />
        </div>
      </div>
      <div className={`rounded-lg border px-3 py-2 text-sm leading-normal ${toneClass(firstSignal?.tone)}`}>
        <strong className="block">{firstSignal?.title || '信号中性'}</strong>
        <span>{firstSignal?.detail || '等待更多数据确认。'}</span>
      </div>
      <div className="text-sm text-slate-400">
        <span className="block">支撑 {formatNumber(item.levels?.support_20, 2)}</span>
        <span className="block">压力 {formatNumber(item.levels?.resistance_20, 2)}</span>
      </div>
    </article>
  )
}

function BacktestPanel({ currentSymbol, userId }) {
  const [strategyType, setStrategyType] = useState('ma_cross')
  const mutation = useMutation({
    mutationFn: runResearchBacktest,
  })

  function runBacktest() {
    mutation.mutate({
      user_id: userId,
      symbol: currentSymbol,
      period: 'day',
      strategy: { type: strategyType },
    })
  }

  const result = mutation.data
  const metrics = result?.metrics || {}
  const curve = result?.equity_curve || []
  const minEquity = Math.min(...curve.map((item) => item.equity || 0))
  const maxEquity = Math.max(...curve.map((item) => item.equity || 0))

  return (
    <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="section-kicker">Backtest</p>
          <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">策略验证</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            className="min-h-10 rounded-lg border border-slate-600/40 bg-slate-950/70 px-3 text-sm text-slate-100"
            onChange={(event) => setStrategyType(event.target.value)}
            value={strategyType}
          >
            {STRATEGIES.map((strategy) => (
              <option key={strategy.value} value={strategy.value}>
                {strategy.label}
              </option>
            ))}
          </select>
          <button
            className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
            disabled={mutation.isPending}
            onClick={runBacktest}
            type="button"
          >
            {mutation.isPending ? <Loader2 className="spin" size={16} /> : <Play size={16} />}
            运行
          </button>
        </div>
      </div>

      {!result && <p className="m-0 text-sm leading-normal text-slate-400">选择策略后运行当前股票 {currentSymbol} 的日线回测。</p>}
      {result && !result.ok && (
        <p className="m-0 flex items-center gap-2 text-sm text-amber-200">
          <ShieldAlert size={16} />
          {result.message}
        </p>
      )}
      {result?.ok && (
        <div className="grid gap-4 xl:grid-cols-[1fr_1.1fr]">
          <div className="grid grid-cols-2 gap-3">
            <MetricTile icon={Gauge} label="总收益" value={formatPercent(metrics.total_return)} />
            <MetricTile icon={ShieldAlert} label="最大回撤" value={formatPercent(metrics.max_drawdown)} />
            <MetricTile icon={Activity} label="Sharpe" value={formatNumber(metrics.sharpe, 2)} />
            <MetricTile icon={Target} label="当前信号" value={metrics.last_signal || '暂无'} />
          </div>
          <div className="min-h-48 border-t border-slate-700/60 pt-4 xl:border-l xl:border-t-0 xl:pl-4 xl:pt-0">
            <p className="m-0 mb-3 text-sm text-slate-400">{result.strategy?.rule}</p>
            <div className="flex h-40 items-end gap-1">
              {curve.slice(-54).map((point, index) => {
                const height =
                  maxEquity > minEquity ? ((point.equity - minEquity) / (maxEquity - minEquity)) * 76 + 18 : 48
                return (
                  <span
                    className={point.position ? 'bg-amber-300/80' : 'bg-slate-600/70'}
                    key={`${point.time}-${index}`}
                    style={{ height: `${height}%`, width: '100%' }}
                    title={`${point.time}: ${point.equity}`}
                  />
                )
              })}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

export default function ResearchDashboard({ currentSymbol, onPickStock, userId }) {
  const [briefOverride, setBriefOverride] = useState(null)
  const overviewQuery = useQuery({
    queryKey: ['research-overview', userId],
    queryFn: () => getResearchOverview({ userId }),
    refetchInterval: 120000,
  })
  const briefMutation = useMutation({
    mutationFn: createResearchBrief,
    onSuccess: (data) => setBriefOverride(data.brief),
  })

  const overview = overviewQuery.data
  const signals = overview?.signals || []
  const brief = briefOverride || overview?.brief
  const topSignal = signals[0]
  const weakCount = brief?.stats?.weak_count ?? 0
  const strongCount = brief?.stats?.strong_count ?? 0
  const taskCount = overview?.hermes_tasks?.length || 0
  const sortedSignals = signals.slice().sort((a, b) => (b.score || 0) - (a.score || 0))

  if (overviewQuery.isLoading) {
    return (
      <section className="grid min-h-96 place-items-center text-slate-300">
        <span className="inline-flex items-center gap-2">
          <Loader2 className="spin" size={18} />
          正在生成研究台
        </span>
      </section>
    )
  }

  if (overviewQuery.isError) {
    return (
      <section className="rounded-lg border border-amber-300/25 bg-amber-400/10 p-5 text-amber-100">
        研究服务暂时不可用：{overviewQuery.error?.message || '未知错误'}
      </section>
    )
  }

  return (
    <div className="flex flex-col gap-5">
      <section className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <MetricTile icon={BrainCircuit} label="平均技术分" value={formatNumber(brief?.stats?.average_score, 1)} />
        <MetricTile icon={BarChart3} label="强势观察" value={`${strongCount} 只`} />
        <MetricTile icon={ShieldAlert} label="弱势回避" value={`${weakCount} 只`} />
        <MetricTile icon={Activity} label="Hermes 任务" value={`${taskCount} 个`} />
      </section>

      <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="section-kicker">AI Brief</p>
            <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">{brief?.title || '技术研究简报'}</h2>
          </div>
          <button
            className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
            disabled={briefMutation.isPending}
            onClick={() => briefMutation.mutate({ user_id: userId, mode: 'daily' })}
            type="button"
          >
            {briefMutation.isPending ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
            生成简报
          </button>
        </div>
        <p className="m-0 text-sm leading-normal text-slate-300">{brief?.summary}</p>
        <div className="mt-4 grid gap-3 lg:grid-cols-2">
          {(brief?.highlights || []).slice(0, 4).map((item) => (
            <div className="border-t border-slate-700/60 pt-3" key={`${item.symbol}-${item.score}`}>
              <strong className="block text-slate-100">
                {item.name} <span className="text-slate-400">{item.symbol}</span>
              </strong>
              <span className="text-sm leading-normal text-slate-400">{item.reason}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5">
        <div className="mb-1 flex items-center justify-between gap-3">
          <div>
            <p className="section-kicker">Signals</p>
            <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">自选股技术排序</h2>
          </div>
          {topSignal && <span className="text-sm text-slate-400">最高分：{topSignal.name}</span>}
        </div>
        {sortedSignals.map((item) => (
          <SignalRow item={item} key={item.symbol} onPickStock={onPickStock} />
        ))}
      </section>

      <BacktestPanel currentSymbol={currentSymbol} userId={userId} />

      <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5">
        <div className="mb-4">
          <p className="section-kicker">Integrations</p>
          <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">研究工具状态</h2>
        </div>
        <CapabilityStrip capabilities={overview?.capabilities} />
      </section>
    </div>
  )
}
