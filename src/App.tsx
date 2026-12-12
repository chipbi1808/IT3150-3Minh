import { BrowserRouter, Routes, Route, Link, useLocation } from 'react-router-dom';
import { ExamProvider } from './context/ExamContext';
import ExamAndBatchPage from './pages/ExamAndBatchPage';
import ImagePrepPage from './pages/ImagePrepPage';
import OcrReviewPage from './pages/OcrReviewPage';
import GradingReviewPage from './pages/GradingReviewPage';
import { GraduationCap } from 'lucide-react';

function Navbar() {
  const location = useLocation();
  const navItems = [
    { path: '/', label: '1 & 5. Kỳ thi & Chấm hàng loạt' },
    { path: '/upload', label: '2. Upload & Cắt ảnh' },
    { path: '/ocr/sub-2024001', label: '3. Duyệt OCR (Checkpoint 1)' },
    { path: '/grading/sub-2024001', label: '4. Chấm điểm & Giải thích (Checkpoint 2)' },
  ];

  return (
    <header className="bg-slate-900 text-white shadow">
      <div className="max-w-7xl mx-auto px-4 h-14 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-2 font-bold text-base">
          <GraduationCap className="w-6 h-6 text-blue-400" />
          <span>AI Exam Grader</span>
        </Link>
        <nav className="flex gap-1 overflow-x-auto">
          {navItems.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              className={`px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors ${
                location.pathname === item.path
                  ? 'bg-blue-600 text-white'
                  : 'text-slate-300 hover:bg-slate-800'
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}

export default function App() {
  return (
    <ExamProvider>
      <BrowserRouter>
        <div className="min-h-screen bg-slate-100 text-slate-900">
          <Navbar />
          <main className="max-w-7xl mx-auto px-4 py-6">
            <Routes>
              <Route path="/" element={<ExamAndBatchPage />} />
              <Route path="/upload" element={<ImagePrepPage />} />
              <Route path="/ocr/:id" element={<OcrReviewPage />} />
              <Route path="/grading/:id" element={<GradingReviewPage />} />
            </Routes>
          </main>
        </div>
      </BrowserRouter>
    </ExamProvider>
  );
}
