import React, { useEffect, useState } from 'react';

const SLOTS = Array.from({ length: 10 }, (_, i) => `A6-${String(i + 1).padStart(2, '0')}`);

const STATUS_LABELS = {
  NO_KEY: 'Chưa có khóa',
  VAULT_ERROR: 'Lỗi kho khóa',
  DUPLICATE_KEY: 'Trùng khóa',
  MANUAL_PAUSE: 'Tạm dừng thủ công',
  SLOT_PAUSED: 'Tạm dừng đến 23h',
  REQUEST_CAP: 'Hết 100 lượt/ngày',
  ATTEMPT_CAP: 'Hết 300 lần thử',
  TOKEN_CAP: 'Hết hạn mức token',
};

export default function A6ApiPanel({ onNotice }) {
  const [status, setStatus] = useState(null);
  const [keyInputs, setKeyInputs] = useState({});
  const [editingSlot, setEditingSlot] = useState(null);
  const [showBatch, setShowBatch] = useState(false);
  const [batchLines, setBatchLines] = useState('');
  const [batchError, setBatchError] = useState('');
  const [confirmFreeShared, setConfirmFreeShared] = useState(false);
  const [rowError, setRowError] = useState({});

  const loadStatus = async () => {
    try {
      const r = await fetch('/api/a6api/status', { cache: 'no-store' });
      if (r.ok) {
        setStatus(await r.json());
      }
    } catch (_) {}
  };

  useEffect(() => {
    loadStatus();
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    let ws;
    try {
      ws = new WebSocket(`${proto}//${window.location.host}/ws`);
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data);
          if (msg.type === 'a6api_status') loadStatus();
        } catch (_) {}
      };
    } catch (_) {}
    return () => {
      if (ws) ws.close();
    };
  }, []);

  const csrf = status?.csrf_token || '';

  const callAdmin = async (url, method, body) => {
    let token = status?.csrf_token || '';
    if (!token) {
      try {
        const sr = await fetch('/api/a6api/status', { cache: 'no-store' });
        if (sr.ok) {
          const sd = await sr.json();
          setStatus(sd);
          token = sd.csrf_token || '';
        }
      } catch (_) {}
    }
    const doFetch = (tok) => fetch(url, {
      method,
      headers: {
        'Content-Type': 'application/json',
        'X-HTD-CSRF': tok,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    let res = await doFetch(token);
    if (res.status === 403) {
      try {
        const sr = await fetch('/api/a6api/status', { cache: 'no-store' });
        if (sr.ok) {
          const sd = await sr.json();
          setStatus(sd);
          if (sd.csrf_token) {
            token = sd.csrf_token;
            res = await doFetch(token);
          }
        }
      } catch (_) {}
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || 'Lỗi thao tác'));
    }
    if (data.status) setStatus((prev) => ({ ...data.status, csrf_token: prev?.csrf_token || token }));
    else await loadStatus();
    return data;
  };

  const handleSaveSlot = async (slot, isReplace) => {
    const val = (keyInputs[slot] || '').trim();
    if (!val) {
      setRowError((prev) => ({ ...prev, [slot]: 'Vui lòng nhập khóa.' }));
      return;
    }
    if (isReplace && !window.confirm(`Xác nhận thay khóa mới cho vị trí ${slot}?`)) return;
    try {
      setRowError((prev) => ({ ...prev, [slot]: '' }));
      await callAdmin(`/api/a6api/keys/${slot}`, 'PUT', { key: val });
      setKeyInputs((prev) => ({ ...prev, [slot]: '' }));
      setEditingSlot(null);
      if (onNotice) onNotice(`Đã lưu khóa vào ${slot} (Windows Credential Manager).`);
    } catch (err) {
      setRowError((prev) => ({ ...prev, [slot]: err.message }));
    }
  };

  const handleDeleteSlot = async (slot) => {
    if (!window.confirm(`Xác nhận xóa khóa tại ${slot}? Lịch sử lượt dùng trong ngày vẫn được giữ lại.`)) return;
    try {
      await callAdmin(`/api/a6api/keys/${slot}`, 'DELETE');
      setKeyInputs((prev) => ({ ...prev, [slot]: '' }));
      if (onNotice) onNotice(`Đã xóa khóa tại ${slot} khỏi máy.`);
    } catch (err) {
      setRowError((prev) => ({ ...prev, [slot]: err.message }));
    }
  };

  const handlePauseToggle = async (slot, isPaused) => {
    try {
      await callAdmin(`/api/a6api/keys/${slot}/${isPaused ? 'resume' : 'pause'}`, 'POST', {});
      if (onNotice) onNotice(`${slot}: ${isPaused ? 'Đã dùng lại' : 'Đã tạm dừng'}.`);
    } catch (err) {
      setRowError((prev) => ({ ...prev, [slot]: err.message }));
    }
  };

  const handleProbe = async (slot) => {
    if (!window.confirm(`Thử kết nối ${slot} sẽ gửi 1 yêu cầu với dữ liệu giả và có thể tốn 1 lượt trong 100 lượt/ngày. Tiếp tục?`)) return;
    try {
      const res = await callAdmin(`/api/a6api/keys/${slot}/probe`, 'POST', { confirmed: true });
      if (onNotice) onNotice(`Thử ${slot}: ${JSON.stringify(res.probe_result)}`);
    } catch (err) {
      setRowError((prev) => ({ ...prev, [slot]: err.message }));
    }
  };

  const handleBatchSave = async () => {
    const lines = batchLines.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    if (lines.length === 0) {
      setBatchError('Chưa có dòng khóa nào.');
      return;
    }
    if (lines.length > 10) {
      setBatchError(`Vượt quá 10 dòng (${lines.length} dòng).`);
      return;
    }
    try {
      setBatchError('');
      const res = await callAdmin('/api/a6api/keys/batch', 'POST', { keys: lines });
      setBatchLines('');
      setShowBatch(false);
      if (onNotice) onNotice(`Đã lưu hàng loạt vào: ${(res.saved_slots || []).join(', ')}`);
    } catch (err) {
      setBatchError(err.message);
    }
  };

  const handleToggleEnabled = async () => {
    const nextVal = !status?.enabled;
    if (nextVal && !confirmFreeShared) {
      if (onNotice) onNotice('Vui lòng tick xác nhận khóa Free dùng chung trước khi bật gửi ngoài.');
      return;
    }
    try {
      await callAdmin('/api/a6api/enabled', 'POST', { enabled: nextVal, confirmed_free_shared: confirmFreeShared });
      if (onNotice) onNotice(nextVal ? 'Đã bật tạo nháp A6API (công khai).' : 'Đã tắt gửi ngoài — Đang dùng Local.');
    } catch (err) {
      if (onNotice) onNotice(`Không thể bật A6API: ${err.message}`);
    }
  };

  const bySlot = status?.by_slot || {};
  const availableSlotsCount = SLOTS.filter((s) => (bySlot[s]?.available || 0) > 0).length;
  const parsedBatchLines = batchLines.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  const emptySlots = SLOTS.filter((s) => !bySlot[s]?.has_key);

  return (
    <div className="card" style={{ marginTop: 14, borderColor: '#0284c7' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
        <div>
          <h3 style={{ margin: 0, color: '#38bdf8' }}>A6API — Quản lý 10 khóa dùng chung (SHARED_SEQUENTIAL)</h3>
          <div style={{ fontSize: 12, color: 'var(--muted)' }}>
            {status?.metering_note || 'Ước tính theo lượt dùng trong HTD Office'} · Đặt lại: {status?.reset_time_vn || '23:00 VN'}
            {status?.updated_at ? ` · Cập nhật: ${new Date(status.updated_at).toLocaleTimeString('vi-VN')}` : ''}
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button className="btn" onClick={() => setShowBatch((v) => !v)}>Nhập nhiều khóa</button>
          <button className="btn primary" onClick={loadStatus}>Làm mới số liệu</button>
        </div>
      </div>

      <div className="grid-4" style={{ marginBottom: 12 }}>
        <div className="card" style={{ padding: 12 }}>
          <div className="card-title">Khóa đã lưu / Khả dụng</div>
          <div className="kpi-val" style={{ fontSize: 20 }}>{status?.key_count ?? 0}/10 · {availableSlotsCount} sẵn sàng</div>
        </div>
        <div className="card" style={{ padding: 12 }}>
          <div className="card-title">Tổng lượt còn lại / Hạn mức</div>
          <div className="kpi-val" style={{ fontSize: 20, color: '#34d399' }}>{status?.available ?? 0} / {status?.cap ?? 0}</div>
        </div>
        <div className="card" style={{ padding: 12 }}>
          <div className="card-title">Khóa dự kiến dùng tiếp</div>
          <div className="kpi-val" style={{ fontSize: 20, color: '#fbbf24' }}>{status?.next_slot || '—'}</div>
        </div>
        <div className="card" style={{ padding: 12 }}>
          <div className="card-title">Trạng thái gọi ngoài</div>
          <div className="kpi-val" style={{ fontSize: 18, color: status?.enabled ? '#34d399' : '#94a3b8' }}>
            {status?.enabled ? 'Đang bật A6API' : 'Đang dùng Local'}
          </div>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, padding: '10px 12px', borderRadius: 8, background: '#071226', border: '1px solid var(--border)', marginBottom: 12 }}>
        <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
          <input type="checkbox" checked={confirmFreeShared} onChange={(e) => setConfirmFreeShared(e.target.checked)} />
          Tôi xác nhận các khóa đã lưu là khóa Free hợp lệ của HTD được phép dùng chung cho nội dung công khai.
        </label>
        <button className={`btn ${status?.enabled ? 'danger' : 'success'}`} onClick={handleToggleEnabled}>
          {status?.enabled ? 'Tắt gửi ngoài (Về Local)' : 'Bật tạo nháp A6API'}
        </button>
      </div>

      {showBatch && (
        <div style={{ padding: 12, borderRadius: 8, background: '#020617', border: '1px solid var(--accent)', marginBottom: 12 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
            <strong>Nhập nhiều khóa (Tối đa 10 dòng, tự che nội dung & điền vào ô trống)</strong>
            <button className="btn" onClick={() => { setBatchLines(''); setBatchError(''); setShowBatch(false); }}>Hủy</button>
          </div>
          <textarea
            className="textarea"
            style={{ WebkitTextSecurity: 'disc', fontFamily: 'monospace' }}
            placeholder="Dán mỗi dòng một khóa (tối đa 10 dòng)..."
            value={batchLines}
            onChange={(e) => setBatchLines(e.target.value)}
          />
          <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 6 }}>
            Số dòng đã nhập: {parsedBatchLines.length} · Vị trí trống hiện có: {emptySlots.length} ({emptySlots.slice(0, parsedBatchLines.length).join(', ') || 'Không đủ chỗ'})
          </div>
          {batchError && <div style={{ color: '#f87171', fontSize: 12, marginTop: 4 }}>Lỗi: {batchError}</div>}
          <div style={{ marginTop: 8 }}>
            <button className="btn primary" onClick={handleBatchSave}>Lưu hàng loạt</button>
          </div>
        </div>
      )}

      <table className="table">
        <thead>
          <tr>
            <th>Vị trí</th>
            <th>Trạng thái</th>
            <th>Lượt còn lại</th>
            <th>Giữ chỗ / Thử</th>
            <th>Chi tiết</th>
            <th>Thao tác</th>
          </tr>
        </thead>
        <tbody>
          {SLOTS.map((slot) => {
            const info = bySlot[slot] || { blocked: 'NO_KEY', available: 0, attempts: 0 };
            const isNext = status?.next_slot === slot;
            const hasKey = info.has_key;
            const isPaused = info.blocked === 'MANUAL_PAUSE' || info.blocked === 'SLOT_PAUSED';
            const remainingText = hasKey && info.remaining !== undefined ? `${info.remaining}/100 lượt còn lại` : '—';
            const pct = hasKey && info.remaining !== undefined ? Math.max(0, Math.min(100, info.remaining)) : 0;
            const statusText = info.blocked ? (STATUS_LABELS[info.blocked] || info.blocked) : 'Sẵn sàng';

            return (
              <tr key={slot} style={isNext ? { background: 'rgba(14,165,233,0.12)' } : undefined}>
                <td>
                  <strong>{slot}</strong>
                  {isNext && <span className="pill info" style={{ marginLeft: 6 }}>Dùng tiếp</span>}
                </td>
                <td>
                  <span className={`pill ${!info.blocked ? 'ok' : info.blocked === 'NO_KEY' ? '' : isPaused ? 'warn' : 'err'}`}>
                    {statusText}
                  </span>
                </td>
                <td style={{ minWidth: 160 }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>{remainingText}</div>
                  {hasKey && (
                    <div style={{ height: 5, background: '#1e293b', borderRadius: 4, marginTop: 4, overflow: 'hidden' }}>
                      <div style={{ width: `${pct}%`, height: '100%', background: info.available > 0 ? '#10b981' : '#f59e0b' }} />
                    </div>
                  )}
                </td>
                <td style={{ fontSize: 12 }}>
                  Giữ chỗ: {info.reserved ?? 0} · Thử: {info.attempts ?? 0}/300 · Khả dụng: {info.available ?? 0}
                </td>
                <td style={{ fontSize: 11, color: 'var(--muted)' }}>
                  {info.last_call_at ? `Gọi cuối: ${info.last_call_at}` : 'Chưa gọi'}
                  {info.last_error ? ` · Lỗi: ${info.last_error}` : ''}
                  {rowError[slot] && <div style={{ color: '#f87171' }}>{rowError[slot]}</div>}
                </td>
                <td>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                    {(!hasKey || editingSlot === slot) ? (
                      <>
                        <input
                          type="password"
                          autoComplete="new-password"
                          className="input"
                          style={{ width: 150, padding: '5px 8px' }}
                          placeholder="sk-..."
                          value={keyInputs[slot] || ''}
                          onChange={(e) => setKeyInputs((prev) => ({ ...prev, [slot]: e.target.value }))}
                          onKeyDown={(e) => { if (e.key === 'Enter') handleSaveSlot(slot, hasKey); }}
                        />
                        <button className="btn primary" onClick={() => handleSaveSlot(slot, hasKey)}>Lưu</button>
                        {editingSlot === slot && (
                          <button className="btn" onClick={() => { setEditingSlot(null); setKeyInputs((prev) => ({ ...prev, [slot]: '' })); }}>Hủy</button>
                        )}
                      </>
                    ) : (
                      <>
                        <button className="btn" onClick={() => setEditingSlot(slot)}>Thay</button>
                        <button className="btn" onClick={() => handlePauseToggle(slot, isPaused)}>
                          {isPaused ? 'Dùng lại' : 'Tạm dừng'}
                        </button>
                        <button className="btn" disabled={info.available <= 0} onClick={() => handleProbe(slot)}>
                          Thử kết nối
                        </button>
                        <button className="btn danger" onClick={() => handleDeleteSlot(slot)}>Xóa</button>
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
