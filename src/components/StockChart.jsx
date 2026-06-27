import { useEffect, useRef } from 'react'
import {
  CandlestickSeries,
  HistogramSeries,
  LineStyle,
  LineSeries,
  createChart,
} from 'lightweight-charts'

const PERIOD_OPTIONS = [
  { value: 'time', label: '分时', chartType: 'line' },
  { value: 'five_day', label: '五日', chartType: 'line' },
  { value: '1m', label: '1分' },
  { value: '5m', label: '5分' },
  { value: '15m', label: '15分' },
  { value: '30m', label: '30分' },
  { value: '60m', label: '60分' },
  { value: 'day', label: '日K' },
  { value: 'week', label: '周K' },
  { value: 'month', label: '月K' },
  { value: 'quarter', label: '季K' },
  { value: 'year', label: '年K' },
]

const INITIAL_VISIBLE_BARS = {
  time: 242,
  five_day: 360,
  day: 110,
  week: 120,
  month: 120,
  quarter: 100,
  year: 80,
  '60m': 120,
  '30m': 140,
  '15m': 160,
  '5m': 200,
  '1m': 240,
}

const LINE_PERIODS = new Set(PERIOD_OPTIONS.filter((item) => item.chartType === 'line').map((item) => item.value))
const MIN_BAR_SPACING = 0.5
const SHANGHAI_UTC_OFFSET_SECONDS = 8 * 60 * 60
const PERIOD_REFRESH_LABELS = {
  time: '5秒刷新',
  five_day: '15秒刷新',
  '1m': '5秒刷新',
  '5m': '10秒刷新',
  '15m': '15秒刷新',
  '30m': '30秒刷新',
  '60m': '30秒刷新',
}
const DATE_TIME_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  month: '2-digit',
  timeZone: 'UTC',
})

const VOLUME_IN_COLOR = 'rgba(239, 68, 68, 0.48)'
const VOLUME_OUT_COLOR = 'rgba(34, 197, 94, 0.48)'

function ma(data, days) {
  return data
    .map((item, index) => {
      if (index + 1 < days) return null
      const slice = data.slice(index + 1 - days, index + 1)
      const value = slice.reduce((sum, row) => sum + row.close, 0) / days
      return { time: item.time, value: Number(value.toFixed(2)) }
    })
    .filter(Boolean)
}

function setInitialVisibleRange(chart, dataLength, period) {
  const visibleBars = INITIAL_VISIBLE_BARS[period] || INITIAL_VISIBLE_BARS.day

  if (dataLength <= visibleBars) {
    chart.timeScale().fitContent()
    return
  }

  chart.timeScale().setVisibleLogicalRange({
    from: dataLength - visibleBars,
    to: dataLength + 4,
  })
}

function setFullVisibleRange(chart, dataLength) {
  if (dataLength <= 0) return
  chart.timeScale().setVisibleLogicalRange({
    from: 0,
    to: Math.max(dataLength - 1, 0),
  })
}

function clampVisibleRange(chart, range, dataLength) {
  if (!range || dataLength <= 0) return

  const fullRange = { from: 0, to: Math.max(dataLength - 1, 0) }
  const visibleBars = range.to - range.from

  if (visibleBars >= dataLength - 1) {
    chart.timeScale().setVisibleLogicalRange(fullRange)
    return
  }

  const maxRight = dataLength - 1
  let nextFrom = range.from
  let nextTo = range.to

  if (nextFrom < 0) {
    nextTo -= nextFrom
    nextFrom = 0
  }

  if (nextTo > maxRight) {
    const overflow = nextTo - maxRight
    nextFrom -= overflow
    nextTo = maxRight
  }

  nextFrom = Math.max(0, nextFrom)
  nextTo = Math.min(maxRight, nextTo)

  if (Math.abs(nextFrom - range.from) > 0.01 || Math.abs(nextTo - range.to) > 0.01) {
    chart.timeScale().setVisibleLogicalRange({ from: nextFrom, to: nextTo })
  }
}

function toChartTime(time) {
  if (typeof time !== 'number') return time
  return time + SHANGHAI_UTC_OFFSET_SECONDS
}

function formatChartTime(time) {
  if (typeof time !== 'number') return time
  return DATE_TIME_FORMATTER.format(new Date(time * 1000))
}

function normalizeHistoryForChart(history) {
  return history.map((item) => ({
    ...item,
    time: toChartTime(item.time),
  }))
}

