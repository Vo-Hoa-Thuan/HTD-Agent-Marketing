import React, { useEffect, useState } from 'react';
import {
  Activity, BarChart3, Bot, CheckCircle2, Cpu, Database, FileText,
  Globe, Kanban, LayoutDashboard, Megaphone, Plug, Send, Settings,
  ShieldCheck, TrendingUp, Users, Box
} from 'lucide-react';
import Office3D from './components/Office3D.jsx';
import A6ApiPanel from './components/A6ApiPanel.jsx';

const NAV_ITEMS = [
  { id: 'overview', label: '1. Tổng quan', icon: LayoutDashboard },
  { id: 'office3d', label: '2. Văn phòng AI 3D', icon: Box },
  { id: 'agents', label: '3. Nhân viên AI', icon: Users },
  { id: 'dispatch', label: '4. Giao việc & Workflow', icon: Send },
  { id: 'kanban', label: '5. Kanban & Duyệt', icon: Kanban },
  { id: 'data', label: '6. Trung tâm dữ liệu', icon: Database },
  { id: 'website_seo', label: '7. Website SEO', icon: Globe },
  { id: 'content_seo', label: '8. Content SEO', icon: FileText },
  { id: 'social_media', label: '9. Social Media', icon: Megaphone },
  { id: 'growth', label: '10. Growth Marketing', icon: TrendingUp },
  { id: 'connectors', label: '11. Trung tâm kết nối', icon: Plug },
  { id: 'reports', label: '12. Báo cáo', icon: BarChart3 },
  { id: 'settings', label: '13. Cài đặt', icon: Settings },
  { id: 'resources', label: '14. Tài nguyên hệ thống', icon: Cpu },
];

