# ADR 004: uv Dependency Management

## Status
Accepted

## Context
Quản lý dependency trong Python thường sử dụng `pip` với `requirements.txt`. Tuy nhiên, với một hệ thống giao dịch yêu cầu độ ổn định, khả năng tái tạo (reproducibility) cao và bảo mật nghiêm ngặt (tránh các lỗ hổng từ dependency thay đổi không kiểm soát), cần một công cụ có tính năng dependency pinning và locking chặt chẽ.

## Decision
Sử dụng **uv** làm package manager chính.
- `pyproject.toml`, `uv.lock` và `.python-version` là các tệp cấu hình chính và phải được commit vào repository.
- Các dependency được chia theo group: `runtime`, `dev`, `test`, `lint`.
- Python version được pin ở `3.12`.
- Trong môi trường Docker và CI, bắt buộc sử dụng `uv sync --frozen` để đảm bảo cài đặt chính xác các phiên bản được lock, không tự động nâng cấp.

## Consequences
- **Positive**: Cài đặt dependency siêu tốc. Lockfile đảm bảo 100% môi trường build trên các máy và CI là giống hệt nhau. Giải quyết triệt để vấn đề "it works on my machine".
- **Negative**: Cần cài đặt `uv` thay vì dùng `pip` truyền thống.
