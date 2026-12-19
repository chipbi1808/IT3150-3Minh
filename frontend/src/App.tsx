import { lazy, Suspense } from "react";
import { createBrowserRouter, Link, Outlet, RouterProvider } from "react-router-dom";
import { GraduationCap } from "lucide-react";
import ExamAndBatchPage from "./pages/ExamAndBatchPage";
import ImagePrepPage from "./pages/ImagePrepPage";

const DocumentReviewPage = lazy(() => import("./pages/DocumentReviewPage"));
const PdfUploadPage = lazy(() => import("./pages/PdfUploadPage"));
const SubmissionWorkspacePage = lazy(() => import("./pages/SubmissionWorkspacePage"));

function Layout() {
  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <header className="bg-slate-900 text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-4">
          <Link to="/" className="flex items-center gap-2 font-bold">
            <GraduationCap className="text-blue-300" />
            Hệ thống chấm bài tự động
          </Link>
          <nav
            className="flex items-center gap-4 text-sm"
            aria-label="Điều hướng chính"
          >
            <Link to="/">Danh sách</Link>
            <Link to="/">Kỳ thi & bài làm</Link>
            <span className="text-slate-300">Văn bản đã hiệu chỉnh</span>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <ExamAndBatchPage /> },
      { path: "/upload", element: <ImagePrepPage /> },
      {
        path: "/exams/:examId/upload",
        element: (
          <Suspense fallback={<p role="status">Đang mở tải PDF…</p>}>
            <PdfUploadPage />
          </Suspense>
        ),
      },
      {
        path: "/exams/:examId/submissions/:submissionId",
        element: (
          <Suspense fallback={<p role="status">Đang mở bài làm…</p>}>
            <SubmissionWorkspacePage />
          </Suspense>
        ),
      },
      {
        path: "/ocr/:id",
        element: (
          <Suspense fallback={<p role="status">Đang mở bài làm…</p>}>
            <SubmissionWorkspacePage />
          </Suspense>
        ),
      },
      {
        path: "/documents/:runId",
        element: (
          <Suspense fallback={<p role="status">Đang tải trình duyệt văn bản…</p>}>
            <DocumentReviewPage />
          </Suspense>
        ),
      },
      {
        path: "*",
        element: (
          <section className="panel">
            <h1>Không tìm thấy trang</h1>
            <Link className="btn mt-4" to="/">
              Về danh sách
            </Link>
          </section>
        ),
      },
    ],
  },
]);

export default function App() {
  return <RouterProvider router={router} />;
}
