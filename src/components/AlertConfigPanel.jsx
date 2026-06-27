import { BellRing, Check, X } from 'lucide-react'
import { useState } from 'react'

const METRICS = [
  { value: 'price', label: '价格' },
  { value: 'change_percent', label: '涨跌幅' },
  { value: 'volume_ratio', label: '量比' },
  { value: 'ma20_break', label: 'MA20' },
]

const CONDITIONS = [
  { value: 'above', label: '高于 / 突破' },
  { value: 'below', label: '低于 / 跌破' },
]

const CHANNELS = [
  { value: 'browser', label: '浏览器' },
  { value: 'email', label: '邮箱' },
  { value: 'wechat', label: '微信' },
  { value: 'sms', label: '短信' },
]

function normalizeDraft(draft, quote) {
  const direction = quote?.change_percent >= 0 ? 'above' : 'below'
  const threshold =
    direction === 'above'
      ? Number(((quote?.price || 0) * 1.02).toFixed(2))
      : Number(((quote?.price || 0) * 0.98).toFixed(2))

  return {
    symbol: draft?.symbol || quote?.symbol || '600519',
    metric: draft?.metric || 'price',
    condition: draft?.condition || direction,
    threshold: draft?.threshold ?? threshold,
    channels: draft?.channels?.length ? draft.channels : ['browser'],
    cooldown_minutes: draft?.cooldown_minutes || 30,
  }
}

export default function AlertConfigPanel({ draft, mode, onCancel, onSave, quote, wechatBound = false }) {
  const [form, setForm] = useState(() => normalizeDraft(draft, quote))

  function updateField(field, value) {
    setForm((current) => ({ ...current, [field]: value }))
  }

  function toggleChannel(channel) {
    setForm((current) => {
      const exists = current.channels.includes(channel)
      const channels = exists
        ? current.channels.filter((item) => item !== channel)
        : [...current.channels, channel]
      return { ...current, channels: channels.length ? channels : ['browser'] }
    })
  }

  function submit(event) {
    event.preventDefault()
    onSave({
      ...form,
      threshold: Number(form.threshold),
      cooldown_minutes: Number(form.cooldown_minutes),
    })
  }

  return (
    <section className="alert-config-panel">
      <div className="panel-head">
        <div>
          <p className="section-kicker">{mode === 'ai' ? 'AI 草稿' : '提醒配置'}</p>
          <h2>{mode === 'ai' ? '确认盯盘规则' : '新增盯盘规则'}</h2>
        </div>
        <BellRing size={20} />
      </div>

      <form className="alert-config-form" onSubmit={submit}>
        <label>
          <span>股票代码</span>
          <input
            value={form.symbol}
            onChange={(event) => updateField('symbol', event.target.value)}
            inputMode="numeric"
          />
        </label>

        <div className="form-grid-2">
          <label>
            <span>指标</span>
            <select value={form.metric} onChange={(event) => updateField('metric', event.target.value)}>
              {METRICS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span>条件</span>
            <select
              value={form.condition}
              onChange={(event) => updateField('condition', event.target.value)}
            >
              {CONDITIONS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="form-grid-2">
          <label>
            <span>阈值</span>
            <input
              value={form.threshold}
              onChange={(event) => updateField('threshold', event.target.value)}
              step="0.01"
              type="number"
            />
          </label>

          <label>
            <span>冷却分钟</span>
            <input
              value={form.cooldown_minutes}
              min="1"
              onChange={(event) => updateField('cooldown_minutes', event.target.value)}
              type="number"
            />
          </label>
        </div>

        <div className="channel-picker" aria-label="通知渠道">
          {CHANNELS.map((channel) => (
            <label key={channel.value}>
              <input
                checked={form.channels.includes(channel.value)}
                onChange={() => toggleChannel(channel.value)}
                type="checkbox"
              />
              <span>{channel.label}</span>
            </label>
          ))}
        </div>

        {form.channels.includes('wechat') && !wechatBound && (
          <p className="form-hint">当前用户还没有绑定公众号，保存后微信通道会记录为未送达。</p>
        )}

        <div className="alert-config-actions">
          <button type="button" onClick={onCancel}>
            <X size={16} />
            取消
          </button>
          <button type="submit">
            <Check size={16} />
            保存规则
          </button>
        </div>
      </form>
    </section>
  )
}
