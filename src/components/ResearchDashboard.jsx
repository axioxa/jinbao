import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Activity,
  BarChart3,
  BrainCircuit,
  CheckCircle2,
  Cpu,
  Database,
  Eye,
  Gauge,
  Loader2,
  MousePointer2,
  Play,
  RefreshCw,
  ShieldAlert,
  Target,
  TrendingDown,
  TrendingUp,
  Users,
} from 'lucide-react'
import { useRef, useState } from 'react'
import {
  createResearchBrief,
  createResearchIntent,
  getResearchDowTrend,
  getResearchOverview,
  getResearchToolSnapshot,
  runResearchBacktest,
} from '../lib/api'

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

function statusText(ok, fallback = '待检测') {
  if (ok === true) return '已接入'
  if (ok === false) return '不可用'
  return fallback
}

function ResearchEnginePanel({ snapshot, signals, isLoading, isError, error }) {
  const qlib = snapshot?.qlib || {}
  const openbb = snapshot?.openbb || {}
  const hermes = snapshot?.hermes || {}
  const indicatorEngine = signals.find((item) => item.indicator_engine)?.indicator_engine || '待计算'
  const qlibMetrics = qlib.metrics || {}
  const qlibLatest = qlib.latest || {}
  const qlibDate = qlibLatest.date ? ` · ${qlibLatest.date}` : ''

  return (
    <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5" data-testid="research-engine-panel">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="section-kicker">Research Engines</p>
          <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">研究引擎</h2>
        </div>
        <span className="inline-flex min-h-8 items-center gap-2 rounded-md border border-slate-600/30 px-2 text-xs font-bold text-slate-300">
          {isLoading ? <Loader2 className="spin" size={14} /> : <Cpu size={14} />}
          {isLoading ? '检测中' : '真实工具'}
        </span>
      </div>

      {isError && <p className="m-0 mb-4 text-sm text-amber-200">研究引擎快照不可用：{error?.message || '未知错误'}</p>}

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <MetricTile icon={Database} label="Qlib" value={`${statusText(qlib.ok)}${qlibDate}`} />
        <MetricTile icon={Activity} label="指标引擎" value={indicatorEngine} />
        <MetricTile icon={BarChart3} label="OpenBB" value={openbb.version ? `v${openbb.version}` : statusText(openbb.ok)} />
        <MetricTile icon={BrainCircuit} label="Hermes" value={hermes.runtime || statusText(hermes.available)} />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="border-t border-slate-700/60 pt-3">
          <p className="m-0 text-sm font-bold text-slate-100">Qlib 本地数据</p>
          <p className="m-0 mt-1 text-sm leading-normal text-slate-400">
            {qlib.ok
              ? `${qlib.qlib_symbol} 收盘 ${formatNumber(qlibLatest.close, 2)}，5日 ${formatPercent(qlibMetrics.return_5)}，20日波动 ${formatPercent(qlibMetrics.volatility_20)}`
              : qlib.message || '等待 Qlib 数据。'}
          </p>
        </div>
        <div className="border-t border-slate-700/60 pt-3">
          <p className="m-0 text-sm font-bold text-slate-100">OpenBB SDK</p>
          <p className="m-0 mt-1 text-sm leading-normal text-slate-400">
            {openbb.ok ? `${openbb.message} 模块：${(openbb.features || []).slice(0, 4).join(' / ')}` : openbb.message || '未接入。'}
          </p>
        </div>
        <div className="border-t border-slate-700/60 pt-3">
          <p className="m-0 text-sm font-bold text-slate-100">Hermes Runtime</p>
          <p className="m-0 mt-1 text-sm leading-normal text-slate-400">
            {hermes.available ? 'CLI 已检测' : 'CLI 未检测'}；{hermes.api_key_present ? 'API Key 已配置' : '未检测到 API Key，当前会使用本地量价兜底'}。
          </p>
        </div>
      </div>
    </section>
  )
}

