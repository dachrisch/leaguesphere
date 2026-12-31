# System Architecture Overview

LeagueSphere follows a modern hybrid architecture, combining a robust Django backend with several specialized React frontend applications.

## 🏗 High-Level Architecture

### Backend: Django 6.1.3 (REST Framework)
- **Role**: Serves as the central API, manages data persistence, handles authentication (session login, Knox tokens for API clients, Moodle for referees), and performs complex business logic for tournament management.
- **Key Modules**:
  - `gamedays`: Core scheduling and tournament logic.
  - `gameevents`: Append-only event store and projectors; the source of truth for v2 games.
  - `accounts`: User authentication; issues the Knox tokens and session logins.
  - `access`: Multi-tenant RBAC grant kernel, rollout switches and league administration.
  - `notifications`: In-app notification inbox and queued email delivery.
  - `roster`: Season-scoped roster domain (players, participation, transfers).
  - `league_table`: Dynamic standings calculation.
  - `teammanager`: Club and roster management.
  - `core`: Shared kernel (menu, ETag, HTML, serializer and URL helpers); imports no app.
  - `home`: Personal home page, staff readiness and checks.
  - `share`: Public team/league widget and its embed surface.
  - `dbaccess`: Temporary production database access requests, approvals and audit trail.

**Event store (v2 games):** `gameevents` is the source of truth for v2 games. The
legacy scorecard path remains readable for the explicitly accepted legacy game
set (see ADR-0026); reconciliation reports any v2 game whose projection and log
disagree.

### Frontend: Multiple React Apps (Vite)
- **Role**: Provides rich, interactive user interfaces for specific roles (officials, managers, fans).
- **Independent Apps**:
  - `gameday_designer`: Flowchart-based scheduling tool.
  - `passcheck`: Player eligibility verification.
  - `liveticker`: Real-time fan updates (v2 TypeScript PWA).
  - `scorecard_v2`: On-field scoring interface (the default PWA; legacy v1 removed).
  - `journey_dashboard`: Game-progress dashboard with live scores.
  - `share`: Public widget frontend consumed by embeds.
- **Integration**: Apps are developed as standalone Vite projects and built into the Django `static/` directory to be served by Django templates.

### Database: MariaDB / MySQL
- **Production**: MariaDB (standard for Linux/LXC environments).
- **Testing**: Dedicated MariaDB instance in an LXC container (`servyy-test`).

## ⚙ Integration Patterns

### API Communication
- All frontend apps communicate with the Django backend via a RESTful API.
- Endpoints follow the `api/` prefix (e.g., `/api/gamedays/`).
- Authentication uses Django sessions for the web pages and most apps, Knox tokens for API clients, and the Moodle session for referees. Authorization goes through the `core.authz` port with policies registered by `access` (see [ADR 0031](./adr/0031-rbac-grant-model.md)).

### Static Assets
- Django's `collectstatic` command aggregates all built frontend assets and project-wide static files for production delivery.
- Frontend apps use Vite's `base` configuration to align with Django's static URL structure.

## 🛡 Security and Scalability
- **Security**: Mandatory token authentication for sensitive operations; strict validation of player eligibility in the backend.
- **Scalability**: Decoupled frontends allow for independent scaling and maintenance; load-tested with the k6 suite (`load-test-k6.js`).

Refer to the [ADR index](./adr/README.md) for specific Architecture Decision Records.
