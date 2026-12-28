import React, { useEffect, useState } from 'react';

const EXTRA_SLOTS = ['GM-01', 'GM-02', 'GM-03', 'GM-04', 'GM-05', 'GQ-01', 'OR-01', 'OA-01'];

export default function PublicAI({ onNotice }) {
  const [pool, setPool] = useState(null);
  const [inputs, setInputs] = useState({});
  const [projects, setProjects] = useState({});
  const [models, setModels] = useState({});
  const [editing, setEditing] = useState(null);
  const [inlineMsg, setInlineMsg] = useState(null);

  const loadPool = async () => {
    try {
      const r = await fetch('/api/public-ai/status', { cache: 'no-store' });
      if (r.ok) setPool(await r.json());
    } catch (_) {}
  };

  useEffect(() => {
    loadPool();
  }, []);

  const csrf = pool?.csrf_token || '';

  const callApi = async (url, method, body) => {
    let token = pool?.csrf_token || '';
    if (!token) {
      try {
        const sr = await fetch('/api/public-ai/status', { cache: 'no-store' });
        if (sr.ok) {
          const sd = await sr.json();
          setPool(sd);
          token = sd.csrf_token || '';
        }
      } catch (_) {}
    }
    const doFetch = (tok) => fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-HTD-CSRF': tok },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    let res = await doFetch(token);
    if (res.status === 403) {
      try {
        const sr = await fetch('/api/public-ai/status', { cache: 'no-store' });
        if (sr.ok) {
          const sd = await sr.json();
          setPool(sd);
          if (sd.csrf_token) {
            token = sd.csrf_token;
            res = await doFetch(token);
          }
        }
      } catch (_) {}
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Lỗi thao tác');
    if (data.status) setPool((prev) => ({ ...data.status, csrf_token: prev?.csrf_token || token }));
    else await loadPool();
    return data;
  };

  const extra = pool?.extra_slots || {};

  return (
    <div className="card" style={{ marginTop: 14, borderColor: '#0ea5e9' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
        <div>
          <h3 style={{ margin: 0, color: '#38bdf8' }}>Nguồn AI Công Khai Mở Rộng (Gemini · Groq · OpenRouter · OpenAI Grant)</h3>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>
            Thứ tự AUTO: {(pool?.auto_order || []).join(' → ')} · Mặc định tắt cho đến khi xác nhận gói miễn phí (OA-01 luôn loại khỏi AUTO).
          </div>
        </div>
        <button className="btn" onClick={loadPool}>Làm mới số liệu</button>
      </div>
      {inlineMsg && (
        <div style={{ marginBottom: 10, padding: '6px 10px', borderRadius: 6, fontSize: 12, background: inlineMsg.ok ? 'rgba(16,185,129,0.12)' : 'rgba(248,113,113,0.12)', color: inlineMsg.ok ? '#34d399' : '#f87171', border: `1px solid ${inlineMsg.ok ? '#10b981' : '#ef4444'}` }}>
          {inlineMsg.text}
        </div>
      )}

      <table className="table">
        <thead>
          <tr>
            <th>Vị trí / Nguồn</th>
            <th>Project / Model</th>
            <th>Nhóm hạn mức</th>
            <th>24h Trượt (HTD)</th>
            <th>Trạng thái</th>
            <th>Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {EXTRA_SLOTS.map((slot) => {
            const info = extra[slot] || {};
            const isOpenAI = slot === 'OA-01';
            return (
              <tr key={slot}>
                <td>
                  <strong>{slot}</strong> ({info.provider || '-'})
                  {isOpenAI && <div style={{ fontSize: 11, color: '#fbbf24' }}>Loại khỏi AUTO · Chỉ chọn riêng khi có grant credit</div>}
                </td>
                <td>
                  <div style={{ fontSize: 12 }}><code>{info.model || '-'}</code></div>
                  {info.provider === 'GEMINI' && (
                    <input
                      className="input"
                      style={{ width: 150, padding: '4px 6px', marginTop: 4, fontSize: 11 }}
                      placeholder="GCP Project ID"
                      value={projects[slot] ?? (info.project_id || '')}
                      onChange={(e) => setProjects((p) => ({ ...p, [slot]: e.target.value }))}
                    />
                  )}
                </td>
                <td style={{ fontSize: 11, color: 'var(--muted)' }}>{info.quota_group || '-'}</td>
                <td style={{ fontSize: 12 }}>
                  Gửi: {info.sent_24h ?? 0} · Còn: {info.remaining_24h ?? '—'}/{info.rpd_limit ?? '-'}
                  <div style={{ fontSize: 10, color: 'var(--muted)' }}>{info.metering_source}</div>
                </td>
                <td>
                  <span className={`pill ${!info.blocked ? 'ok' : info.blocked === 'NO_KEY' ? '' : 'warn'}`}>
                    {info.blocked || 'Sẵn sàng'}
                  </span>
                </td>
                <td>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    {(!info.has_key || editing === slot) ? (
                      <>
                        <input
                          type="password"
                          autoComplete="new-password"
                          className="input"
                          style={{ width: 130, padding: '4px 7px' }}
                          placeholder="Nhập khóa..."
                          value={inputs[slot] || ''}
                          onChange={(e) => setInputs((p) => ({ ...p, [slot]: e.target.value }))}
                          onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.nextElementSibling?.click(); }}
                        />
                        <button className="btn primary" onClick={async () => {
                          const keyVal = (inputs[slot] || '').trim();
                          if (!info.has_key && !keyVal) {
                            const msg = `Vui lòng nhập khóa cho ${slot} trước khi lưu.`;
                            setInlineMsg({ ok: false, text: msg });
                            if (onNotice) onNotice(msg);
                            return;
                          }
                          try {
                            await callApi(`/api/public-ai/slots/${slot}`, 'PUT', {
                              key: keyVal || undefined,
                              project_id: projects[slot] !== undefined ? projects[slot] : undefined,
                              model: models[slot] !== undefined ? models[slot] : undefined,
                            });
                            setInputs((p) => ({ ...p, [slot]: '' }));
                            setEditing(null);
                            const msg = `Đã lưu cấu hình ${slot} (tắt mặc định cho đến khi xác nhận).`;
                            setInlineMsg({ ok: true, text: msg });
                            if (onNotice) onNotice(msg);
                          } catch (e) {
                            setInlineMsg({ ok: false, text: e.message });
                            if (onNotice) onNotice(e.message);
                          }
                        }}>Lưu</button>
                      </>
                    ) : (
                      <>
                        <button className="btn" onClick={() => setEditing(slot)}>Thay</button>
                        <button className="btn" onClick={async () => {
                          const msg = isOpenAI
                            ? 'Xác nhận tổ chức có OpenAI grant credit hợp lệ và FREE_ONLY cho phép (vẫn loại khỏi AUTO)?'
                            : `Xác nhận ${slot} là gói Free hợp lệ và bật sử dụng?`;
                          if (!info.enabled && !window.confirm(msg)) return;
                          try {
                            await callApi(`/api/public-ai/slots/${slot}/state`, 'POST', {
                              confirmed_free: true,
                              enabled: !info.enabled,
                            });
                          } catch (e) { if (onNotice) onNotice(e.message); }
                        }}>{info.enabled ? 'Tắt' : 'Xác nhận & Bật'}</button>
                        <button className="btn danger" onClick={async () => {
                          if (!window.confirm(`Xóa khóa ${slot}?`)) return;
                          try { await callApi(`/api/public-ai/slots/${slot}`, 'DELETE'); } catch (e) { if (onNotice) onNotice(e.message); }
                        }}>Xóa</button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
