import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, ExternalLink, Loader2, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react'
import { collectWatchlistIntel, getWatchlistIntel } from '../lib/api'

const ORDER = ['A', 'B', 'C', 'D']
const LEVEL_COPY = {
  A: '官方事实',
  B: '结构化验证',
  C: '媒体解读',
  D: '社区情绪',
}
const LEVEL_HINT = {
  A: '公告、财报、交易所等正式披露。',
  B: '行情、龙虎榜、互动回复等结构化验证。',
  C: '媒体报道、题材解读、第三方分析。',
  D: '贴吧、股吧等社区讨论，只作情绪观察。',
}

function formatTime(value) {
  if (!value) return '暂无时间'
  return String(value).replace('T', ' ').slice(0, 16)
}

function sourceLabel(item) {
  return [item.source_name, item.source_domain].filter(Boolean).join(' · ')
}

function levelEmptyCopy(level, latestRun) {
  const errors = latestRun?.errors || []
  if (level === 'C') {
    return '本次没有抓到媒体解读。已接入东方财富股吧资讯类条目，若仍为 0，说明当前自选股最近列表里没有匹配到资讯/解读。'
  }
  if (level === 'D') {
    const tiebaError = errors.find((error) => error.collector === 'collect_tieba')
    if (tiebaError) {
      return `本次没有抓到社区情绪。东方财富股吧讨论无匹配；百度贴吧链路返回：${tiebaError.error}`
    }
    return '本次没有抓到社区情绪。已接入东方财富股吧讨论和百度贴吧标题，当前没有匹配到新增讨论。'
  }
  return '暂无新增信息。'
}

