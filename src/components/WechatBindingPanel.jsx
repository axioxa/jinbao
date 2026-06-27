import { BellRing, Link2, MessageSquareText, Radio, RefreshCw, Send, Unlink } from 'lucide-react'
import { useMemo, useState } from 'react'

export default function WechatBindingPanel({
  currentUserId,
  onCreateCode,
  onSimulateMessage,
  onTestPush,
  onUnbind,
  onUserChange,
  users = [],
  wechat,
}) {
  const binding = wechat?.binding
  const bindings = wechat?.bindings || []
  const ticket = wechat?.pending_ticket
  const notifications = wechat?.notifications || []
  const [openId, setOpenId] = useState('mock-openid-a')
  const [content, setContent] = useState('')

  const suggestedContent = useMemo(() => {
    if (!ticket?.code || ticket.status !== 'pending') return '绑定 '
    return `绑定 ${ticket.code}`
  }, [ticket])

  function fillBindMessage() {
    setContent(suggestedContent)
  }

  function submitSimulatedMessage(event) {
    event.preventDefault()
    if (!openId.trim() || !content.trim()) return
    onSimulateMessage({ open_id: openId.trim(), content: content.trim() })
  }

  return (
    <section className="wechat-panel">
      <div className="panel-head">
        <div>
          <p className="section-kicker">公众号通知</p>
          <h2>用户绑定与推送测试</h2>
        </div>
        <BellRing size={20} />
      </div>

      <div className="wechat-toolbar">
        <label>
          <span>当前用户</span>
          <select value={currentUserId} onChange={(event) => onUserChange(event.target.value)}>
            {users.map((user) => (
              <option key={user.id} value={user.id}>
                {user.name}
              </option>
            ))}
          </select>
        </label>
        <div className={binding ? 'wechat-state bound' : 'wechat-state'}>
          <Link2 size={16} />
          <span>{binding ? `已绑定 ${binding.openid}` : '未绑定公众号'}</span>
        </div>
      </div>

      <div className="wechat-bind-row">
        <div>
          <span>绑定码</span>
          <strong>{ticket?.status === 'pending' ? ticket.code : '未生成'}</strong>
          {ticket?.expires_at && <small>有效期至 {ticket.expires_at}</small>}
        </div>
        <div className="wechat-actions">
          <button type="button" onClick={onCreateCode}>
            <RefreshCw size={16} />
            生成
          </button>
          <button type="button" onClick={fillBindMessage}>
            <MessageSquareText size={16} />
            填入
          </button>
          <button type="button" disabled={!binding} onClick={onUnbind}>
            <Unlink size={16} />
            解绑
          </button>
          <button type="button" disabled={!binding} onClick={onTestPush}>
            <Radio size={16} />
            测试推送
          </button>
        </div>
      </div>

      <form className="wechat-simulator" onSubmit={submitSimulatedMessage}>
        <label>
          <span>模拟 openid</span>
          <input value={openId} onChange={(event) => setOpenId(event.target.value)} />
        </label>
        <label>
          <span>公众号消息</span>
          <input
            placeholder="绑定 A7K92F"
            value={content}
            onChange={(event) => setContent(event.target.value)}
          />
        </label>
        <button type="submit">
          <Send size={16} />
          模拟发送
        </button>
      </form>

      <div className="wechat-bindings-list">
        <span>已绑定用户</span>
        {bindings.length === 0 && <small>暂无绑定用户。</small>}
        {bindings.map((item) => (
          <article key={`${item.user_id}-${item.openid}`}>
            <strong>{item.name || item.user_id}</strong>
            <p>{item.openid}</p>
            <small>{item.bound_at}</small>
          </article>
        ))}
      </div>

      <div className="wechat-bindings-list">
        <span>公众号最近用户</span>
        {(wechat?.remote_users || []).length === 0 && (
          <small>{wechat?.remote_detail || '暂无服务器公众号消息。'}</small>
        )}
        {(wechat?.remote_users || []).slice(0, 4).map((item) => (
          <article key={`${item.openid}-${item.created_at}`}>
            <strong>{item.msg_type || 'message'}</strong>
            <p>{item.openid}</p>
            <small>
              {item.content || '无文本内容'} · {item.created_at}
            </small>
          </article>
        ))}
      </div>

      <div className="notification-list">
        {notifications.length === 0 && <span>暂无公众号推送记录。</span>}
        {notifications.slice(0, 4).map((item) => (
          <article key={item.id}>
            <strong>{item.subject}</strong>
            <p>{item.content}</p>
            <small>
              {item.status} · {item.recipient} · {item.created_at}
            </small>
          </article>
        ))}
      </div>
    </section>
  )
}
