# ADR 003: React Vite SPA instead of Next.js

## Status
Superseded by [ADR-006](adr-006-integrated-zero-build-dashboard.md)

## Context
Dự án cần một Dashboard UI để hiển thị trạng thái của Bot, Portfolio, Log sự kiện, và đặc biệt là giao diện duyệt/từ chối đề xuất giao dịch (Trade Proposals). Dashboard này chỉ phục vụ nội bộ (Internal SPA), yêu cầu xác thực, không cần tính năng SEO hay Server-Side Rendering (SSR).

## Decision
Sử dụng **React + TypeScript + Vite + Tailwind CSS** thay vì Next.js.
- Sử dụng **React Router** để định tuyến phía client.
- Sử dụng **TanStack Query** để quản lý API state, caching và polling.
- Sử dụng **Zod** để validate API responses.
- Build ra các static files và host bằng **Nginx** (hoặc static server tương đương) trong một Docker container riêng biệt.

## Consequences
- **Positive**: Giảm độ phức tạp khi vận hành. Build time nhanh, dev server (Vite) cực nhẹ, không có overhead của một Node.js server chạy ngầm cho SSR.
- **Negative**: Không có SSR, tuy nhiên điều này không thành vấn đề với một hệ thống quản trị nội bộ. Cần cấu hình thủ công routing trên Nginx (fallback index.html).
