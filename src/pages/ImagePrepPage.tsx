import React, { useRef, useState } from 'react';
import Cropper, { ReactCropperElement } from 'react-cropper';
import 'cropperjs/dist/cropper.css';
import { RotateCw, RotateCcw, Check, Upload } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useExam } from '../context/ExamContext';

export default function ImagePrepPage() {
  const navigate = useNavigate();
  const { addSubmissionFromUpload } = useExam();
  const cropperRef = useRef<ReactCropperElement>(null);

  const [studentId, setStudentId] = useState('202416350');
  const [studentName, setStudentName] = useState('Phạm Minh Đức');
  const [pages, setPages] = useState<string[]>([
    'https://placehold.co/800x1100/e2e8f0/1e293b?text=Trang+1+-+Bai+Thi+Moi',
  ]);
  const [activePageIdx, setActivePageIdx] = useState(0);
  const [transformLog, setTransformLog] = useState<string>('');

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    if (!files.length) return;
    const validUrls: string[] = [];
    files.forEach((file) => {
      if (!['image/jpeg', 'image/png'].includes(file.type)) {
        alert(`File ${file.name} sai định dạng (chỉ nhận JPG/PNG)!`);
        return;
      }
      if (file.size > 10 * 1024 * 1024) {
        alert(`File ${file.name} vượt quá 10MB!`);
        return;
      }
      validUrls.push(URL.createObjectURL(file));
    });
    if (validUrls.length) {
      setPages(validUrls);
      setActivePageIdx(0);
    }
  };

  const handleSaveAndSubmit = () => {
    const cropper = cropperRef.current?.cropper;
    const meta = cropper ? JSON.stringify(cropper.getData(true)) : '{"rotate":0}';
    setTransformLog(meta);
    const createdId = addSubmissionFromUpload(studentId, studentName, pages, meta);
    navigate(`/ocr/${createdId}`);
  };

  return (
    <div className="space-y-6">
      <div className="bg-white p-5 rounded-xl border border-slate-200 flex flex-wrap justify-between items-center gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Màn hình 2 — Upload nhiều trang & Cắt ảnh</h1>
          <p className="text-sm text-slate-500">
            Ảnh gốc được giữ nguyên; hệ thống gửi tọa độ biến đổi (transform) kèm danh sách trang vào OCR.
          </p>
        </div>
        <div className="flex gap-3">
          <label className="flex items-center gap-2 px-4 py-2 border border-slate-300 rounded-lg cursor-pointer hover:bg-slate-50 text-sm font-medium">
            <Upload className="w-4 h-4" /> Chọn nhiều ảnh (JPG/PNG)
            <input type="file" multiple accept="image/png, image/jpeg" className="hidden" onChange={handleFileChange} />
          </label>
          <button
            onClick={handleSaveAndSubmit}
            className="flex items-center gap-2 px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 text-sm font-medium"
          >
            <Check className="w-4 h-4" /> Lưu & Đẩy sang duyệt OCR
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 bg-slate-900 rounded-xl overflow-hidden p-4 space-y-3">
          {/* Thanh chuyển trang */}
          <div className="flex gap-2">
            {pages.map((_, idx) => (
              <button
                key={idx}
                onClick={() => setActivePageIdx(idx)}
                className={`px-3 py-1 rounded text-xs font-semibold ${
                  activePageIdx === idx ? 'bg-blue-600 text-white' : 'bg-slate-800 text-slate-300'
                }`}
              >
                Trang {idx + 1}
              </button>
            ))}
          </div>

          <Cropper
            src={pages[activePageIdx]}
            style={{ height: 480, width: '100%' }}
            initialAspectRatio={NaN}
            guides={true}
            ref={cropperRef}
            viewMode={1}
          />

          <div className="flex justify-center gap-4">
            <button
              onClick={() => cropperRef.current?.cropper.rotate(-90)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-800 text-white rounded hover:bg-slate-700 text-sm"
            >
              <RotateCcw className="w-4 h-4" /> Xoay trái 90°
            </button>
            <button
              onClick={() => cropperRef.current?.cropper.rotate(90)}
              className="flex items-center gap-1.5 px-3 py-1.5 bg-slate-800 text-white rounded hover:bg-slate-700 text-sm"
            >
              <RotateCw className="w-4 h-4" /> Xoay phải 90°
            </button>
          </div>
        </div>

        <div className="bg-white p-5 rounded-xl border border-slate-200 space-y-4">
          <h3 className="font-semibold text-slate-800">Thông tin bài nộp</h3>
          <div className="space-y-2 text-sm">
            <div>
              <label className="text-xs font-semibold text-slate-500">MSSV</label>
              <input
                value={studentId}
                onChange={(e) => setStudentId(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-1.5 mt-1"
              />
            </div>
            <div>
              <label className="text-xs font-semibold text-slate-500">Họ tên thí sinh</label>
              <input
                value={studentName}
                onChange={(e) => setStudentName(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-1.5 mt-1"
              />
            </div>
          </div>

          <div>
            <h4 className="text-xs font-semibold text-slate-500 mb-1">Image Traceability Metadata</h4>
            <pre className="bg-slate-50 p-3 rounded-lg text-xs font-mono text-slate-700 overflow-x-auto border border-slate-200">
              {transformLog || `Số trang sẵn sàng: ${pages.length}`}
            </pre>
          </div>
        </div>
      </div>
    </div>
  );
}
