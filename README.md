# Lipmer DMS — Document Management System

Web-based controlled-document system for Lipmer Lab: ISO document control, version management, review & approval workflows, and full-text search — covering **ISO 9001 / 14001 / 17025 / 45001**, built end-to-end with AI assistance (Claude Code).

---

## Objectives

| Feature | Description |
|---|---|
| **Document Control** | Controlled numbering, status lifecycle, effective/review dates, obsolete handling |
| **Version Control** | Check-out / check-in, major/minor versions, immutable approved versions, restore |
| **Review & Approval** | Configurable sequential/parallel chains, e-signature, reject-with-comments |
| **Access Control** | RBAC (6 roles) + per-category/document ACL with permission hierarchy |
| **Full-Text Search** | PostgreSQL full-text + trigram, faceted filters on title / doc number / tags |
| **DOCX Publish Patch** | Cover, header/footer, revision history, associated-records auto-patched from DB at publish time |

---

## AI / LLM Usage

This system was designed and built iteratively using **Claude Code (Anthropic)** — from architecture decisions to deployment config. Additionally, AI plays a direct role in the **content pipeline** that populates the DMS.

### System Development

| Area | How AI was used |
|---|---|
| **Architecture** | Module split, RBAC model, ACL hierarchy, checkout-lock design |
| **Backend** | Django models, DRF serializers, DOCX patch pipeline (python-docx + mammoth), importer command |
| **Frontend** | React 19 + Ant Design: document library, diff viewer, review/approval queues |
| **Workflows** | Document lifecycle, version control, approval chain spec |

### ISO Document Generation Pipeline

All source documents in the DMS originate from an AI-assisted pipeline:

| Step | Tool |
|---|---|
| **PDF extraction** | `tool/pdf_to_text.py` — PyMuPDF + PyTesseract |
| **Translation & structuring** | LLM prompt → Thai output, English technical terms preserved |
| **QMS content drafting** | Prompts in `ref_prompt/` → LLM drafts SOP / WI / FM / checklist per standard |
| **Output** | Bilingual Markdown at `ISO/<STD>/<TYPE>/<CODE>.md` |
| **Import to DMS** | `python manage.py import_iso_docs` — idempotent, parses H1 title, Rev., effective date, clause ref |

Standards covered: **ISO 9001:2015 · ISO 14001:2015 · ISO 45001:2018 · ISO 17025:2017**

The imported Markdown body is stored as `content_text` and indexed for full-text search across all documents.

---

## Getting Started (Local)

```bash
cd dms-app
docker compose up -d --build

# Migrations + seed users
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py seed_data

# Import existing ISO documents (one-time)
docker compose exec backend python manage.py import_iso_docs --source /iso_source
```

- Frontend: http://localhost:3001
- API: http://localhost:8001/api/

> Ports 3001 / 8001 allow DMS to run alongside LIMS (`lims-app` uses 3000 / 8000).

### Test Credentials

| Username | Password | Role |
|---|---|---|
| `admin` | `Admin@Lipmer2026!` | Administrator |
| `doc.controller` | `DocCtrl@2026!` | Document Controller |
| `author` | `Author@2026!` | Author |
| `reviewer` | `Review@2026!` | Reviewer |
| `approver` | `Approve@2026!` | Approver |
| `reader` | `Reader@2026!` | Reader |

---

## Tech Stack

| Layer | Technology | Version |
|---|---|---|
| Backend | Django + DRF | 4.2 / 3.14 |
| Language | Python | 3.11 |
| Frontend | React + TypeScript + Vite | 19 / 5.x |
| UI Library | Ant Design | 6.x |
| State / Query | Zustand + TanStack Query | 5.x |
| DOCX Preview | docx-preview | 0.3.x |
| DOCX Build | python-docx + mammoth | 1.1.x / 1.12.x |
| Database | PostgreSQL | 15 |
| Cache / Queue | Redis + Celery | 7 / 5.x |
| Auth | SimpleJWT | 5.3.x |
| File Storage | django-storages (disk → S3 Phase 2) | 1.14 |
| PDF Render | LibreOffice headless | — |
| Container | Docker Compose | 2.x |
| AI model | Claude (Anthropic) | Sonnet 4.x |

---

## Document Workflow

```
Draft → Submit → Review → Approve → Published → Obsolete
              ↘ Reject ↗
```

Every action is written to an append-only `audit_log` for objective evidence during ISO audits.

## Document Code Scheme

Existing ISO codes are preserved as-is (no redesign):

| Type | Example | Description |
|---|---|---|
| `QM` | `QM-001` | Quality Manual |
| `SOP` | `SOP-QMS-001` | Standard Operating Procedure |
| `WI` | `WI-ICP-003` | Work Instruction |
| `FM` | `FM-001` | Form |
| `TM` / `TMV` | `TM-AU-001` | Test Method / Validation |

Categories form a tree `Standard → DocType → Area` used for browsing and ACL inheritance.

---

## ISO 9001:2015 Compliance

Implements **clause 7.5 Documented Information**:

- **7.5.1** Scope of documented information
- **7.5.2** Creating & updating — identification, format, review & approval
- **7.5.3** Control — availability, protection, distribution, access, storage, retention, change control, obsolete handling

---

## MVP Status

**Implemented:** document register, version control with checkout/in, approval chains, RBAC + ACL, DOCX preview + diff, DOCX publish patching, full-text search, read-acknowledgement, audit trail.

**Planned (infrastructure ready):** email notifications, reminder tasks, dashboard charts, audit log CSV export.

**Phase 2:** OCR/content indexing, S3 storage, PKI e-signature, SSO/AD integration.

---

## Project Structure

```text
dms-app/
├── backend/                  # Django REST API
│   ├── apps/
│   │   ├── accounts/         # Users, roles, RBAC, ACL
│   │   ├── documents/        # Document, Version, ApprovalStep, AuditLog
│   │   ├── search/           # Full-text search views
│   │   └── core/             # Shared utilities, importer command
│   └── config/
├── frontend/                 # React + Vite SPA
├── docker-compose.yml
└── .env.example
```

Design docs and spec live in the sibling `DMS/` folder (architecture, API spec, workflows, RBAC, UI spec, ISO mapping).

---

## Author

Yuttapong M. — [linkedin.com/in/yuttapong-m](https://www.linkedin.com/in/yuttapong-m/)
