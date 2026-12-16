from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Section = Literal["guides", "reference"]
HttpMethod = Literal["get", "post", "put", "patch", "delete", "head", "options"]
ChangelogType = Literal["added", "improved", "fixed", "deprecated", "removed"]
AuthType = Literal["none", "apiKey", "bearer", "basic"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _clean_email(v: str) -> str:
    v = v.strip().lower()
    if "@" not in v or "." not in v.split("@")[-1]:
        raise ValueError("E-mail inválido")
    return v


# ---------------------------------------------------------------- auth / conta
class LoginIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(max_length=128)


class UserOut(ORMModel):
    id: int
    name: str
    email: str


class AuthOut(BaseModel):
    token: str
    user: UserOut


class UpdateMeIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


# ---------------------------------------------------------------- estrutura de endpoint (API)
class ApiParam(BaseModel):
    name: str
    location: Literal["path", "query", "header", "cookie"] = Field("query", alias="in")
    required: bool = False
    description: str = ""
    schema_: dict[str, Any] = Field(default_factory=lambda: {"type": "string"}, alias="schema")

    model_config = ConfigDict(populate_by_name=True)


class ApiRequestBody(BaseModel):
    contentType: str = "application/json"
    required: bool = False
    description: str = ""
    schema_: dict[str, Any] = Field(default_factory=lambda: {"type": "object", "properties": {}}, alias="schema")
    example: Any | None = None

    model_config = ConfigDict(populate_by_name=True)


class ApiResponse(BaseModel):
    status: str = "200"
    description: str = ""
    contentType: str = "application/json"
    example: str = ""
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")

    model_config = ConfigDict(populate_by_name=True)


class ApiCodeSample(BaseModel):
    """Exemplo de código escrito à mão (substitui o gerado para aquela linguagem)."""

    lang: str
    label: str = ""
    code: str = ""


class ApiSpec(BaseModel):
    parameters: list[ApiParam] = Field(default_factory=list)
    requestBody: ApiRequestBody | None = None
    responses: list[ApiResponse] = Field(default_factory=list)
    codeSamples: list[ApiCodeSample] = Field(default_factory=list)
    deprecated: bool = False

    def dump(self) -> dict[str, Any]:
        return self.model_dump(by_alias=True)


def normalize_api(data: dict[str, Any] | None) -> dict[str, Any]:
    return ApiSpec.model_validate(data or {}).dump()


# ---------------------------------------------------------------- projetos
class FooterLink(BaseModel):
    label: str = Field(max_length=60)
    url: str = Field(max_length=500)


class ServerEnv(BaseModel):
    """Ambiente extra da API (ex.: Sandbox), oferecido no seletor do Try It."""

    name: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=1, max_length=500)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v.startswith(("http://", "https://")):
            raise ValueError("A URL do ambiente precisa começar com http:// ou https://")
        return v


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = None
    description: str = ""


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = None
    description: str | None = None
    logo_url: str | None = None
    primary_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    is_public: bool | None = None
    base_url: str | None = None
    auth_type: AuthType | None = None
    auth_name: str | None = None
    auth_in: Literal["header", "query"] | None = None
    languages: list[str] | None = None
    announcement: str | None = Field(default=None, max_length=300)
    announcement_link: str | None = Field(default=None, max_length=500)
    landing_enabled: bool | None = None
    landing_content: str | None = None
    custom_css: str | None = Field(default=None, max_length=50_000)
    support_url: str | None = Field(default=None, max_length=500)
    footer_links: list[FooterLink] | None = Field(default=None, max_length=12)
    ai_enabled: bool | None = None
    servers: list[ServerEnv] | None = Field(default=None, max_length=12)
    import_exclude: list[str] | None = Field(default=None, max_length=200)
    import_new_hidden: bool | None = None

    @field_validator("import_exclude")
    @classmethod
    def _patterns(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        out: list[str] = []
        for line in v:
            line = line.strip()[:300]
            if line and not line.startswith("#") and line not in out:
                out.append(line)
        return out


class ProjectOut(ORMModel):
    id: int
    name: str
    slug: str
    description: str
    logo_url: str
    primary_color: str
    is_public: bool
    base_url: str
    auth_type: str
    auth_name: str
    auth_in: str
    languages: list[str]
    announcement: str
    announcement_link: str
    landing_enabled: bool
    landing_content: str
    custom_css: str
    support_url: str
    footer_links: list[FooterLink]
    ai_enabled: bool
    servers: list[ServerEnv] = Field(default_factory=list)
    import_exclude: list[str] = Field(default_factory=list)
    import_new_hidden: bool = False
    sync_key_hint: str = ""
    synced_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    role: str = "owner"
    ai_available: bool = False


class ProjectListItem(ProjectOut):
    page_count: int = 0
    endpoint_count: int = 0
    version_count: int = 1
    method_counts: dict[str, int] = Field(default_factory=dict)


# ---------------------------------------------------------------- versões
class VersionOut(ORMModel):
    id: int
    name: str
    slug: str
    is_default: bool
    is_beta: bool
    is_deprecated: bool
    hidden: bool
    order: int


class VersionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    fork_from_id: int | None = None
    is_beta: bool = False


class VersionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    is_default: bool | None = None
    is_beta: bool | None = None
    is_deprecated: bool | None = None
    hidden: bool | None = None


# ---------------------------------------------------------------- categorias / páginas
class CategoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    section: Section = "guides"
    version_id: int | None = None
    # Pasta onde a nova fica (subpasta). Vazio = na raiz da seção.
    parent_id: int | None = None


class CategoryUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    hidden: bool | None = None


class PageCreate(BaseModel):
    category_id: int
    title: str = Field(min_length=1, max_length=300)
    kind: Literal["doc", "endpoint"] = "doc"
    parent_id: int | None = None
    method: HttpMethod = "get"
    path: str = ""
    content: str = ""


class PageUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    slug: str | None = None
    excerpt: str | None = None
    content: str | None = None
    hidden: bool | None = None
    category_id: int | None = None
    parent_id: int | None = None
    clear_parent: bool = False
    method: HttpMethod | None = None
    path: str | None = None
    api: dict[str, Any] | None = None


class PageSummary(ORMModel):
    id: int
    category_id: int
    parent_id: int | None
    section: str
    kind: str
    title: str
    slug: str
    hidden: bool
    order: int
    method: str
    path: str


class PageOut(PageSummary):
    version_id: int
    excerpt: str
    content: str
    api: dict[str, Any]
    views: int
    created_at: datetime
    updated_at: datetime
    updated_by: str | None = None


class TreePage(PageSummary):
    children: list["TreePage"] = Field(default_factory=list)


class TreeCategory(BaseModel):
    id: int
    title: str
    slug: str
    section: str
    order: int
    parent_id: int | None = None
    depth: int = 0
    # Só a marca da própria pasta; a de uma pasta acima vale para ela também (veja utils.category_hidden).
    hidden: bool = False
    pages: list[TreePage] = Field(default_factory=list)


class ProjectTree(BaseModel):
    version_id: int
    guides: list[TreeCategory]
    reference: list[TreeCategory]


class ReorderItem(BaseModel):
    id: int
    type: Literal["category", "page"]
    order: int
    category_id: int | None = None


class ReorderIn(BaseModel):
    items: list[ReorderItem] = Field(max_length=2000)


class RevisionOut(BaseModel):
    id: int
    title: str
    excerpt: str
    content: str
    method: str
    path: str
    api: dict[str, Any]
    author: str | None
    created_at: datetime


# ---------------------------------------------------------------- changelog
class ChangelogCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    type: ChangelogType = "added"
    content: str = ""
    hidden: bool = False


class ChangelogUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    type: ChangelogType | None = None
    content: str | None = None
    hidden: bool | None = None


class ChangelogOut(ORMModel):
    id: int
    title: str
    type: str
    content: str
    hidden: bool
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- público
class PublicVersion(BaseModel):
    name: str
    slug: str
    is_default: bool
    is_beta: bool
    is_deprecated: bool


class PublicProjectItem(ORMModel):
    """Documentação pública na página inicial do site."""

    slug: str
    name: str
    description: str
    logo_url: str
    primary_color: str


class PublicProject(BaseModel):
    id: int
    name: str
    slug: str
    description: str
    logo_url: str
    primary_color: str
    base_url: str
    auth_type: str
    auth_name: str
    auth_in: str
    languages: list[str]
    has_changelog: bool
    is_owner: bool
    can_edit: bool
    announcement: str
    announcement_link: str
    landing_enabled: bool
    landing_content: str
    custom_css: str
    support_url: str
    footer_links: list[FooterLink]
    ai_enabled: bool
    servers: list[ServerEnv] = Field(default_factory=list)


class PublicNav(BaseModel):
    project: PublicProject
    versions: list[PublicVersion]
    version: PublicVersion
    guides: list[TreeCategory]
    reference: list[TreeCategory]


class NavLink(BaseModel):
    section: str
    slug: str
    title: str
    kind: str
    method: str


class PublicPage(BaseModel):
    id: int
    section: str
    kind: str
    title: str
    slug: str
    excerpt: str
    content: str
    method: str
    path: str
    api: dict[str, Any]
    category: str
    updated_at: datetime
    prev: NavLink | None = None
    next: NavLink | None = None


class SearchHit(BaseModel):
    section: str
    slug: str
    title: str
    kind: str
    method: str
    path: str
    category: str
    snippet: str


class FeedbackIn(BaseModel):
    page_id: int
    helpful: bool
    comment: str = Field(default="", max_length=2000)


class AskMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=8000)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    history: list[AskMessage] = Field(default_factory=list, max_length=12)
    version: str | None = None


