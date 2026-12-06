import { NavLink } from 'react-router-dom';
import type { HealthResponse } from '../types/evaluation';

interface HeaderProps {
  health: HealthResponse | null;
}

export function Header({ health }: HeaderProps) {
  let badgeClass = 'health-badge';
  let badgeText = 'Đang kiểm tra AI...';

  if (health) {
    if (health.ollama_connected && health.ffmpeg_available && health.whisper_ready) {
      badgeClass = 'health-badge ready';
      const activeModel =
        health.ollama_models.find((m) => m === health.default_llm_model) ||
        health.ollama_models[0] ||
        health.default_llm_model;
      badgeText = `Local AI Ready (${activeModel})`;
    } else if (!health.ollama_connected) {
      badgeClass = 'health-badge offline';
      badgeText = 'Ollama Offline';
    } else {
      badgeClass = 'health-badge offline';
      badgeText = 'Thiếu công cụ Local';
    }
  }

  return (
    <header className="app-header">
      <div className="header-inner">
        <div className="brand-group">
          <NavLink to="/" className="brand-logo">
            <span className="brand-dot" aria-hidden="true">
              🎙
            </span>
            <span>Voice Evaluator</span>
          </NavLink>
          <nav className="nav-links" aria-label="Điều hướng chính">
            <NavLink
              to="/"
              end
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              Đánh giá mới
            </NavLink>
            <NavLink
              to="/shadowing"
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              Shadowing
            </NavLink>
            <NavLink
              to="/history"
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              Lịch sử
            </NavLink>
          </nav>
        </div>

        <div className={badgeClass} title={health?.error || badgeText}>
          <span className="status-dot" aria-hidden="true" />
          <span>{badgeText}</span>
        </div>
      </div>
    </header>
  );
}