export default function App() {
  const [tab, setTab] = useState('overview');
  const [enabled3D, setEnabled3D] = useState(true);
  const [ecoMode, setEcoMode] = useState(false);
  const [hideQaData, setHideQaData] = useState(false);
  const [connFilter, setConnFilter] = useState('ALL');
  const [selectedConnGuide, setSelectedConnGuide] = useState(null);
  const [gsheetIdInput, setGsheetIdInput] = useState('1hrEVbKHG9FwhbiQJkjG8h4bfus6-Y_w8F5Jwn6GYLRg');
  const [ga4PropInput, setGa4PropInput] = useState('');
  const [overview, setOverview] = useState(null);
  const [tasks, setTasks] = useState([]);
  const [approvals, setApprovals] = useState([]);
  const [connectors, setConnectors] = useState([]);
  const [manifest, setManifest] = useState([]);
  const [dataOverview, setDataOverview] = useState({ products: [], keywords: [], social_posts: [], sync_logs: [] });
  const [resources, setResources] = useState(null);
  const [reports, setReports] = useState({ daily_reports: [], audit_logs: [], error_logs: [] });
  const [workflows, setWorkflows] = useState({});
  const [appSettings, setAppSettings] = useState(null);
  const [workspaceOv, setWorkspaceOv] = useState(null);
  const [mcpInfo, setMcpInfo] = useState(null);

  const [goalInput, setGoalInput] = useState('');
  const [goalPriority, setGoalPriority] = useState('P1');
  const [notice, setNotice] = useState('');

  const fetchAll = async () => {
    try {
      const [ov, tk, ap, cn, mf, dt, rs, rp, wf, st, wso, mcpi] = await Promise.all([
        fetch('/api/dashboard/overview').then((r) => r.json()),
        fetch(`/api/tasks?include_qa=${!hideQaData}`).then((r) => r.json()),
        fetch(`/api/approvals?include_qa=${!hideQaData}`).then((r) => r.json()),
        fetch('/api/connectors').then((r) => r.json()),
        fetch('/api/data/manifest').then((r) => r.json()),
        fetch('/api/data/overview').then((r) => r.json()),
        fetch('/api/system/resources').then((r) => r.json()),
        fetch('/api/reports').then((r) => r.json()),
        fetch('/api/workflows').then((r) => r.json()),
        fetch('/api/settings').then((r) => r.json()),
        fetch('/api/workspace/overview').then((r) => r.json()),
        fetch('/mcp/info').then((r) => r.json()),
      ]);
      setOverview(ov);
      setTasks(tk.tasks || []);
      setApprovals(ap.approvals || []);
      setConnectors(cn.connectors || []);
      setManifest(mf.manifest || []);
      setDataOverview(dt);
      setResources(rs);
      setReports(rp);
      setWorkflows(wf.workflows || {});
      setAppSettings(st);
      setWorkspaceOv(wso);
      setMcpInfo(mcpi);
    } catch (e) {
      console.error('Fetch error:', e);
    }
  };

  useEffect(() => {
    fetchAll();
    const timer = setInterval(fetchAll, 5000);
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    let ws;
    try {
      ws = new WebSocket(`${proto}//${window.location.host}/ws`);
      ws.onmessage = () => fetchAll();
    } catch (_) {}
    return () => {
      clearInterval(timer);
      if (ws) ws.close();
    };
  }, [hideQaData]);

  const handleSubmitGoal = async (e) => {
    e.preventDefault();
    if (!goalInput.trim()) return;
    const res = await fetch('/api/tasks/goal', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ goal: goalInput, priority: goalPriority }),
    }).then((r) => r.json());
    setNotice(res.duplicate ? res.message : `Đã giao việc cho Marketing Director (${res.task_id})`);
    setGoalInput('');
    fetchAll();
  };

  const handleRunWorkflow = async (code) => {
    const res = await fetch(`/api/workflows/${code}/run`, { method: 'POST' }).then((r) => r.json());
    setNotice(`Đã kích hoạt Workflow: ${code}`);
    fetchAll();
  };

  const handleApproval = async (id, approve) => {
    await fetch(`/api/approvals/${id}/decide`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approve, note: approve ? 'Đã duyệt bởi Admin' : 'Từ chối' }),
    });
    setNotice(approve ? 'Đã phê duyệt tác vụ!' : 'Đã từ chối tác vụ.');
    fetchAll();
  };

  const handleRefreshConnectors = async () => {
    await fetch('/api/connectors/refresh', { method: 'POST' });
    setNotice('Đã kiểm tra lại toàn bộ Connector.');
    fetchAll();
  };

  const agents = overview?.agents || [];
  const ollamaOk = resources?.ollama?.status === 'CONNECTED';

  const renderDeptView = (agentId, title) => {
    const deptTasks = tasks.filter((t) => t.assigned_agent_id === agentId);
    return (
      <div className="card">
        <h3 style={{ marginTop: 0 }}>{title}</h3>
        <p style={{ color: 'var(--muted)', fontSize: 13 }}>
          Danh sách nhiệm vụ và kết quả thực tế từ Agent {agentId}.
        </p>
        {deptTasks.length === 0 ? (
          <div style={{ color: 'var(--muted)' }}>Chưa có dữ liệu nhiệm vụ cho bộ phận này.</div>
        ) : (
          <table className="table">
            <thead>
              <tr><th>Tiêu đề</th><th>Ưu tiên</th><th>Trạng thái</th><th>Kết quả</th></tr>
            </thead>
            <tbody>
              {deptTasks.map((t) => (
                <tr key={t.id}>
                  <td><strong>{t.title}</strong><div style={{ fontSize: 12, color: 'var(--muted)' }}>{t.description}</div></td>
                  <td><span className="pill info">{t.priority}</span></td>
                  <td><span className="pill">{t.status}</span></td>
                  <td style={{ maxWidth: 360 }}>{t.results?.[0]?.summary_vi || 'Chưa có dữ liệu'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    );
  };

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-badge">HTD</div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 14 }}>HTD AI OFFICE</div>
            <div style={{ fontSize: 11, color: '#38bdf8' }}>Marketing V1.0 · Việt Nam</div>
          </div>
        </div>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              className={`nav-btn ${tab === item.id ? 'active' : ''}`}
              onClick={() => setTab(item.id)}
            >
              <Icon size={16} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </aside>

      <div className="main">
        <header className="topbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="pill info">htd.net.vn</span>
            <span className="pill ok">FREE_ONLY · 0 VND</span>
            <span className={`pill ${ollamaOk ? 'ok' : 'err'}`}>
              Ollama: {ollamaOk ? 'CONNECTED (qwen3:4b)' : 'ERROR'}
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <button className="btn" onClick={() => setEcoMode((v) => !v)}>
              {ecoMode ? 'Eco: 15 FPS' : 'Chuẩn: 30 FPS'}
            </button>
            <button className="btn" onClick={() => setEnabled3D((v) => !v)}>
              {enabled3D ? 'Chế độ 3D: BẬT' : 'Chế độ 2D (Tiết kiệm)'}
            </button>
          </div>
        </header>

        <main className="content">
          {notice && (
            <div className="card" style={{ marginBottom: 14, borderColor: 'var(--accent)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>{notice}</span>
              <button className="btn" onClick={() => setNotice('')}>Đóng</button>
            </div>
          )}

          {tab === 'overview' && (
            <>
              <div className="grid-4">
                <div className="card">
                  <div className="card-title">Agent đang hoạt động</div>
                  <div className="kpi-val">{overview?.active_agents_count ?? 0} / {overview?.total_agents_count ?? 13}</div>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>Đang xử lý: {overview?.running_agents_count ?? 0}</div>
                </div>
                <div className="card">
                  <div className="card-title">Công việc (Chạy / Chờ duyệt)</div>
                  <div className="kpi-val">{overview?.tasks_running ?? 0} / {overview?.tasks_waiting_approval ?? 0}</div>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>Hoàn thành: {overview?.tasks_completed ?? 0} · Lỗi: {overview?.tasks_error ?? 0}</div>
                </div>
                <div className="card">
                  <div className="card-title">CPU / RAM / VRAM</div>
                  <div className="kpi-val">{resources ? `${resources.cpu_percent}%` : 'Chưa có dữ liệu'}</div>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                    RAM: {resources?.ram_used_gb ?? '-'}/{resources?.ram_total_gb ?? '-'} GB (Trống: {resources?.ram_available_gb ?? '-'} GB) · VRAM: {resources?.vram_used_mb ?? '-'}/{resources?.vram_total_mb ?? '-'} MB
                  </div>
                </div>
                <div className="card">
                  <div className="card-title">Chi phí API / MCP V2.0</div>
                  <div className="kpi-val">{resources ? `${resources.api_cost_vnd} VND` : '0 VND'}</div>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                    MCP Tools: {mcpInfo?.tools_count ?? 0} · Accounts: {workspaceOv?.accounts?.length ?? 0} · Cache Hits: {workspaceOv?.token_metrics_summary?.cache_hits ?? 0}
                  </div>
                </div>
              </div>

              <div className="card" style={{ marginBottom: 16 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}>
                  <h3 style={{ margin: 0 }}>Văn phòng AI Marketing 3D (Trạng thái Backend Thực tế)</h3>
                  <span className="pill">Đồng bộ thời gian thực qua WebSocket</span>
                </div>
                <Office3D agents={agents} enabled3D={enabled3D} ecoMode={ecoMode} ollamaOk={ollamaOk} onSelectAgent={() => setTab('agents')} />
              </div>
            </>
          )}

          {tab === 'office3d' && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Văn phòng AI 3D — HTD Việt Nam</h3>
              <Office3D agents={agents} enabled3D={enabled3D} ollamaOk={ollamaOk} onSelectAgent={() => setTab('agents')} />
            </div>
          )}

          {tab === 'agents' && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Quản lý Nhân sự AI (5 MVP Active + 8 Standby)</h3>
              <table className="table">
                <thead>
                  <tr><th>Mã</th><th>Chức vụ</th><th>Phòng</th><th>Model</th><th>Trạng thái thực</th><th>Nhiệm vụ hiện tại</th><th>Kích hoạt</th></tr>
                </thead>
                <tbody>
                  {agents.map((a) => (
                    <tr key={a.id}>
                      <td>{a.code}</td>
                      <td><strong>{a.title_vi}</strong><div style={{ fontSize: 11, color: 'var(--muted)' }}>{a.name}</div></td>
                      <td>{a.room_id}</td>
                      <td><code>{a.model_name}</code></td>
                      <td><span className={`pill ${a.runtime?.status === 'ERROR' ? 'err' : a.runtime?.status === 'RUNNING' ? 'info' : 'ok'}`}>{a.runtime?.status || 'IDLE'}</span></td>
                      <td>{a.runtime?.current_task_title || 'Chưa có dữ liệu'}</td>
                      <td>
                        <button className="btn" onClick={async () => { await fetch(`/api/agents/${a.id}/toggle`, { method: 'POST' }); fetchAll(); }}>
                          {a.is_mvp_active ? 'Đang bật' : 'Standby'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'dispatch' && (
            <div className="grid-2">
              <div className="card">
                <h3 style={{ marginTop: 0 }}>Giao việc cho Marketing Director</h3>
                <form onSubmit={handleSubmitGoal}>
                  <textarea
                    className="textarea"
                    placeholder="Nhập mục tiêu Marketing HTD (VD: Phân tích dữ liệu HTD hiện có về Android Box ô tô và Camera hành trình...)"
                    value={goalInput}
                    onChange={(e) => setGoalInput(e.target.value)}
                  />
                  <div style={{ display: 'flex', gap: 10, marginTop: 10 }}>
                    <select className="select" style={{ width: 140 }} value={goalPriority} onChange={(e) => setGoalPriority(e.target.value)}>
                      <option value="P0">Ưu tiên P0</option>
                      <option value="P1">Ưu tiên P1</option>
                      <option value="P2">Ưu tiên P2</option>
                    </select>
                    <button type="submit" className="btn primary">Gửi Marketing Director</button>
                  </div>
                </form>
              </div>
              <div className="card">
                <h3 style={{ marginTop: 0 }}>5 Workflow Marketing Thực tế</h3>
                {Object.entries(workflows).map(([code, wf]) => (
                  <div key={code} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '8px 0', borderBottom: '1px solid #1e293b' }}>
                    <div>
                      <strong>{wf.name}</strong>
                      <div style={{ fontSize: 12, color: 'var(--muted)' }}>{code} · {wf.priority}</div>
                    </div>
                    <button className="btn primary" onClick={() => handleRunWorkflow(code)}>Chạy</button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === 'kanban' && (
            <div className="grid-2">
              <div className="card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <h3 style={{ marginTop: 0 }}>Hàng đợi Phê duyệt (FAIL_CLOSED)</h3>
                  <label style={{ fontSize: 12, display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                    <input type="checkbox" checked={hideQaData} onChange={(e) => setHideQaData(e.target.checked)} />
                    Ẩn dữ liệu QA Test
                  </label>
                </div>
                {approvals.length === 0 ? <div style={{ color: 'var(--muted)' }}>Chưa có yêu cầu cần duyệt.</div> : approvals.map((ap) => (
                  <div key={ap.id} style={{ padding: 12, border: '1px solid var(--border)', borderRadius: 8, marginBottom: 10 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <strong>{ap.action_type}</strong>
                      <span className={`pill ${ap.status === 'PENDING' ? 'warn' : ap.status === 'APPROVED' ? 'ok' : 'err'}`}>{ap.status}</span>
                    </div>
                    <p style={{ fontSize: 13 }}>{ap.payload_summary}</p>
                    {ap.status === 'PENDING' && (
                      <div style={{ display: 'flex', gap: 8 }}>
                        <button className="btn success" onClick={() => handleApproval(ap.id, true)}>Phê duyệt thực thi</button>
                        <button className="btn danger" onClick={() => handleApproval(ap.id, false)}>Từ chối</button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <div className="card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <h3 style={{ marginTop: 0 }}>Danh sách Công việc ({tasks.length})</h3>
                  <button className="btn" onClick={async () => { await fetch('/api/tasks/recover', { method: 'POST' }); fetchAll(); }}>Phục hồi Task lỗi</button>
                </div>
                {tasks.map((t) => (
                  <div key={t.id} style={{ padding: 10, borderBottom: '1px solid #1e293b' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <strong>{t.title}</strong>
                      <span className="pill">{t.status}</span>
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--muted)' }}>{t.assigned_agent_id} · {t.priority}</div>
                    {t.results?.[0]?.summary_vi && (
                      <div style={{ fontSize: 12, marginTop: 6, color: '#cbd5e1' }}>{t.results[0].summary_vi}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === 'data' && (
            <>
              <div className="card" style={{ marginBottom: 16 }}>
                <h3 style={{ marginTop: 0 }}>HTD Data Manifest (READ_ONLY)</h3>
                <table className="table">
                  <thead><tr><th>Nguồn</th><th>Sở hữu</th><th>Trạng thái</th><th>Đồng bộ</th><th>Hành động</th></tr></thead>
                  <tbody>
                    {manifest.map((m) => (
                      <tr key={m.source_name}>
                        <td><strong>{m.source_name}</strong><div style={{ fontSize: 11, color: 'var(--muted)' }}>{m.path}</div></td>
                        <td>{m.owner}</td>
                        <td><span className={`pill ${m.access_status === 'READ_ONLY' ? 'ok' : 'warn'}`}>{m.access_status}</span></td>
                        <td>{m.sync_status}</td>
                        <td style={{ fontSize: 12 }}>{m.user_action || 'Sẵn sàng'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="grid-2">
                <div className="card">
                  <h3 style={{ marginTop: 0 }}>Sản phẩm đã import ({dataOverview.products.length})</h3>
                  {dataOverview.products.length === 0 ? <div style={{ color: 'var(--muted)' }}>Chưa có dữ liệu sản phẩm.</div> : (
                    <table className="table"><thead><tr><th>Tên</th><th>Danh mục</th><th>Giá (VND)</th></tr></thead><tbody>
                      {dataOverview.products.map((p) => <tr key={p.id}><td>{p.name}</td><td>{p.category}</td><td>{p.price_vnd ? p.price_vnd.toLocaleString() : 'Chưa có dữ liệu'}</td></tr>)}
                    </tbody></table>
                  )}
                </div>
                <div className="card">
                  <h3 style={{ marginTop: 0 }}>Từ khóa SEO ({dataOverview.keywords.length})</h3>
                  {dataOverview.keywords.length === 0 ? <div style={{ color: 'var(--muted)' }}>Chưa có dữ liệu từ khóa.</div> : (
                    <table className="table"><thead><tr><th>Từ khóa</th><th>Volume</th><th>Nguồn</th></tr></thead><tbody>
                      {dataOverview.keywords.map((k) => <tr key={k.id}><td>{k.keyword}</td><td>{k.volume ?? 'Chưa có dữ liệu'}</td><td>{k.source_name}</td></tr>)}
                    </tbody></table>
                  )}
                </div>
              </div>
            </>
          )}

          {tab === 'website_seo' && renderDeptView('agent_02_website_seo', 'Website SEO Manager (htd.net.vn · WordPress + WooCommerce + Rank Math)')}
          {tab === 'content_seo' && renderDeptView('agent_03_content_seo', 'Content SEO Manager (Từ khóa, Intent, Cannibalization, Content Brief)')}
          {tab === 'social_media' && renderDeptView('agent_04_social_media', 'Social Media Manager (Facebook, YouTube, TikTok, Shopee)')}
          {tab === 'growth' && renderDeptView('agent_05_growth', 'Growth Marketing Manager (Đối thủ, Backlink, Keyword Gap)')}

          {tab === 'connectors' && (() => {
            const connectedCount = connectors.filter((c) => c.status === 'CONNECTED' || c.status === 'READ_ONLY').length;
            const needAuthCount = connectors.filter((c) => c.status === 'AUTH_REQUIRED' || c.status === 'NOT_CONNECTED').length;
            const filteredConns = connFilter === 'ALL'
              ? connectors
              : connFilter === 'ACTIVE'
              ? connectors.filter((c) => c.status === 'CONNECTED' || c.status === 'READ_ONLY')
              : connectors.filter((c) => c.status === 'AUTH_REQUIRED' || c.status === 'NOT_CONNECTED');

            const CONNECTOR_GUIDES = {
              google_sheets: '1) Tạo OAuth Client JSON (Desktop/Web) trên Google Cloud (không bật Billing). 2) Lưu file JSON vào máy và điền đường dẫn vào GOOGLE_OAUTH_CLIENT_PATH trong file .env. 3) Khởi động lại Backend và bấm "Xác thực Google OAuth".',
              google_drive: 'Dùng chung Google OAuth 2.0 với quyền drive.readonly. Sau khi xác thực OAuth, hệ thống tự đọc metadata thư mục được chia sẻ.',
              gsc: 'Dùng chung Google OAuth 2.0 (scope webmasters.readonly) với tài khoản Google có quyền xem Search Console của https://htd.net.vn/.',
              ga4: 'Dùng chung Google OAuth 2.0 (scope analytics.readonly) + nhập GA4 Property ID của htd.net.vn.',
              woocommerce: 'Vào WP Admin htd.net.vn -> WooCommerce -> Settings -> Advanced -> REST API -> Tạo Key quyền Read (chỉ đọc), lưu vào Windows Credential Manager hoặc .env.',
              youtube_data: 'Hiện đã có 755 video qua CSV Snapshot. Nếu muốn live: tạo YouTube Data API v3 Key miễn phí trên Google Cloud.',
              facebook_graph: 'Tạo App trên Meta for Developers -> lấy Page Access Token (quyền pages_read_engagement) cho Fanpage HTD.',
              tiktok: 'Đăng ký TikTok for Developers (Login Kit / Display API) cho @congngheoto26.',
              shopee: 'Đăng ký Shopee Open Platform (Partner ID & Shop Authorization).',
              gemini: 'Tạo API Key miễn phí tại Google AI Studio (Free Tier) và điền vào GEMINI_API_KEY trong .env (không bật Billing).',
              chatgpt: 'Chế độ MANUAL_HANDOFF: sao chép gói prompt từ API /api/router/chatgpt-handoff dán vào ChatGPT Business UI.',
            };

            return (
              <>
                <div className="grid-4" style={{ marginBottom: 14 }}>
                  <div className="card">
                    <div className="card-title">Đang hoạt động (Connected / Read-Only)</div>
                    <div className="kpi-val" style={{ color: '#34d399' }}>{connectedCount} / {connectors.length}</div>
                  </div>
                  <div className="card">
                    <div className="card-title">Chờ xác thực / Chưa kết nối</div>
                    <div className="kpi-val" style={{ color: '#fbbf24' }}>{needAuthCount}</div>
                  </div>
                  <div className="card">
                    <div className="card-title">Chính sách chi phí</div>
                    <div className="kpi-val" style={{ fontSize: 20, color: '#38bdf8' }}>FREE_ONLY · 0 VND</div>
                  </div>
                </div>

                <div className="card" style={{ marginBottom: 14 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12, gap: 8, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      <h3 style={{ margin: '0 10px 0 0' }}>Trung tâm Kết nối ({filteredConns.length})</h3>
                      <button className={`btn ${connFilter === 'ALL' ? 'primary' : ''}`} onClick={() => setConnFilter('ALL')}>Tất cả</button>
                      <button className={`btn ${connFilter === 'ACTIVE' ? 'primary' : ''}`} onClick={() => setConnFilter('ACTIVE')}>Đang chạy</button>
                      <button className={`btn ${connFilter === 'NEED_AUTH' ? 'primary' : ''}`} onClick={() => setConnFilter('NEED_AUTH')}>Cần cấu hình</button>
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      <button className="btn" onClick={async () => {
                        const r = await fetch('/api/connectors/google/oauth-url').then((x) => x.json());
                        if (r.auth_url) { window.open(r.auth_url, '_blank'); }
                        else { setNotice(r.message || `Google OAuth: ${r.status}`); }
                      }}>Xác thực Google OAuth</button>
                      <button className="btn" onClick={async () => {
                        const r = await fetch('/api/connectors/wordpress/sync', { method: 'POST' }).then((x) => x.json());
                        setNotice(`WordPress htd.net.vn (READ_ONLY): ${r.status} · Đã đọc ${r.posts_read ?? 0} bài`);
                        fetchAll();
                      }}>Đọc WordPress htd.net.vn</button>
                      <button className="btn primary" onClick={handleRefreshConnectors}>Kiểm tra Health Check</button>
                    </div>
                  </div>

                  {selectedConnGuide && (
                    <div style={{ padding: 12, marginBottom: 12, borderRadius: 8, background: '#071226', border: '1px solid var(--accent)' }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                        <strong style={{ color: '#38bdf8' }}>Hướng dẫn kết nối: {selectedConnGuide.name}</strong>
                        <button className="btn" onClick={() => setSelectedConnGuide(null)}>Đóng</button>
                      </div>
                      <div style={{ fontSize: 13, color: '#e2e8f0', lineHeight: 1.5 }}>
                        {CONNECTOR_GUIDES[selectedConnGuide.id] || selectedConnGuide.config_notes || 'Xem chi tiết trong CONNECTION_MATRIX.md'}
                      </div>
                      {selectedConnGuide.id === 'google_sheets' && (
                        <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                          <input className="input" value={gsheetIdInput} onChange={(e) => setGsheetIdInput(e.target.value)} placeholder="Google Spreadsheet ID" />
                          <button className="btn primary" onClick={async () => {
                            const r = await fetch(`/api/connectors/google/sync?spreadsheet_id=${encodeURIComponent(gsheetIdInput)}`, { method: 'POST' }).then((x) => x.json());
                            setNotice(`Google Sheets Sync: ${r.status} ${r.message || ''}`);
                            fetchAll();
                          }}>Test Sync READ_ONLY</button>
                        </div>
                      )}
                      {selectedConnGuide.id === 'ga4' && (
                        <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                          <input className="input" value={ga4PropInput} onChange={(e) => setGa4PropInput(e.target.value)} placeholder="Nhập GA4 Property ID (VD: 123456789)" />
                          <button className="btn primary" onClick={async () => {
                            if (!ga4PropInput.trim()) return;
                            const r = await fetch(`/api/connectors/ga4/sync?property_id=${encodeURIComponent(ga4PropInput)}`, { method: 'POST' }).then((x) => x.json());
                            setNotice(`GA4 Sync: ${r.status} ${r.message || ''}`);
                            fetchAll();
                          }}>Test GA4 READ_ONLY</button>
                        </div>
                      )}
                    </div>
                  )}

                  <table className="table">
                    <thead><tr><th>Kết nối</th><th>Nhóm</th><th>Chế độ</th><th>Trạng thái</th><th>Ghi chú</th><th>Thao tác</th></tr></thead>
                    <tbody>
                      {filteredConns.map((c) => (
                        <tr key={c.id}>
                          <td><strong>{c.name}</strong></td>
                          <td>{c.category}</td>
                          <td><code>{c.mode}</code></td>
                          <td><span className={`pill ${c.status === 'CONNECTED' ? 'ok' : c.status === 'READ_ONLY' ? 'info' : c.status === 'ERROR' ? 'err' : 'warn'}`}>{c.status}</span></td>
                          <td style={{ fontSize: 12, color: 'var(--muted)', maxWidth: 320 }}>{c.last_error || c.config_notes}</td>
                          <td>
                            <button className="btn" onClick={() => setSelectedConnGuide(c)}>Hướng dẫn</button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <A6ApiPanel onNotice={setNotice} />
              </>
            );
          })()}

          {tab === 'reports' && (
            <div className="grid-2">
              <div className="card">
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 10 }}>
                  <h3 style={{ marginTop: 0 }}>Báo cáo Hàng ngày (17:15)</h3>
                  <button className="btn primary" onClick={async () => { await fetch('/api/reports/daily', { method: 'POST' }); fetchAll(); }}>Tạo báo cáo ngay</button>
                </div>
                {reports.daily_reports.length === 0 ? <div style={{ color: 'var(--muted)' }}>Chưa có báo cáo.</div> : reports.daily_reports.map((r) => (
                  <pre key={r.id} style={{ background: '#020617', padding: 12, borderRadius: 8, whiteSpace: 'pre-wrap', fontSize: 12 }}>{r.summary_vi}</pre>
                ))}
              </div>
              <div className="card">
                <h3 style={{ marginTop: 0 }}>Audit Log & Error Log</h3>
                {reports.audit_logs.slice(0, 10).map((a) => (
                  <div key={a.id} style={{ fontSize: 12, padding: '6px 0', borderBottom: '1px solid #1e293b' }}>
                    <strong>[{a.actor}]</strong> {a.action} · {a.entity_type}:{a.entity_id}
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === 'settings' && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Cài đặt Hệ thống & Bảo mật (ZERO ADDITIONAL COST)</h3>
              <pre style={{ background: '#020617', padding: 14, borderRadius: 8, fontSize: 13 }}>
                {JSON.stringify(appSettings, null, 2)}
              </pre>
            </div>
          )}

          {tab === 'resources' && (
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Giám sát Tài nguyên Thực tế</h3>
              <pre style={{ background: '#020617', padding: 14, borderRadius: 8, fontSize: 13 }}>
                {JSON.stringify(resources, null, 2)}
              </pre>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
