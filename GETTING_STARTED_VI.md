# MOSA — Hướng dẫn PC/laptop và LaTeX

## Chạy trên mỗi máy

Cài Git, mở Docker Desktop và chờ Docker engine chạy. Cần Docker Compose v2 và khoảng 4 GB RAM trống.

```powershell
git clone https://github.com/LETUANDUONG/PTTKHTTT-IMPLEMENTATION.git
cd PTTKHTTT-IMPLEMENTATION
git switch codex/thesis-latex-sync
.\start-docker.ps1
```

Mở **http://localhost:5050**. Script tạo `.env.docker`, khởi tạo SQL Server, schema và seed. Dừng bằng `.\stop-docker.ps1`, dữ liệu trong volume được giữ lại. Khi nhánh đã merge, dùng `main`.

Nếu trùng cổng, sửa `APP_PORT` và `SQL_PORT` trong `.env.docker`. Cấu hình của mỗi máy phải đi cùng volume database của máy đó; không ghi mật khẩu mới đè lên cấu hình của volume cũ.

## Đồng bộ giữa PC và laptop

Trước khi sửa:

```powershell
git switch codex/thesis-latex-sync
git pull --ff-only
```

Sau khi sửa, chạy kiểm thử, xem `git status`, chỉ add các file đã kiểm tra, rồi commit/push:

```powershell
python -m unittest discover -s tests -v
git status
git add src app.py static templates tests thesis
git commit -m "Describe the completed change"
git push
```

Trên máy còn lại chạy `git pull --ff-only` trước khi làm tiếp. Nếu đang có thay đổi local thì commit/stash và giải quyết xung đột; không reset cưỡng bức.

Git đồng bộ **source, schema, seed và LaTeX**. Database đang chạy, đơn hàng, localStorage và cookie của mỗi máy không tự đồng bộ qua Git. Nếu cần dùng chung dữ liệu, cần database riêng hoặc quy trình backup/restore. Không commit `.env`, `.env.docker`, token, mật khẩu hoặc dữ liệu khách thật.

## Chức năng đã bổ sung

- Tìm tiếng Việt có/không dấu, gồm chuẩn hóa chữ `đ`.
- Voice: được sửa và xác nhận transcript trước khi tìm; có thể nhập trực tiếp.
- Gợi ý TF-IDF/cosine theo metadata, sản phẩm đang xem và tương tác trong phiên được cho phép. Loại SKU hết hàng, giá âm, sản phẩm đang xem và đã dismiss.
- Mặc định không cá nhân hóa; bật sẽ lưu tối đa 20 tương tác trong 30 phút. Tắt/xóa làm trống history và dismiss trong cookie hiện tại.
- Cookie có chữ ký nhưng không mã hóa; profile không chứa PII hoặc ảnh/audio. Chưa có thu hồi tập trung, chống replay hoặc phối hợp cập nhật đồng thời giữa nhiều tab.
- Fallback dùng catalog còn hàng. Budget 500 ms kiểm tra trong vòng lặp ranking, không phải cam kết deadline toàn API.

Image search vẫn dựa trên màu, chưa có CLIP/nhận dạng ngữ nghĩa. Demo giữ luồng cart/checkout/stock reservation hiện có. Chưa có RBAC, giao vận, thanh toán thật, callback và đối soát. Hết hạn phần giữ chạy theo request, chưa có worker nền. Điểm cosine không phải xác suất mua; chưa có benchmark relevance thực tế.

## Sửa bản tiểu luận

Master: `thesis/main.tex`; nội dung từng chương: `thesis/chapters/`. Upload **toàn bộ thư mục thesis** lên Overleaf, chọn **XeLaTeX**, master `main.tex`.

Local, tại thư mục `thesis`:

```powershell
latexmk -xelatex -interaction=nonstopmode -halt-on-error main.tex
# Hoặc:
tectonic main.tex
```

GitHub Actions chạy test và biên dịch PDF. Tải PDF trong **Actions → Verify code and thesis → Artifacts** của một lần chạy thành công.

Văn bản và các bảng mới sửa trong `.tex`. Bảng gốc được khôi phục thành PDF vector và sơ đồ là ảnh riêng; muốn sửa nội dung bên trong cần thay asset hoặc dựng lại bằng LaTeX/TikZ. `thesis/asset-manifest.json` ghi trang nguồn. Bảng vector chỉ chứa vùng bảng, không chứa văn bản ẩn của cả trang nguồn.

PDF gốc thiếu thông tin nhiều tài liệu tham khảo và artifacts thí nghiệm cũ. Bản mới ghi rõ nguồn chưa xác minh; cần đối chiếu tài liệu giảng viên trước khi nộp chính thức. Kết quả lịch sử không được coi là thử nghiệm mới.

## Kiểm thử

Không chạy Docker thì tạo Python virtualenv để chạy unit/API tests:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Kết quả mới: **21/21 test đạt**, log ở `evidence/unit-tests.txt`. API tests dùng mock; không thay thế kiểm tra SQL Server/khóa transaction/cạnh tranh thật. Browser smoke, nếu có trong evidence, dùng fixture riêng và không chứng minh giao dịch SQL Server.

GitHub là nơi lưu source và PDF build. App Flask/SQL Server cần host backend; GitHub Pages chỉ phục vụ trang tĩnh ([tài liệu GitHub](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)).
