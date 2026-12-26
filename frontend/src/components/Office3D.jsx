import React, { useEffect, useRef } from 'react';
import { createAgentHive } from '../vendor/agent-hive/index.js';

export const HTD_OFFICE_LAYOUT = {
  dao: [
    { id: 'chinh', ten: 'VĂN PHÒNG HTD MARKETING', x: 0, z: 0, w: 22, d: 15 },
    { id: 'director-island', ten: 'PHÒNG MARKETING DIRECTOR', x: 0, z: -16.5, w: 14, d: 7.5 },
    { id: 'hop', ten: 'PHÒNG HỌP', x: 16.5, z: -10, w: 7.5, d: 6.5, kinh: true },
    { id: 'approval-island', ten: 'KHU CHỜ KIỂM DUYỆT', x: 17, z: 4, w: 7.5, d: 6.5 },
    { id: 'may', ten: 'MÁY CHỦ OLLAMA', x: -17, z: -10, w: 8.5, d: 6.5 },
    { id: 'cafe', ten: 'KHU VỰC NGHỈ', x: 0, z: 17.5, w: 13, d: 13, tron: true },
  ],
  khu: [
    { id: 'director', dao: 'director-island', ten: 'DIRECTOR', loai: 'ceo', x: 0, z: -16.5 },
    { id: 'website_seo', dao: 'chinh', ten: 'WEBSITE SEO', loai: 'ban', x: -5.8, z: -3.6, mau: '#0ea5e9' },
    { id: 'content_seo', dao: 'chinh', ten: 'CONTENT SEO', loai: 'ban', x: 5.8, z: -3.6, mau: '#06b6d4' },
    { id: 'social_media', dao: 'chinh', ten: 'SOCIAL MEDIA', loai: 'ban', x: -5.8, z: 3.8, mau: '#38bdf8' },
    { id: 'growth', dao: 'chinh', ten: 'GROWTH', loai: 'ban', x: 5.8, z: 3.8, mau: '#10b981' },
    { id: 'hop', dao: 'hop', loai: 'hop', x: 16.5, z: -10 },
    { id: 'approval', dao: 'approval-island', ten: 'CHỜ DUYỆT', loai: 'ban', x: 17, z: 4, cot: 2, hang: 1, mau: '#f59e0b' },
    { id: 'ha-tang', dao: 'may', ten: 'OLLAMA', loai: 'may', x: -17, z: -10, mau: '#0284c7' },
    { id: 'cafe', dao: 'cafe', loai: 'cafe', x: 0, z: 17.5 },
    { id: 'canh-bao', dao: 'chinh', loai: 'bao', x: 0, z: 0 },
  ],
  cau: [
    { tu: 'chinh', den: 'director-island' },
    { tu: 'chinh', den: 'hop' },
    { tu: 'chinh', den: 'approval-island' },
    { tu: 'chinh', den: 'may' },
    { tu: 'chinh', den: 'cafe' },
  ],
};

export function mapBackendStatusToHive(status) {
  switch (status) {
    case 'RUNNING':
    case 'REVIEWING':
      return 'dang_chay';
    case 'WAITING_APPROVAL':
      return 'cho_duyet';
    case 'QUEUED':
      return 'can_xu_ly';
    case 'ERROR':
      return 'loi';
    case 'OFFLINE':
      return 'tat';
    case 'IDLE':
    case 'COMPLETED':
    default:
      return 'ranh';
  }
}

export default function Office3D({ agents = [], enabled3D = true, ecoMode = false, ollamaOk = true, onSelectAgent }) {
  const containerRef = useRef(null);
  const hiveRef = useRef(null);

  useEffect(() => {
    if (!enabled3D || !containerRef.current) return;
    const hive = createAgentHive(containerRef.current, {
      ngonNgu: 'vi',
      layout: HTD_OFFICE_LAYOUT,
      fps: ecoMode ? 15 : 30,
      bong: false,
      hud: true,
      chuThich: true,
      dieuKhien: true,
      zoom: 1.0,
      nhanVienPhu: 0,
      heThong: ollamaOk ? 'ok' : 'loi',
      onSelect: (id) => {
        if (onSelectAgent) onSelectAgent(id);
      },
    });
    hiveRef.current = hive;

    return () => {
      hive.dispose();
      hiveRef.current = null;
    };
  }, [enabled3D, ecoMode]);

  useEffect(() => {
    if (!hiveRef.current) return;
    const mapped = agents
      .filter((a) => a.is_mvp_active)
      .map((a) => {
        const rt = a.runtime || {};
        return {
          id: a.id,
          ten: `${a.title_vi}`,
          phong: rt.status === 'WAITING_APPROVAL' ? 'approval' : a.room_id,
          trangThai: mapBackendStatusToHive(rt.status),
          viec: rt.current_task_title || (rt.status === 'IDLE' ? 'Sẵn sàng nhận việc' : rt.status),
          model: a.model_name,
        };
      });
    hiveRef.current.setAgents(mapped);
  }, [agents, enabled3D]);

  if (!enabled3D) {
    return (
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 p-4 bg-slate-900/70 rounded-xl border border-sky-900/50">
        {agents
          .filter((a) => a.is_mvp_active)
          .map((a) => {
            const rt = a.runtime || {};
            return (
              <div
                key={a.id}
                onClick={() => onSelectAgent && onSelectAgent(a.id)}
                className="p-4 rounded-lg bg-slate-950 border border-slate-800 hover:border-sky-500 cursor-pointer transition"
              >
                <div className="flex items-center justify-between mb-2">
                  <span className="font-semibold text-sky-400">{a.title_vi}</span>
                  <span className="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-200">
                    {rt.status || 'IDLE'}
                  </span>
                </div>
                <div className="text-xs text-slate-400">Phòng: {a.room_id} · Model: {a.model_name}</div>
                <div className="text-sm text-slate-200 mt-2 truncate">
                  {rt.current_task_title || 'Chưa có nhiệm vụ đang chạy'}
                </div>
              </div>
            );
          })}
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="w-full h-[540px] rounded-xl overflow-hidden border border-sky-900/60 bg-slate-950 shadow-lg"
    />
  );
}
