# Trạng thái chuyển từ thiết kế sang cài đặt

## Bản demo chỉnh sửa 14/12/2026

Đã bổ sung `RecommendationService` (TF-IDF/cosine, context và opt-in session), UI opt-in/dismiss/xóa lịch sử, xác nhận transcript voice và sửa chuẩn hóa chữ đ. Bộ unit/API tests hiện có 21 ca, tất cả đạt; log mới ở `evidence/unit-tests.txt`. LaTeX và hướng dẫn PC/laptop nằm trong `thesis/` và `GETTING_STARTED_VI.md`.

Session là cookie có chữ ký, không phải server-side consent registry. Budget 500 ms là kiểm tra hợp tác trong ranking loop, chưa phải deadline toàn API. Docker engine và trình duyệt headless không khởi chạy được trong môi trường chỉnh sửa, nên chưa tái kiểm chứng SQL Server hoặc UI end-to-end. Phần dưới được giữ làm lịch sử của baseline, không phải trạng thái mới của recommender.

Cập nhật: 04/11/2026

## Phạm vi đã cài đặt

| Nhóm thiết kế | Trạng thái | Bằng chứng trong mã |
|---|---|---|
| FR01-FR07, UC01-UC02: tìm kiếm | Prototype hoạt động | Text, voice và image đi qua `SearchOrchestrator`; lịch sử được ghi vào `SearchEvents`. |
| FR08-FR10, UC03-UC04: giỏ và đặt hàng | Đã có vertical slice | Giỏ theo từng dòng, API checkout, chốt lại giá, giữ tồn, COD/trả trước và xem chi tiết đơn theo phiên khách. |
| BR02-BR04: số lượng, tồn và giá lịch sử | Đã cài đặt | Số lượng nguyên dương, giá được đọc lại, dòng đơn lưu giá chụp và giữ tồn bằng cập nhật có điều kiện. |
| NFR06: chống gửi lặp | Đã cài đặt | Cặp `CustomerId + RequestId` là duy nhất; fingerprint khác bị từ chối. |
| Vòng đời phần giữ | Một phần | Đơn trả trước hết hạn sau 15 phút, giải phóng tồn một lần và chuyển `EXPIRED`. |
| Audit | Một phần | Tạo đơn và hết hạn phần giữ được ghi vào `AuditLogs`. |
| FR11-FR16: vận hành | Chưa hoàn tất | Chưa có màn hình nhân viên, hủy đơn, bàn giao, giao thành công và đối chiếu. |
| Thanh toán ngoài hệ thống | Chưa hoàn tất | Chưa nối gateway, chữ ký callback, payment attempt/event và luồng `REVIEW`. |
| Xác thực và RBAC | Chưa hoàn tất | Khách hiện dùng định danh guest trong cookie có chữ ký; chưa có tài khoản và vai trò nhân viên. |
| FR17-FR20, UC11-UC12: gợi ý theo phiên | Chưa cài đặt | Chưa có session/event/recommendation request-item và `RecommenderPort`. |
| AIR01-AIR06, DR01-DR06 | Chưa kiểm chứng | Chưa nối mô hình gợi ý, deadline 500 ms, kiểm tra dữ liệu tương lai và xóa dữ liệu dẫn xuất. |

## Luồng checkout đã hiện thực

1. Trình duyệt lưu các dòng giỏ hàng và gửi `request_id` ổn định khi thử lại.
2. Flask lấy `customer_id` từ phiên có chữ ký, không nhận định danh khách từ payload.
3. `CheckoutService` chuẩn hóa dòng trùng và tạo fingerprint của yêu cầu.
4. `SqlServerUnitOfWork` mở một transaction.
5. Store khóa dòng tồn, đọc lại giá và kiểm tra `OnHand - Reserved`.
6. Đơn, dòng đơn, phần giữ và audit được ghi trong cùng transaction.
7. Một lỗi ở bất kỳ dòng nào làm rollback toàn bộ đơn.
8. Khi đơn trả trước hết hạn, phần giữ được giải phóng và đơn chuyển `EXPIRED`.

## Cấu trúc dữ liệu bổ sung

Migration `database/docker/003_transactional_core.sql` bổ sung:

- `Customers`
- `InventoryBalances`
- `Orders`
- `OrderLines`
- `StockReservations`
- `AuditLogs`

Schema có khóa ngoại, unique key chống gửi lặp, check constraint cho trạng thái/số lượng và index phục vụ quét phần giữ hết hạn.

## Kiểm thử hiện có

Chạy:

```powershell
python -m unittest discover -s tests -v
```

Các ca kiểm thử bao phủ:

- COD và đơn trả trước.
- Gộp dòng sản phẩm trùng.
- Không giữ tồn hai lần khi gửi lại cùng yêu cầu.
- Từ chối dùng cùng khóa cho nội dung khác.
- Rollback khi giá thay đổi hoặc một dòng thiếu tồn.
- Từ chối số lượng boolean/sai kiểu.
- Duy trì cùng định danh khách qua cookie phiên.
- Gọi cơ chế hết hạn bằng đồng hồ của application service.

Ngoài unit/API test, migration và luồng thật đã được kiểm tra trên database SQL Server tạm thời: tạo 101 dòng tồn, tạo COD, gửi lại cùng `request_id` chỉ nhận một đơn/một phần giữ, tạo đơn trả trước và giải phóng tồn khi hết hạn. Kiểm tra cạnh tranh bằng hai kết nối cùng mua sản phẩm còn một đơn vị cho kết quả một HTTP 201, một HTTP 409, `Reserved = 1` và chỉ một dòng đơn. Các database kiểm thử đã được xóa sau khi hoàn tất.

## Thứ tự triển khai tiếp theo

1. Tài khoản, đăng nhập và RBAC cho khách/danh mục/kho/vận hành/quản trị.
2. Hủy đơn, bàn giao, giao thành công và tiêu thụ/giải phóng phần giữ đúng một lần.
3. `PaymentGatewayPort`, payment attempt/event, xác thực callback và đối chiếu `REVIEW`.
4. Shipping port và màn hình vận hành.
5. Session/event và recommender port với fallback 500 ms.
6. Bổ sung end-to-end browser test và kiểm thử tải kéo dài.
