import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { getHealth } from './api/client';
import { Header } from './components/Header';
import { HistoryPage } from './pages/HistoryPage';
import { HomePage } from './pages/HomePage';
import { ResultPage } from './pages/ResultPage';
import { ShadowingLibraryPage } from './pages/ShadowingLibraryPage';
import { ShadowingPracticePage } from './pages/ShadowingPracticePage';
import type { HealthResponse } from './types/evaluation';

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);

  useEffect(() => {
    let active = true;
    getHealth()
      .then((data) => {
        if (active) setHealth(data);
      })
      .catch(() => {
        if (active) {
          setHealth({
            ffmpeg_available: false,
            whisper_ready: false,
            ollama_connected: false,
            ollama_models: [],
            default_llm_model: 'qwen2.5:14b',
            error: 'Không kết nối được backend hoặc Ollama tại localhost:11434.',
          });
        }
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <BrowserRouter>
      <div className="app-shell">
        <Header health={health} />
        <main className="container">
          <Routes>
            <Route path="/" element={<HomePage health={health} />} />
            <Route path="/evaluations/:id" element={<ResultPage />} />
            <Route path="/shadowing" element={<ShadowingLibraryPage health={health} />} />
            <Route path="/shadowing/:id" element={<ShadowingPracticePage health={health} />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

export default App;
