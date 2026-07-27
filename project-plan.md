# Project Plan
# ProjectHub - FastAPI Learning Project

## Overview

ProjectHub is a simplified project management platform inspired by Jira, Linear, and Trello. The primary goal of this project is **learning the FastAPI ecosystem and modern Python backend development** by building a realistic application from scratch.

This project should prioritize **clean architecture, readability, and best practices** over adding unnecessary features or technologies.

---

# Goals

The project should teach:

- FastAPI
- SQLAlchemy 2.0
- PostgreSQL
- Alembic
- Pydantic
- JWT Authentication
- Docker
- Redis (later)
- Testing with Pytest

The project should **NOT** attempt to become a production-scale application. It is a learning project with production-inspired architecture.

---

# Tech Stack

## Backend

- FastAPI
- Python 3.12+

## Database

- PostgreSQL
- SQLAlchemy 2.0
- Alembic

## Authentication

- JWT
- Password hashing (bcrypt or pwdlib)

## Validation

- Pydantic v2

## Containerization

- Docker
- Docker Compose

## Testing

- Pytest

## Phase 2 (Later)

- Redis (Caching)

---

# Technologies NOT to Use

To keep the project focused, do **not** use:

- Celery
- RabbitMQ
- Kafka
- Kubernetes
- Microservices
- LangChain
- Vector databases
- AI integrations
- GraphQL

Everything should remain inside a **single FastAPI application**.

---

# Functional Requirements

## Authentication

Users should be able to:

- Register
- Login
- Logout (client-side JWT invalidation is sufficient)
- Refresh access token
- View their own profile

---

## Organizations

Users can create organizations.

Each organization has:

- Name
- Description
- Owner
- Members

---

## Projects

Each organization can contain multiple projects.

A project includes:

- Title
- Description
- Status
- Created date
- Updated date

---

## Tasks

Each project contains tasks.

A task should include:

- Title
- Description
- Status
- Priority
- Due date
- Creator
- Assignee
- Created date
- Updated date

---

## Comments

Users can comment on tasks.

Comment fields:

- Content
- Author
- Created time

---

## File Attachments

Tasks should support attachments.

Initially:

- Save files locally
- Store file paths in PostgreSQL

No cloud storage is required.

---

## Search

Provide simple search endpoints for:

- Projects
- Tasks

Searching title is sufficient.

---

# Non-functional Requirements

The project should emphasize:

- Clean code
- Readability
- Type hints
- Modular architecture
- RESTful API design
- Proper HTTP status codes
- Error handling
- Validation
- Logging

---

# Suggested Folder Structure

```
app/
│
├── api/
│   ├── auth.py
│   ├── users.py
│   ├── organizations.py
│   ├── projects.py
│   ├── tasks.py
│   └── comments.py
│
├── core/
│   ├── config.py
│   ├── security.py
│   └── dependencies.py
│
├── db/
│   ├── database.py
│   └── session.py
│
├── models/
│
├── schemas/
│
├── repositories/
│
├── services/
│
├── utils/
│
├── uploads/
│
└── main.py

tests/

alembic/

docker/
```

---

# Database Models

## User

- id
- username
- email
- hashed_password
- created_at

---

## Organization

- id
- name
- description
- owner_id
- created_at

---

## OrganizationMember

Many-to-many table.

Fields:

- organization_id
- user_id
- role

---

## Project

- id
- organization_id
- title
- description
- status
- created_at
- updated_at

---

## Task

- id
- project_id
- title
- description
- priority
- status
- due_date
- creator_id
- assignee_id
- created_at
- updated_at

---

## Comment

- id
- task_id
- author_id
- content
- created_at

---

## Attachment

- id
- task_id
- filename
- filepath
- uploaded_at

---

# API Endpoints

## Authentication

```
POST /auth/register

POST /auth/login

POST /auth/refresh

GET /auth/me
```

---

## Organizations

```
GET /organizations

POST /organizations

GET /organizations/{id}

PATCH /organizations/{id}

DELETE /organizations/{id}
```

---

## Projects

```
GET /projects

POST /projects

GET /projects/{id}

PATCH /projects/{id}

DELETE /projects/{id}
```

---

## Tasks

```
GET /tasks

POST /tasks

GET /tasks/{id}

PATCH /tasks/{id}

DELETE /tasks/{id}
```

---

## Comments

```
GET /tasks/{id}/comments

POST /tasks/{id}/comments
```

---

## Attachments

```
POST /tasks/{id}/attachments

GET /attachments/{id}
```

---

# Development Roadmap

## Phase 1 — Project Setup

Objectives:

- Create project structure
- Configure FastAPI
- Configure settings
- Dockerize application
- PostgreSQL connection

Deliverables:

- Running FastAPI server
- PostgreSQL connected
- Docker Compose working

---

## Phase 2 — Database

Objectives:

- SQLAlchemy models
- Relationships
- Alembic migrations

Deliverables:

- Complete database schema
- Initial migration

---

## Phase 3 — Authentication

Objectives:

- JWT authentication
- Password hashing
- Protected routes

Deliverables:

- Register
- Login
- Refresh token
- Current user endpoint

---

## Phase 4 — Core CRUD

Objectives:

Implement CRUD for:

- Organizations
- Projects
- Tasks
- Comments

Deliverables:

- Fully working REST API

---

## Phase 5 — File Upload

Objectives:

- Upload attachments
- Local file storage
- Download endpoint

Deliverables:

- Working attachment system

---

## Phase 6 — Search

Objectives:

- Search projects
- Search tasks

Deliverables:

- Search endpoints

---

## Phase 7 — Redis (Optional)

Objectives:

Introduce Redis for:

- Dashboard cache
- Frequently accessed project lists

Redis should remain optional until the main application is complete.

---

## Phase 8 — Testing

Objectives:

Write tests for:

- Authentication
- CRUD endpoints
- Database operations

Use:

- Pytest
- FastAPI TestClient

---

# Coding Standards

The codebase should follow these principles:

- Full type annotations
- Small functions
- Single responsibility principle
- Repository-Service pattern
- Clear naming
- Minimal comments (only where necessary)
- Consistent formatting
- Use dependency injection provided by FastAPI
- Avoid global state

---

# Nice-to-Have Features

These are optional after the main application is complete.

- Pagination
- Sorting
- Filtering
- Soft delete
- Role-based permissions
- Dashboard statistics
- OpenAPI customization

---

# Out of Scope

Do not implement:

- AI
- Background workers
- Email service
- Notifications
- WebSockets
- Real-time collaboration
- External authentication providers
- Payment systems
- Microservices

These may be future extensions but are intentionally excluded from this project.

---

# Expected Learning Outcomes

By completing this project, the developer should understand:

- FastAPI architecture
- Python backend project structure
- SQLAlchemy ORM
- Alembic migrations
- Pydantic models
- JWT authentication
- Docker-based development
- REST API design
- Repository-Service architecture
- Basic caching with Redis
- API testing using Pytest

The resulting codebase should be clean, modular, and easy to extend for future learning projects.
