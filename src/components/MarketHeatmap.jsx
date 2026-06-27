import { useEffect, useRef } from 'react'
import * as echarts from 'echarts'

export default function MarketHeatmap({ sectors = [] }) {
  const chartRef = useRef(null)

  useEffect(() => {
    if (!chartRef.current || sectors.length === 0) return undefined

    const chart = echarts.init(chartRef.current, null, { renderer: 'canvas' })
    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: {
        formatter: (params) =>
          `${params.name}<br/>涨跌幅：${params.data.change}%<br/>资金强度：${params.data.value}`,
      },
      series: [
        {
          type: 'treemap',
          roam: false,
          nodeClick: false,
          breadcrumb: { show: false },
          label: {
            color: '#f8fafc',
            formatter: '{b}',
            fontSize: 13,
          },
          upperLabel: { show: false },
          itemStyle: {
            borderColor: '#101624',
            borderWidth: 3,
            gapWidth: 3,
          },
          levels: [
            {
              colorMappingBy: 'value',
              itemStyle: {
                borderColor: '#101624',
                gapWidth: 3,
              },
            },
          ],
          data: sectors.map((sector) => ({
            name: sector.name,
            value: sector.weight,
            change: sector.change,
            itemStyle: {
              color:
                sector.change >= 0
                  ? `rgba(239, 68, 68, ${Math.min(0.9, 0.35 + sector.change / 10)})`
                  : `rgba(34, 197, 94, ${Math.min(0.9, 0.35 + Math.abs(sector.change) / 10)})`,
            },
          })),
        },
      ],
    })

    const resize = () => chart.resize()
    window.addEventListener('resize', resize)

    return () => {
      window.removeEventListener('resize', resize)
      chart.dispose()
    }
  }, [sectors])

  return <div ref={chartRef} className="heatmap-canvas" aria-label="市场情绪热力图" />
}