function buildLinePath(points) {
  if (!points.length) return ''
  return points.map((point, index) => `${index === 0 ? 'M' : 'L'} ${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(' ')
}

function DowTrendChart({ trend }) {
  const historical = trend?.historical_curve || []
  const projection = trend?.projection_curve || []
  const pivots = trend?.pivots || []
  const width = 720
  const height = 260
  const padding = { top: 20, right: 28, bottom: 28, left: 42 }
  const chartWidth = width - padding.left - padding.right
  const chartHeight = height - padding.top - padding.bottom
  const values = [
    ...historical.map((point) => point.close),
    ...projection.flatMap((point) => [point.projected, point.upper, point.lower]),
  ].filter((value) => Number.isFinite(Number(value)))
  const minValue = values.length ? Math.min(...values) : 0
  const maxValue = values.length ? Math.max(...values) : 1
  const valueRange = maxValue > minValue ? maxValue - minValue : Math.max(1, maxValue * 0.02)
  const historicalCount = Math.max(historical.length, 1)
  const totalSteps = Math.max(historical.length + projection.length - 1, 1)
  const scaleY = (value) => padding.top + chartHeight - ((Number(value) - minValue) / valueRange) * chartHeight
  const scaleX = (index) => padding.left + (index / totalSteps) * chartWidth
  const historyPoints = historical.map((point, index) => ({
    x: scaleX(index),
    y: scaleY(point.close),
  }))
  const lastHistory = historyPoints[historyPoints.length - 1]
  const projectedPoints = projection.map((point, index) => ({
    x: scaleX(historicalCount - 1 + index + 1),
    y: scaleY(point.projected),
  }))
  const projectionLine = lastHistory ? [lastHistory, ...projectedPoints] : projectedPoints
  const upperPoints = projection.map((point, index) => ({
    x: scaleX(historicalCount - 1 + index + 1),
    y: scaleY(point.upper),
  }))
  const lowerPoints = projection
    .map((point, index) => ({
      x: scaleX(historicalCount - 1 + index + 1),
      y: scaleY(point.lower),
    }))
    .reverse()
  const bandPath =
    lastHistory && upperPoints.length
      ? `${buildLinePath([lastHistory, ...upperPoints])} ${buildLinePath(lowerPoints).replace('M', 'L')} Z`
      : ''

  return (
    <svg className="h-72 w-full overflow-visible" role="img" viewBox={`0 0 ${width} ${height}`}>
      <title>道氏趋势历史曲线与预测曲线</title>
      <rect fill="transparent" height={height} width={width} />
      {[0, 0.5, 1].map((ratio) => {
        const y = padding.top + chartHeight * ratio
        return <line className="stroke-slate-700/55" key={ratio} x1={padding.left} x2={width - padding.right} y1={y} y2={y} />
      })}
      {bandPath && <path className="fill-amber-300/10" d={bandPath} />}
      <path className="fill-none stroke-sky-300 stroke-[3]" d={buildLinePath(historyPoints)} />
      <path className="fill-none stroke-amber-300 stroke-[3]" d={buildLinePath(projectionLine)} strokeDasharray="8 7" />
      {lastHistory && <circle className="fill-slate-950 stroke-amber-200 stroke-[3]" cx={lastHistory.x} cy={lastHistory.y} r="5" />}
      {pivots.map((pivot) => {
        const index = historical.findIndex((point) => point.time === pivot.time)
        if (index < 0) return null
        return (
          <circle
            className={pivot.type === 'high' ? 'fill-red-300' : 'fill-emerald-300'}
            cx={scaleX(index)}
            cy={scaleY(pivot.price)}
            key={`${pivot.type}-${pivot.time}-${pivot.price}`}
            r="3.5"
          />
        )
      })}
      <text className="fill-slate-400 text-[11px]" x={padding.left} y={height - 6}>
        历史价格
      </text>
      <text className="fill-amber-200 text-[11px]" x={width - padding.right - 86} y={height - 6}>
        预测趋势
      </text>
      <text className="fill-slate-500 text-[10px]" x={padding.left} y={14}>
        {formatNumber(maxValue, 2)}
      </text>
      <text className="fill-slate-500 text-[10px]" x={padding.left} y={height - padding.bottom + 14}>
        {formatNumber(minValue, 2)}
      </text>
    </svg>
  )
}

function DowTrendPanel({ currentSymbol, userId }) {
  const mutation = useMutation({
    mutationFn: getResearchDowTrend,
  })

  function runTrendAnalysis() {
    mutation.mutate({
      user_id: userId,
      symbol: currentSymbol,
      period: 'day',
      lookback_bars: 120,
      projection_bars: 18,
      pivot_window: 4,
    })
  }

  const result = mutation.data
  const trend = result?.dow_trend || {}
  const trendIcon =
    trend.state === 'uptrend' || trend.state === 'recovering'
      ? TrendingUp
      : trend.state === 'downtrend' || trend.state === 'weakening'
        ? TrendingDown
        : MousePointer2

  return (
    <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5" data-testid="dow-trend-panel">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="section-kicker">Dow Trend</p>
          <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">道氏趋势分析</h2>
        </div>
        <button
          className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
          data-testid="dow-trend-run-button"
          disabled={mutation.isPending}
          onClick={runTrendAnalysis}
          type="button"
        >
          {mutation.isPending ? <Loader2 className="spin" size={16} /> : <RefreshCw size={16} />}
          {mutation.isPending ? '分析中' : '分析趋势'}
        </button>
      </div>

      {!result && (
        <p className="m-0 text-sm leading-normal text-slate-400">
          读取当前股票 {currentSymbol} 的日线，识别摆动高低点，并生成历史曲线与道氏趋势预测曲线。
        </p>
      )}
      {result && !result.ok && (
        <p className="m-0 flex items-center gap-2 text-sm text-amber-200">
          <ShieldAlert size={16} />
          {result.message}
        </p>
      )}
      {result?.ok && (
        <div className="grid gap-5 xl:grid-cols-[0.9fr_1.35fr]">
          <div className="grid content-start gap-3">
            <MetricTile icon={trendIcon} label="趋势状态" value={trend.label || '暂无'} />
            <div className="grid grid-cols-2 gap-3">
              <MetricTile icon={Gauge} label="置信度" value={`${formatNumber(trend.confidence, 0)}%`} />
              <MetricTile icon={Target} label="当前价" value={formatNumber(trend.last_close, 2)} />
              <MetricTile icon={TrendingDown} label="关键支撑" value={formatNumber(trend.support, 2)} />
              <MetricTile icon={TrendingUp} label="关键压力" value={formatNumber(trend.resistance, 2)} />
            </div>
            <p className="m-0 border-t border-slate-700/60 pt-3 text-sm leading-normal text-slate-300">{trend.bias}</p>
            <p className="m-0 text-xs leading-normal text-slate-500">{trend.message}</p>
          </div>
          <div className="border-t border-slate-700/60 pt-4 xl:border-l xl:border-t-0 xl:pl-4 xl:pt-0">
            <DowTrendChart trend={trend} />
            <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-400">
              <span className="inline-flex items-center gap-2">
                <span className="h-0.5 w-6 bg-sky-300" />
                历史价格
              </span>
              <span className="inline-flex items-center gap-2">
                <span className="h-0.5 w-6 border-t border-dashed border-amber-300" />
                预测曲线
              </span>
              <span className="inline-flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-red-300" />
                摆动高点
              </span>
              <span className="inline-flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-emerald-300" />
                摆动低点
              </span>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

function IntentRow({ item, onPickStock }) {
  const evidence = item.evidence || []
  const watchPoints = item.watch_points || []
  const runtimeClass = item.agent_available ? 'text-emerald-300' : 'text-amber-200'
  return (
    <article className="border-t border-slate-700/60 py-5">
      <div className="grid gap-4 xl:grid-cols-[1fr_1.35fr]">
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
          <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
            <span className="rounded-md border border-amber-300/30 bg-amber-300/10 px-2 py-1 font-bold text-amber-100">
              {item.phase || '等待推演'}
            </span>
            <span className="rounded-md border border-slate-600/30 bg-slate-800/40 px-2 py-1 text-slate-200">
              {item.intent || '主力意图待确认'}
            </span>
            <span className={`px-1 py-1 ${runtimeClass}`}>{item.runtime || 'Hermes Agent'}</span>
          </div>
          <div className="mt-4 grid gap-2 text-sm text-slate-300">
            <p className="m-0 leading-normal">
              <span className="font-bold text-slate-100">主力心理：</span>
              {item.psychology?.main_force || '等待 Hermes Agent 结合量价推演。'}
            </p>
            <p className="m-0 leading-normal">
              <span className="font-bold text-slate-100">散户心理：</span>
              {item.psychology?.retail || '等待市场确认关键位得失。'}
            </p>
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <p className="m-0 mb-2 flex items-center gap-2 text-sm font-bold text-slate-100">
              <BarChart3 size={15} />
              量价证据
            </p>
            <div className="grid gap-2">
              {evidence.slice(0, 4).map((fact, index) => (
                <p className="m-0 border-l border-slate-600/60 pl-3 text-sm leading-normal text-slate-300" key={`${fact.title}-${index}`}>
                  <span className="font-bold text-slate-100">{fact.title || '证据'}：</span>
                  {fact.detail || fact.meaning || '暂无说明'}
                </p>
              ))}
              {!evidence.length && <p className="m-0 text-sm text-slate-400">暂无足够量价证据。</p>}
            </div>
          </div>

          <div>
            <p className="m-0 mb-2 flex items-center gap-2 text-sm font-bold text-slate-100">
              <Target size={15} />
              后续观察
            </p>
            <div className="grid gap-2">
              {watchPoints.slice(0, 3).map((point, index) => (
                <p className="m-0 border-l border-slate-600/60 pl-3 text-sm leading-normal text-slate-300" key={`${point.label}-${index}`}>
                  <span className="font-bold text-slate-100">
                    {point.label || '观察条件'}
                    {Number.isFinite(Number(point.threshold)) ? ` ${formatNumber(point.threshold, 2)}` : ''}：
                  </span>
                  {point.meaning || '等待盘面确认。'}
                </p>
              ))}
              {!watchPoints.length && <p className="m-0 text-sm text-slate-400">暂无关键观察位。</p>}
            </div>
          </div>
        </div>
      </div>
      {item.risk_note && <p className="m-0 mt-4 text-xs leading-normal text-slate-500">{item.risk_note}</p>}
    </article>
  )
}

function BacktestPanel({ currentSymbol, userId }) {
  const [strategyType, setStrategyType] = useState('ma_cross')
  const strategySelectRef = useRef(null)
  const mutation = useMutation({
    mutationFn: runResearchBacktest,
  })

  function runBacktest(event) {
    const selectedStrategyType =
      event.currentTarget.closest('section')?.querySelector('select')?.value ||
      strategySelectRef.current?.value ||
      strategyType
    setStrategyType(selectedStrategyType)
    mutation.mutate({
      user_id: userId,
      symbol: currentSymbol,
      period: 'day',
      strategy: { type: selectedStrategyType },
    })
  }

  function handleStrategyChange(event) {
    setStrategyType(event.target.value)
    mutation.reset()
  }

  const result = mutation.data
  const metrics = result?.metrics || {}
  const curve = result?.equity_curve || []
  const minEquity = Math.min(...curve.map((item) => item.equity || 0))
  const maxEquity = Math.max(...curve.map((item) => item.equity || 0))

  return (
    <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5" data-testid="backtest-panel">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="section-kicker">Backtest</p>
          <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">策略验证</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            className="min-h-10 rounded-lg border border-slate-600/40 bg-slate-950/70 px-3 text-sm text-slate-100"
            data-testid="backtest-strategy-select"
            defaultValue="ma_cross"
            onChange={handleStrategyChange}
            ref={strategySelectRef}
          >
            {STRATEGIES.map((strategy) => (
              <option key={strategy.value} value={strategy.value}>
                {strategy.label}
              </option>
            ))}
          </select>
          <button
            className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
            data-testid="backtest-run-button"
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
            <MetricTile icon={Cpu} label="回测引擎" value={result.engine || 'internal'} />
            <MetricTile icon={BarChart3} label="绩效引擎" value={result.analytics_engine || 'internal'} />
            <MetricTile icon={TrendingUp} label="CAGR" value={formatPercent(metrics.cagr)} />
            <MetricTile icon={Gauge} label="Sortino" value={formatNumber(metrics.sortino, 2)} />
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
  const [intentOverride, setIntentOverride] = useState(null)
  const currentSymbols = currentSymbol ? [currentSymbol] : []
  const overviewQuery = useQuery({
    queryKey: ['research-overview', userId, currentSymbol],
    queryFn: () => getResearchOverview({ userId, symbols: currentSymbol }),
    refetchInterval: 120000,
  })
  const toolSnapshotQuery = useQuery({
    queryKey: ['research-tool-snapshot', userId, currentSymbol],
    queryFn: () => getResearchToolSnapshot({ userId, symbol: currentSymbol }),
    refetchInterval: 180000,
  })
  const briefMutation = useMutation({
    mutationFn: createResearchBrief,
    onSuccess: (data) => setBriefOverride({ symbol: currentSymbol, brief: data.brief }),
  })

  const overview = overviewQuery.data
  const signals = overview?.signals || []
  const activeBriefOverride = briefOverride?.symbol === currentSymbol ? briefOverride.brief : null
  const brief = activeBriefOverride || overview?.brief
  const agentTaskCount = overview?.hermes_tasks?.length || 0
  const intentMutation = useMutation({
    mutationFn: createResearchIntent,
    onSuccess: (data) => setIntentOverride({ symbol: currentSymbol, data }),
  })

  const activeIntentOverride = intentOverride?.symbol === currentSymbol ? intentOverride.data : null
  const intentItems = activeIntentOverride?.items || []
  const conflictCount = intentItems.filter((item) => /分歧|破位|急跌|承压/.test(item.phase || '')).length
  const hermesCount = intentItems.filter((item) => item.agent_available).length

  function runIntentScan() {
    intentMutation.mutate({
      user_id: userId,
      symbols: currentSymbols,
      period: 'day',
      lookback_bars: 80,
      use_hermes: true,
    })
  }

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
        <MetricTile icon={BrainCircuit} label="观察池" value={`${signals.length} 只`} />
        <MetricTile icon={Eye} label="已推演" value={`${intentItems.length} 只`} />
        <MetricTile icon={ShieldAlert} label="强分歧" value={`${conflictCount} 只`} />
        <MetricTile icon={Activity} label="Agent 任务" value={`${agentTaskCount} 个`} />
      </section>

      <ResearchEnginePanel
        error={toolSnapshotQuery.error}
        isError={toolSnapshotQuery.isError}
        isLoading={toolSnapshotQuery.isLoading}
        signals={signals}
        snapshot={toolSnapshotQuery.data}
      />

      <section className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="section-kicker">AI Brief</p>
            <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">{brief?.title || '技术研究简报'}</h2>
          </div>
            <button
              className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
              disabled={briefMutation.isPending}
            onClick={() => briefMutation.mutate({ user_id: userId, symbols: currentSymbols, mode: 'daily' })}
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
        <div className="mb-1 flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="section-kicker">Market Psychology</p>
            <h2 className="m-0 text-xl font-bold leading-normal text-slate-50">主力意图观察</h2>
          </div>
          <button
            className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
            disabled={intentMutation.isPending || !currentSymbols.length}
            onClick={runIntentScan}
            type="button"
          >
            {intentMutation.isPending ? <Loader2 className="spin" size={16} /> : <Users size={16} />}
            {intentMutation.isPending ? '推演中' : 'Hermes 推演'}
          </button>
        </div>
        <p className="m-0 mb-3 text-sm leading-normal text-slate-400">
          结合日K走势、成交量、关键位和最近K线形态，推演主力意图与场内人心；不使用分数排序。
          {intentItems.length > 0 && ` Hermes 返回 ${hermesCount} 只，其余使用本地量价兜底。`}
        </p>
        {intentMutation.isError && (
          <p className="m-0 border-t border-slate-700/60 py-4 text-sm text-amber-200">
            推演接口暂时不可用：{intentMutation.error?.message || '未知错误'}
          </p>
        )}
        {!intentItems.length && !intentMutation.isPending && !intentMutation.isError && (
          <p className="m-0 border-t border-slate-700/60 py-5 text-sm leading-normal text-slate-400">
            点击“Hermes 推演”后，系统会读取当前股票的日K和成交量，生成主力意图、散户心理和观察条件。
          </p>
        )}
        {intentItems.map((item) => (
          <IntentRow item={item} key={item.symbol} onPickStock={onPickStock} />
        ))}
      </section>

      <DowTrendPanel currentSymbol={currentSymbol} userId={userId} />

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
