from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Grava em UTC e devolve datetimes com fuso (o SQLite descarta o fuso horário)."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


DEFAULT_LANGUAGES = ["shell", "node", "python", "php", "go", "ruby", "java", "csharp"]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    projects: Mapped[list["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    logo_url: Mapped[str] = mapped_column(String(500), default="")
    primary_color: Mapped[str] = mapped_column(String(20), default="#2F5BEA")
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)

    # Configuração da API (Try It e snippets)
    base_url: Mapped[str] = mapped_column(String(500), default="")
    auth_type: Mapped[str] = mapped_column(String(20), default="none")  # none | apiKey | bearer | basic
    auth_name: Mapped[str] = mapped_column(String(120), default="Authorization")
    auth_in: Mapped[str] = mapped_column(String(20), default="header")  # header | query
    languages: Mapped[list[str]] = mapped_column(JSON, default=lambda: list(DEFAULT_LANGUAGES))
    # Outros ambientes além da URL base (ex.: sandbox, homologação): [{"name": ..., "url": ...}]
    servers: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)

    # Importação / sincronização da especificação
    # Padrões que nunca entram na documentação: "/v1/admin/*", "POST /v1/token/", "tag:Interno"
    import_exclude: Mapped[list[str]] = mapped_column(JSON, default=list)
    # Endpoints novos chegam ocultos, para revisão antes de ficarem públicos
    import_new_hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    # Chave para o CI enviar a especificação (guardamos só o hash e o final da chave)
    sync_key_hash: Mapped[str] = mapped_column(String(128), default="")
    sync_key_hint: Mapped[str] = mapped_column(String(20), default="")
    synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    # Portal
    announcement: Mapped[str] = mapped_column(String(300), default="")
    announcement_link: Mapped[str] = mapped_column(String(500), default="")
    landing_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    landing_content: Mapped[str] = mapped_column(Text, default="")
    custom_css: Mapped[str] = mapped_column(Text, default="")
    support_url: Mapped[str] = mapped_column(String(500), default="")
    footer_links: Mapped[list[dict[str, str]]] = mapped_column(JSON, default=list)
    ai_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    owner: Mapped[User] = relationship(back_populates="projects")
    versions: Mapped[list["Version"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Version.order"
    )
    categories: Mapped[list["Category"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Category.order"
    )
    pages: Mapped[list["Page"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    changelog: Mapped[list["ChangelogEntry"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="ChangelogEntry.created_at.desc()"
    )
    searches: Mapped[list["SearchQuery"]] = relationship(back_populates="project", cascade="all, delete-orphan")

    @property
    def default_version(self) -> Optional["Version"]:
        return next((v for v in self.versions if v.is_default), self.versions[0] if self.versions else None)


class Version(Base):
    __tablename__ = "versions"
    __table_args__ = (UniqueConstraint("project_id", "slug", name="uq_version_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    slug: Mapped[str] = mapped_column(String(60))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_beta: Mapped[bool] = mapped_column(Boolean, default=False)
    is_deprecated: Mapped[bool] = mapped_column(Boolean, default=False)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="versions")
    categories: Mapped[list["Category"]] = relationship(
        back_populates="version", cascade="all, delete-orphan", order_by="Category.order"
    )


class Category(Base):
    """Pasta da barra lateral. Pode ficar dentro de outra pasta da mesma seção (como as pastas do Postman)."""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), nullable=True, index=True)
    section: Mapped[str] = mapped_column(String(20), default="guides")  # guides | reference
    title: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(200))
    order: Mapped[int] = mapped_column(Integer, default=0)
    # Oculta: a pasta, as subpastas e todas as páginas de dentro somem para quem não está logado,
    # inclusive as criadas ou importadas depois. O "oculta" de cada página fica guardado à parte:
    # ao publicar a pasta de novo, cada página volta como estava.
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)

    project: Mapped[Project] = relationship(back_populates="categories")
    version: Mapped[Version] = relationship(back_populates="categories")
    # Sem delete-orphan: uma pasta na raiz não tem pai. Excluir a pasta exclui as subpastas (e as páginas delas).
    children: Mapped[list["Category"]] = relationship(back_populates="parent", cascade="all")
    parent: Mapped[Optional["Category"]] = relationship(back_populates="children", remote_side=[id])
    # selectin: ao carregar as pastas de um projeto, as páginas de todas vêm numa consulta só
    # (a árvore da barra lateral passa por todas; sem isso, era uma consulta por pasta).
    pages: Mapped[list["Page"]] = relationship(
        back_populates="category", cascade="all, delete-orphan", order_by="Page.order", lazy="selectin"
    )


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (UniqueConstraint("version_id", "section", "slug", name="uq_page_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("versions.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("pages.id", ondelete="SET NULL"), nullable=True)
    section: Mapped[str] = mapped_column(String(20), default="guides")
    kind: Mapped[str] = mapped_column(String(20), default="doc")  # doc | endpoint
    title: Mapped[str] = mapped_column(String(300))
    slug: Mapped[str] = mapped_column(String(300))
    excerpt: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    # True quando quem ocultou foi a sincronização (endpoint saiu da especificação ou caiu numa
    # regra de exclusão). Só esses voltam a aparecer sozinhos; os ocultados à mão ficam ocultos.
    hidden_by_sync: Mapped[bool] = mapped_column(Boolean, default=False)
    order: Mapped[int] = mapped_column(Integer, default=0)

    # Somente para kind == "endpoint"
    method: Mapped[str] = mapped_column(String(10), default="get")
    path: Mapped[str] = mapped_column(String(500), default="")
    api: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    views: Mapped[int] = mapped_column(Integer, default=0)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    project: Mapped[Project] = relationship(back_populates="pages")
    category: Mapped[Category] = relationship(back_populates="pages")
    feedback: Mapped[list["PageFeedback"]] = relationship(back_populates="page", cascade="all, delete-orphan")
    revisions: Mapped[list["PageRevision"]] = relationship(
        back_populates="page", cascade="all, delete-orphan", order_by="PageRevision.created_at.desc()"
    )


class PageRevision(Base):
    """Fotografia de uma página antes de cada alteração (histórico / restaurar)."""

    __tablename__ = "page_revisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    excerpt: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(10), default="get")
    path: Mapped[str] = mapped_column(String(500), default="")
    api: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    page: Mapped[Page] = relationship(back_populates="revisions")
    author: Mapped[User | None] = relationship()


class ChangelogEntry(Base):
    __tablename__ = "changelog_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    type: Mapped[str] = mapped_column(String(20), default="added")  # added | improved | fixed | deprecated | removed
    content: Mapped[str] = mapped_column(Text, default="")
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    project: Mapped[Project] = relationship(back_populates="changelog")


class PageFeedback(Base):
    __tablename__ = "page_feedback"

    id: Mapped[int] = mapped_column(primary_key=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id", ondelete="CASCADE"), index=True)
    helpful: Mapped[bool] = mapped_column(Boolean)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    page: Mapped[Page] = relationship(back_populates="feedback")


class SearchQuery(Base):
    """Buscas feitas pelos leitores (para descobrir o que falta na documentação)."""

    __tablename__ = "search_queries"
    __table_args__ = (Index("ix_search_project_created", "project_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    query: Mapped[str] = mapped_column(String(200))
    results: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(20), default="search")  # search | ask
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    project: Mapped[Project] = relationship(back_populates="searches")
