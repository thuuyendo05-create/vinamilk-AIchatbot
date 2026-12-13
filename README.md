# Vinamilk AI Chatbot

## Chạy thử trên máy tính (nếu máy đã có Python)
1. Mở Command Prompt tại thư mục dự án.
2. Chạy: `pip install -r requirements.txt`
3. Đặt biến môi trường `OPENAI_API_KEY`.
4. Chạy: `python main.py`
5. Mở `http://127.0.0.1:5000`.

## Deploy Render
- Tạo GitHub repository và upload toàn bộ file/thư mục trong dự án.
- Render > New > Web Service > kết nối repository.
- Runtime: Python 3
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn main:app`
- Thêm Environment Variable `OPENAI_API_KEY` với API key riêng.
- Có thể thêm `OPENAI_MODEL` = `gpt-4o-mini`.
- Deploy.

## Dữ liệu
Workbook gốc nằm ở `data/products.xlsx`. Ứng dụng tìm sản phẩm trong workbook.
Với các URL sản phẩm thuộc vinamilk.com.vn trong workbook, backend thử lấy nội dung
trang công khai để bổ sung ngữ cảnh; nếu trang không truy cập được thì vẫn dùng Excel.
Trang web có thể thay đổi cấu trúc, nên không đảm bảo trích xuất được mọi nội dung.

## Lưu ý
- Không commit API key lên GitHub.
- Giá trong Excel là giá tại thời điểm thu thập, có thể đã thay đổi.
- Chatbot không thay thế tư vấn y tế/dinh dưỡng chuyên môn.