function IntelItem({ item }) {
  const [expanded, setExpanded] = useState(false)

  return (
    <article className="intel-item">
      <div className="intel-item-main">
        <button className="intel-title-row" onClick={() => setExpanded((value) => !value)} type="button">
          {expanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
          <strong>{item.title}</strong>
          <span>{item.symbol}</span>
        </button>
        {expanded && (
          <>
            <p>{item.summary}</p>
            {item.entities?.length > 0 && (
              <div className="intel-entities">
                {item.entities.slice(0, 6).map((entity) => (
                  <span key={`${item.id}-${entity}`}>{entity}</span>
                ))}
              </div>
            )}
          </>
        )}
      </div>
      <div className="intel-meta">
        <span>{sourceLabel(item)}</span>
        <time>{formatTime(item.published_at || item.detected_at)}</time>
        {item.source_url && (
          <a href={item.source_url} rel="noreferrer" target="_blank">
            <ExternalLink size={15} />
            原文
          </a>
        )}
      </div>
    </article>
  )
}

function buildSymbolGroups(items, data) {
  const names = new Map()
  Object.values(data?.by_symbol || {}).forEach((entry) => {
    if (entry?.symbol) names.set(entry.symbol, entry.name || entry.symbol)
  })
  const grouped = new Map()
  items.forEach((item) => {
    if (!grouped.has(item.symbol)) {
      grouped.set(item.symbol, {
        symbol: item.symbol,
        name: item.name || names.get(item.symbol) || item.symbol,
        items: [],
      })
    }
    grouped.get(item.symbol).items.push(item)
  })
  return Array.from(grouped.values())
}

function SymbolIntelGroup({ group }) {
  return (
    <section className="intel-symbol-group">
      <div className="intel-symbol-head">
        <strong>{group.name}</strong>
        <span>{group.symbol}</span>
        <em>{group.items.length} 条</em>
      </div>
      <div className="intel-list">
        {group.items.map((item) => (
          <IntelItem item={item} key={item.id} />
        ))}
      </div>
    </section>
  )
}

function IntelGroup({ data, items, latestRun, level }) {
  const symbolGroups = buildSymbolGroups(items, data)

  return (
    <section className="intel-group">
      <div className="intel-group-head">
        <div>
          <p className="section-kicker">Level {level}</p>
          <h2>
            {LEVEL_COPY[level]}
            <span>{items.length}</span>
          </h2>
        </div>
        <small>{LEVEL_HINT[level]}</small>
      </div>
      <div className="intel-symbol-list">
        {items.length === 0 && <p className="empty-copy">{levelEmptyCopy(level, latestRun)}</p>}
        {symbolGroups.map((group) => (
          <SymbolIntelGroup group={group} key={group.symbol} />
        ))}
      </div>
    </section>
  )
}

export default function IntelDashboard({ currentName, currentSymbol }) {
  const [activeLevel, setActiveLevel] = useState('A')
  const intelQuery = useQuery({
    queryKey: ['watchlist-intel', currentSymbol],
    queryFn: () => getWatchlistIntel({ limit: 300, symbols: currentSymbol }),
    enabled: Boolean(currentSymbol),
    refetchInterval: 180000,
  })
  const collectMutation = useMutation({
    mutationFn: collectWatchlistIntel,
    onSuccess: () => intelQuery.refetch(),
  })

  const data = intelQuery.data
  const groups = data?.groups || {}
  const latestRun = data?.runs?.[0]
  const activeItems = groups[activeLevel] || []

  if (intelQuery.isLoading) {
    return (
      <section className="grid min-h-96 place-items-center text-slate-300">
        <span className="inline-flex items-center gap-2">
          <Loader2 className="spin" size={18} />
          正在读取自选股情报
        </span>
      </section>
    )
  }

  if (intelQuery.isError) {
    return (
      <section className="intel-shell">
        <p className="empty-copy">情报服务暂时不可用：{intelQuery.error?.message || '未知错误'}</p>
      </section>
    )
  }

  return (
    <div className="intel-shell">
      <section className="intel-toolbar">
        <div>
          <p className="section-kicker">Watchlist Intel</p>
          <h1>
            {currentName || '当前个股'}情报
            <span>{currentSymbol || data?.symbols?.[0] || '--'}</span>
          </h1>
          <p>
            只展示当前选中个股的信息；每天 12:10 和 20:30 自动抓取，自选股情报按 A/B/C/D 可信度分层。
          </p>
        </div>
        <div className="intel-actions">
          {latestRun && (
            <span>
              <ShieldCheck size={16} />
              最近 {latestRun.mode} · 新增 {latestRun.new_count}
            </span>
          )}
          <button
            disabled={collectMutation.isPending}
            onClick={() => collectMutation.mutate({ mode: 'manual' })}
            type="button"
          >
            {collectMutation.isPending ? <Loader2 className="spin" size={16} /> : <Sparkles size={16} />}
            手动采集
          </button>
          <button disabled={intelQuery.isFetching} onClick={() => intelQuery.refetch()} type="button">
            <RefreshCw className={intelQuery.isFetching ? 'spin' : ''} size={16} />
            刷新
          </button>
        </div>
      </section>

      {latestRun?.errors?.length > 0 && (
        <div className="intel-source-alert">
          <strong>采集源提示</strong>
          <span>
            {latestRun.errors.length} 个源本次未完全返回：
            {latestRun.errors
              .slice(0, 2)
              .map((error) => `${error.collector || 'source'} ${error.symbol || ''} ${error.error || ''}`)
              .join('；')}
          </span>
        </div>
      )}

      <nav aria-label="情报可信度等级" className="intel-level-tabs">
        {ORDER.map((level) => {
          const count = groups[level]?.length || 0
          return (
            <button
              className={activeLevel === level ? 'active' : ''}
              key={level}
              onClick={() => setActiveLevel(level)}
              type="button"
            >
              <span>Level {level}</span>
              <strong>{LEVEL_COPY[level]}</strong>
              <em>{count}</em>
            </button>
          )
        })}
      </nav>

      <IntelGroup data={data} items={activeItems} latestRun={latestRun} level={activeLevel} />
    </div>
  )
}
