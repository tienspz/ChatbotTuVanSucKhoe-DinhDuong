# Bộ skill dùng chung cho coding agent

Các thư mục skill theo chuẩn `SKILL.md`. Vị trí cài cho từng IDE: xem [../README.md](../README.md).

Mỗi skill có mô tả ngắn để agent chỉ nạp hướng dẫn khi công việc khớp; frontend và backend được tách theo mục đích để tránh nạp cả bộ cùng lúc. Các skill React/Vercel đã có không bị ghi đè.

## Chọn skill

| Công việc | Skill |
|---|---|
| Thiết kế hoặc làm mới giao diện | `frontend-design` |
| Kiểm thử UI trên trình duyệt | `frontend-testing` |
| Thiết kế API, dữ liệu, dịch vụ | `backend-design` |
| Viết hoặc refactor backend | `backend-implementation` |
| Tìm nguyên nhân lỗi backend | `backend-debugging` |
| Review diff backend | `backend-review` |

## Nguồn tham khảo

Các skill được biên soạn ngắn gọn theo nhu cầu dùng đa IDE, không sao chép nguyên bộ plugin hay yêu cầu cài thêm runtime.

- Frontend: [8 skill thiết kế web cho Claude](https://cuongmeai.com/tai-lieu/8-skill-thiet-ke-web-cho-claude), [Taste Skill](https://github.com/Leonxlnx/taste-skill), [Microsoft frontend design review](https://github.com/microsoft/skills/tree/main/.github/skills/frontend-design-review).
- Backend engineering: [obra/superpowers](https://github.com/obra/superpowers), [affaan-m/ECC](https://github.com/affaan-m/ECC), [Anthropic engineering plugin](https://github.com/anthropics/knowledge-work-plugins/tree/main/engineering), [Microsoft skills](https://github.com/microsoft/skills).
- Browser tests: [Microsoft Playwright](https://github.com/microsoft/playwright).