function buildVolumeData(history) {
  let previousDirection = 1

  return history.map((item, index) => {
    const previous = history[index - 1]
    let direction = previousDirection

    if (previous) {
      if (item.close > previous.close) {
        direction = 1
      } else if (item.close < previous.close) {
        direction = -1
      }
    } else if (item.close < item.open) {
      direction = -1
    }

    previousDirection = direction

    return {
      time: item.time,
      value: item.volume,
      color: direction >= 0 ? VOLUME_IN_COLOR : VOLUME_OUT_COLOR,
    }
  })
}

export default function StockChart({ history, message, onPeriodChange, period, source }) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef({})
  const dataLengthRef = useRef(0)
  const isClampingRangeRef = useRef(false)
  const resizeObserverRef = useRef(null)
  const visibleRangeKeyRef = useRef(null)
  const isLineChart = LINE_PERIODS.has(period)
  const emptyMessage = message || (source === 'unavailable' ? '真实行情源暂不可用，当前不展示模拟数据。' : '暂无行情数据。')
  const refreshLabel = PERIOD_REFRESH_LABELS[period] || '低频刷新'

  function showAllData() {
    setFullVisibleRange(chartRef.current, dataLengthRef.current)
  }

  useEffect(() => {
    if (!containerRef.current) return undefined

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height: 420,
      layout: {
        background: { color: '#101624' },
        textColor: '#cbd5e1',
        fontFamily:
          'Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      },
      grid: {
        vertLines: { color: 'rgba(148, 163, 184, 0.08)' },
        horzLines: { color: 'rgba(148, 163, 184, 0.08)' },
      },
      crosshair: {
        mode: 1,
      },
      rightPriceScale: {
        borderColor: 'rgba(148, 163, 184, 0.18)',
      },
      timeScale: {
        borderColor: 'rgba(148, 163, 184, 0.18)',
        fixLeftEdge: true,
        fixRightEdge: true,
        minBarSpacing: MIN_BAR_SPACING,
        timeVisible: false,
        secondsVisible: false,
      },
      localization: {
        timeFormatter: formatChartTime,
      },
    })

    chartRef.current = chart
    visibleRangeKeyRef.current = null

    chart.timeScale().subscribeVisibleLogicalRangeChange((range) => {
      if (isClampingRangeRef.current) return
      isClampingRangeRef.current = true
      clampVisibleRange(chart, range, dataLengthRef.current)
      window.requestAnimationFrame(() => {
        isClampingRangeRef.current = false
      })
    })

    const resizeObserver = new ResizeObserver(() => {
      chart.applyOptions({ width: containerRef.current.clientWidth })
    })
    resizeObserver.observe(containerRef.current)
    resizeObserverRef.current = resizeObserver

    return () => {
      resizeObserver.disconnect()
      chart.remove()
      chartRef.current = null
      seriesRef.current = {}
      dataLengthRef.current = 0
      visibleRangeKeyRef.current = null
      resizeObserverRef.current = null
    }
  }, [])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return undefined

    const currentSeries = seriesRef.current
    Object.values(currentSeries).forEach((series) => {
      if (series) chart.removeSeries(series)
    })

    const candleSeries = isLineChart
      ? null
      : chart.addSeries(CandlestickSeries, {
          upColor: '#ef4444',
          downColor: '#22c55e',
          borderUpColor: '#ef4444',
          borderDownColor: '#22c55e',
          wickUpColor: '#ef4444',
          wickDownColor: '#22c55e',
        })

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: '',
      color: 'rgba(148, 163, 184, 0.35)',
    })
    volumeSeries.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    })

    const ma5Series = chart.addSeries(LineSeries, {
      color: '#f59e0b',
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    })

    const ma20Series = chart.addSeries(LineSeries, {
      color: '#60a5fa',
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: false,
    })

    const trendSeries = isLineChart
      ? chart.addSeries(LineSeries, {
          color: '#ef4444',
          lineWidth: 2,
          priceLineColor: 'rgba(239, 68, 68, 0.5)',
          priceLineWidth: 1,
        })
      : null

    const averageSeries = isLineChart
      ? chart.addSeries(LineSeries, {
          color: '#f59e0b',
          lineWidth: 2,
          priceLineVisible: false,
          lastValueVisible: false,
        })
      : null

    const previousCloseSeries = isLineChart
      ? chart.addSeries(LineSeries, {
          color: 'rgba(148, 163, 184, 0.72)',
          lineStyle: LineStyle.Dashed,
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
        })
      : null

    seriesRef.current = {
      averageSeries,
      candleSeries,
      ma5Series,
      ma20Series,
      previousCloseSeries,
      trendSeries,
      volumeSeries,
    }
    visibleRangeKeyRef.current = null

    return () => {
      Object.values(seriesRef.current).forEach((series) => {
        if (series) chart.removeSeries(series)
      })
      seriesRef.current = {}
      dataLengthRef.current = 0
      visibleRangeKeyRef.current = null
    }
  }, [isLineChart])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return

    chart.applyOptions({
      timeScale: {
        timeVisible: period !== 'day' && period !== 'week' && period !== 'month' && period !== 'quarter' && period !== 'year',
      },
    })
  }, [period])

  useEffect(() => {
    const chart = chartRef.current
    const {
      averageSeries,
      candleSeries,
      ma5Series,
      ma20Series,
      previousCloseSeries,
      trendSeries,
      volumeSeries,
    } = seriesRef.current
    if (!chart || !ma5Series || !ma20Series || !volumeSeries) return

    if (!history?.length) {
      averageSeries?.setData([])
      candleSeries?.setData([])
      previousCloseSeries?.setData([])
      trendSeries?.setData([])
      volumeSeries.setData([])
      ma5Series.setData([])
      ma20Series.setData([])
      dataLengthRef.current = 0
      visibleRangeKeyRef.current = null
      return
    }

    const chartHistory = normalizeHistoryForChart(history)
    dataLengthRef.current = chartHistory.length

    if (isLineChart) {
      trendSeries?.setData(
        chartHistory.map((item) => ({
          time: item.time,
          value: item.close,
        })),
      )
      const averageData = chartHistory
        .filter((item) => Number(item.average) > 0)
        .map((item) => ({
          time: item.time,
          value: item.average,
        }))
      averageSeries?.setData(averageData)
      const previousClose = chartHistory.find((item) => Number(item.previous_close) > 0)?.previous_close
      previousCloseSeries?.setData(
        previousClose
          ? chartHistory.map((item) => ({
              time: item.time,
              value: previousClose,
            }))
          : [],
      )
      candleSeries?.setData([])
      ma5Series.setData([])
      ma20Series.setData([])
    } else {
      averageSeries?.setData([])
      candleSeries?.setData(
        chartHistory.map((item) => ({
          time: item.time,
          open: item.open,
          high: item.high,
          low: item.low,
          close: item.close,
        })),
      )
      previousCloseSeries?.setData([])
      trendSeries?.setData([])
      ma5Series.setData(ma(chartHistory, 5))
      ma20Series.setData(ma(chartHistory, 20))
    }

    volumeSeries.setData(buildVolumeData(chartHistory))

    const visibleRangeKey = `${period}:${history[0]?.time}`
    if (visibleRangeKeyRef.current !== visibleRangeKey) {
      setInitialVisibleRange(chart, history.length, period)
      visibleRangeKeyRef.current = visibleRangeKey
    } else {
      clampVisibleRange(chart, chart.timeScale().getVisibleLogicalRange(), history.length)
    }
  }, [history, isLineChart, period])

  return (
    <section className="chart-panel" aria-label="股票K线图">
      <div className="chart-head">
        <div>
          <p className="section-kicker">价格走势</p>
          <h2>{isLineChart ? '分时走势 / 成交量' : 'K 线 / 成交量'}</h2>
          <p className="chart-status">
            {source ? `数据源：${source}` : '数据源检测中'} · {refreshLabel}
          </p>
        </div>
        <div className="chart-tools">
          <div className="period-switch" aria-label="行情周期">
            {PERIOD_OPTIONS.map((item) => (
              <button
                aria-pressed={period === item.value}
                className={period === item.value ? 'active' : ''}
                key={item.value}
                onClick={() => onPeriodChange(item.value)}
                type="button"
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="chart-legend">
            {isLineChart ? (
              <>
                <span className="legend-dot red" /> 价格
                <span className="legend-dot amber" /> 均价
                <span className="legend-line muted" /> 昨收
                <span className="legend-dot red soft" /> 流入
                <span className="legend-dot green soft" /> 流出
              </>
            ) : (
              <>
                <span className="legend-dot red" /> K线
                <span className="legend-dot amber" /> MA5
                <span className="legend-dot blue" /> MA20
                <span className="legend-dot red soft" /> 流入
                <span className="legend-dot green soft" /> 流出
              </>
            )}
          </div>
          <button
            className="chart-range-action"
            disabled={!history?.length}
            onClick={showAllData}
            type="button"
          >
            显示全部
          </button>
        </div>
      </div>
      <div className="chart-stage">
        <div ref={containerRef} className="chart-canvas" />
        {!history?.length && (
          <div className="chart-empty" role="status">
            {emptyMessage}
          </div>
        )}
      </div>
    </section>
  )
}