# ---------------------------------------------------------------- try it
class TryItIn(BaseModel):
    method: HttpMethod
    url: str = Field(max_length=4000)
    headers: dict[str, str] = Field(default_factory=dict)
    query: dict[str, str] = Field(default_factory=dict)
    body: str | None = Field(default=None, max_length=1_000_000)


class TryItOut(BaseModel):
    status: int
    status_text: str
    headers: dict[str, str]
    body: str
    elapsed_ms: int
    size: int
    truncated: bool = False


# ---------------------------------------------------------------- importação
class DiffChange(BaseModel):
    method: str
    path: str
    title: str
    breaking: bool = False
    details: list[str] = Field(default_factory=list)


class SpecDiff(BaseModel):
    added: list[DiffChange] = Field(default_factory=list)
    removed: list[DiffChange] = Field(default_factory=list)
    changed: list[DiffChange] = Field(default_factory=list)

    @property
    def breaking_count(self) -> int:
        return sum(1 for c in self.removed + self.changed if c.breaking)

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.changed)


class ImportResult(BaseModel):
    categories: int
    endpoints: int
    updated: int = 0
    hidden: int = 0
    title: str
    warnings: list[str] = Field(default_factory=list)
    diff: SpecDiff | None = None
    changelog_entry_id: int | None = None
    # De onde veio o arquivo: openapi, swagger ou postman (coleção convertida)
    source: str = "openapi"
    # Endpoints que ficaram de fora pelas regras de exclusão ou por x-internal
    excluded: list[DiffChange] = Field(default_factory=list)
    # Endpoints novos que entraram ocultos (aguardando revisão)
    new_hidden: int = 0
    new_hidden_ids: list[int] = Field(default_factory=list)
    # Pré-visualização: nada foi gravado
    dry_run: bool = False


class SyncKeyOut(BaseModel):
    key: str
    hint: str


# ---------------------------------------------------------------- painel
class FeedbackOut(BaseModel):
    id: int
    page_id: int
    page_title: str
    helpful: bool
    comment: str
    created_at: datetime


class TopPage(BaseModel):
    id: int
    title: str
    section: str
    kind: str
    method: str
    views: int


class SearchStat(BaseModel):
    query: str
    count: int
    results: int


class ProjectStats(BaseModel):
    guides: int
    endpoints: int
    hidden: int
    changelog: int
    views: int
    helpful_yes: int
    helpful_no: int
    top_pages: list[TopPage]
    recent_feedback: list[FeedbackOut]
    top_searches: list[SearchStat]
    failed_searches: list[SearchStat]
    ai_questions: int


class QualityIssue(BaseModel):
    page_id: int
    page_title: str
    section: str
    kind: str
    method: str
    severity: Literal["error", "warning", "info"]
    code: str
    message: str


class QualityReport(BaseModel):
    score: int
    pages: int
    errors: int
    warnings: int
    infos: int
    issues: list[QualityIssue]
