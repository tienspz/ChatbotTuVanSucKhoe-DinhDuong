# Linkly AI cho nhiều IDE

Một bộ `.agents` dùng cho VS Code (Copilot), OpenCode, Freebuff, Antigravity và Claude Desktop.

## Chuẩn bị
1. Cài Linkly AI Desktop, thêm thư mục tài liệu, bật MCP server và để app chạy.
2. Cài Linkly CLI (xem https://github.com/LinklyAI/linkly-ai-cli), rồi chạy `linkly doctor`.
3. Cần Python 3.8 trở lên để dùng `install.py`. Không có Python thì chép tay theo bảng dưới.

## Cài tự động
Mở terminal trong thư mục `.agents`. Trên Windows, thay `python3` bằng `py`.

```bash
python3 install.py                      # xem trước, không ghi gì
python3 install.py --apply              # cài cho cả 5 ứng dụng
python3 install.py vscode opencode --apply
python3 install.py --project /duong/dan/du-an          # xem trước cho một dự án
python3 install.py --project /duong/dan/du-an --apply
```

Chọn **một** cách: toàn máy hoặc theo dự án. Nên chỉ chọn những ứng dụng bạn dùng.

- File cấu hình đã có được gộp thêm và sao lưu thành `*.bak`.
- Mục `linkly-ai` khác nội dung được giữ nguyên, trừ khi dùng `--force`.
- File có chú thích hoặc dấu phẩy thừa (JSONC) không bị sửa. Script in đoạn cần thêm để bạn dán tay.
- Cài toàn máy ghi đường dẫn đầy đủ của `linkly` (nếu tìm thấy), để app giao diện không phụ thuộc PATH. Cài theo dự án chỉ ghi `linkly`.
- Skill trùng tên không bị ghi đè, nên script cũng không cập nhật skill đã cài.

## Cài tay
File mẫu nằm trong `configs/`. **Gộp** mục `linkly-ai` vào file đích, đừng thay cả file.
Nếu ứng dụng báo không tìm thấy `linkly`, đổi thành đường dẫn đầy đủ (`which linkly`, hoặc `where.exe linkly` trên Windows). Trong JSON, viết `\` thành `\\`.

| Ứng dụng | Mẫu | Toàn máy | Theo dự án |
|---|---|---|---|
| VS Code | `vscode.json` | lệnh **MCP: Open User Configuration** | `.vscode/mcp.json` |
| OpenCode | `opencode.json` | `~/.config/opencode/opencode.json` | `opencode.json` |
| Freebuff | `freebuff.json` | `~/.agents/mcp.json` | `.agents/mcp.json` |
| Antigravity | `antigravity.json` | `~/.gemini/config/mcp_config.json` | `.agents/mcp_config.json` |
| Claude Desktop | `claude-desktop.json` | Settings → Developer → Edit Config | không có |

Mẫu OpenCode dùng định dạng V1; theo tài liệu chuyển đổi, V2 vẫn đọc được. Nếu file của bạn đã dùng `mcp.servers` (V2), script sẽ ghi theo V2.
Nếu bạn dùng VS Code Insiders hoặc một profile riêng, hãy cài tay bằng lệnh trong bảng.

## Skill được chép vào đâu

| Ứng dụng | Toàn máy | Theo dự án |
|---|---|---|
| VS Code | `~/.copilot/skills` | `.github/skills` |
| OpenCode | `~/.agents/skills` | `.agents/skills` |
| Freebuff (chưa xác minh) | `~/.agents/skills` | `.agents/skills` |
| Antigravity | `~/.gemini/config/skills` | `.agents/skills` |
| Claude Desktop | script không chép | script không chép |

Claude Desktop trong bộ này chỉ được cấu hình MCP. Muốn dùng skill, hãy tải lên trong phần quản lý Skills của Claude.
Một ứng dụng có thể quét nhiều thư mục. Nếu thấy skill bị lặp, giữ một bản.

Bộ này không kèm skill riêng của Linkly. Có thể cài thêm bằng `linkly skills install`; kiểm tra vị trí bằng `linkly skills status`.

## Kiểm tra
Khởi động lại ứng dụng, duyệt/bật MCP server nếu được hỏi, rồi nhập:
> Dùng linkly-ai tìm tài liệu về <chủ đề> và cho biết nguồn.

`--client <tên ứng dụng>` giúp nhật ký của Linkly cho biết ứng dụng nào đã đọc tài liệu.
Đoạn tài liệu agent đọc có thể được gửi tới mô hình AI của ứng dụng, nên đừng lập chỉ mục dữ liệu bí mật.
