# Dependency RAG và giới hạn kiểm chứng

Bản `develop` giữ backend web, RAG và grading; không chứa CLI/benchmark RAG cũ.
Đây là ghi chú dependency và giới hạn, không phải báo cáo nghiệm thu bản chuyển.

## Dependency boundary


`requirements-rag.txt` installs Chroma, LlamaIndex core/integrations, and document
parsers without Google GenAI or PyTorch. DeepSeek generation is remote; no LLM is
hosted by this service. Local dense vectors are a separate
choice: install `requirements-rag-local-embedding-cpu.txt` for the pinned CPU
PyTorch and Hugging Face embedding stack (verified without CUDA packages). For GPU, install the wheel selected by the
[official PyTorch installer](https://docs.pytorch.org/get-started/locally/).
LlamaIndex's Hugging Face embedding integration wraps local Sentence
Transformers models ([official integration docs](https://developers.llamaindex.ai/python/framework/integrations/embeddings/huggingface/)).

The resolved RAG stack is pinned for reproducible integration. Chroma is
Apache-2.0 ([license](https://github.com/chroma-core/chroma/blob/main/LICENSE)).
PyMuPDF and PyMuPDF4LLM are dual-licensed under AGPL-3.0 or an Artifex
commercial license ([official FAQ](https://pymupdf.readthedocs.io/en/2.0/faq/index.html));
review this before distributing a service or binary beyond the local academic
demo. This dependency audit is not a legal opinion.


## Cấu hình và kiểm chứng

Web/grading cần `requirements-rag.txt` (bao gồm web/base). Muốn index bằng
embedding CPU, dùng `requirements-rag-local-embedding-cpu.txt`; không cần GPU
local khi OCR nằm trên Colab. Rubric-only không cần embedding hoặc knowledge index.

`DEEPSEEK_API_KEY`/model đọc từ backend environment; chỉ gửi request khi người
sử dụng khởi tạo công việc. `DEEPSEEK_OFFLINE` chỉ đọc cache, không sinh điểm
hoặc câu trả lời giả. Snapshot rubric, document, AnswerSet, mode và knowledge
được pin; dữ liệu cũ không được chốt điểm.

Regression tests dùng FakeLLM/HashEmbedding và artifacts tạm. Chúng kiểm API,
revisions, citation/quote validation, persistence và recovery, không chứng minh
độ đúng model. Chưa có bộ điểm chuẩn giảng viên độc lập cho bản chuyển; chất lượng
OCR, tách câu và điểm thật cần pilot riêng. Không dùng model tự tạo điểm chuẩn.

Xem [runbook](frontend_ocr_runbook.md), [grading contract](rag_grading_contract.md)
và [workflow contract](workflow_automation_contract.md).
