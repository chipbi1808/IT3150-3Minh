import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import type { ReactNode } from "react";
import type { Exam, Submission } from "../types/web";
import { api } from "../api/examApi";
interface State {
  exam: Exam | null;
  submissions: Submission[];
  error: string;
  loading: boolean;
  page: number;
  total: number;
  setPage: (page: number) => void;
  refresh: () => Promise<void>;
}
const ExamContext = createContext<State | null>(null);
export function ExamProvider({ children }: { children: ReactNode }) {
  const [exam, setExam] = useState<Exam | null>(null);
  const [submissions, setSubmissions] = useState<Submission[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const [value, list] = await Promise.all([
        api.exam(),
        api.list("exam-demo", page),
      ]);
      setExam(value);
      setSubmissions(list.data);
      setTotal(list.pagination.totalItems);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không tải được dữ liệu");
    } finally {
      setLoading(false);
    }
  }, [page]);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  return (
    <ExamContext.Provider
      value={{
        exam,
        submissions,
        error,
        loading,
        page,
        total,
        setPage,
        refresh,
      }}
    >
      {children}
    </ExamContext.Provider>
  );
}
export function useExam() {
  const value = useContext(ExamContext);
  if (!value) throw new Error("Missing ExamProvider");
  return value;
}
