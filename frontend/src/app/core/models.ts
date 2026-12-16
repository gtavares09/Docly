export type Section = 'guides' | 'reference';
export type HttpMethod = 'get' | 'post' | 'put' | 'patch' | 'delete' | 'head' | 'options';
export type AuthType = 'none' | 'apiKey' | 'bearer' | 'basic';
export type ParamIn = 'path' | 'query' | 'header' | 'cookie';
export type ChangelogType = 'added' | 'improved' | 'fixed' | 'deprecated' | 'removed';

export interface User {
  id: number;
  name: string;
  email: string;
}

/** Documentação pública na página inicial do site. */
export interface PublicProjectItem {
  slug: string;
  name: string;
  description: string;
  logo_url: string;
  primary_color: string;
}

export interface AuthConfig {
  /** A conta de demonstração existe (só em desenvolvimento). */
  demo_login: boolean;
}

export interface AuthResponse {
  token: string;
  user: User;
}

export type Role = 'owner' | 'admin' | 'editor' | 'viewer';

export interface FooterLink {
  label: string;
  url: string;
}

/** Ambiente extra da API (ex.: Sandbox), oferecido no seletor do Try It. */
export interface ServerEnv {
  name: string;
  url: string;
}

export interface PortalSettings {
  announcement: string;
  announcement_link: string;
  landing_enabled: boolean;
  landing_content: string;
  custom_css: string;
  support_url: string;
  footer_links: FooterLink[];
  ai_enabled: boolean;
}

export interface Project extends PortalSettings {
  id: number;
  name: string;
  slug: string;
  description: string;
  logo_url: string;
  primary_color: string;
  is_public: boolean;
  base_url: string;
  auth_type: AuthType;
  auth_name: string;
  auth_in: 'header' | 'query';
  languages: string[];
  servers: ServerEnv[];
  import_exclude: string[];
  import_new_hidden: boolean;
  sync_key_hint: string;
  synced_at: string | null;
  created_at: string;
  updated_at: string;
  role: Role;
  ai_available: boolean;
  page_count?: number;
  endpoint_count?: number;
  version_count?: number;
  method_counts?: Partial<Record<HttpMethod, number>>;
}

export interface Version {
  id: number;
  name: string;
  slug: string;
  is_default: boolean;
  is_beta: boolean;
  is_deprecated: boolean;
  hidden: boolean;
  order: number;
}

export interface PublicVersion {
  name: string;
  slug: string;
  is_default: boolean;
  is_beta: boolean;
  is_deprecated: boolean;
}

export interface Revision {
  id: number;
  title: string;
  excerpt: string;
  content: string;
  method: HttpMethod;
  path: string;
  api: ApiSpec;
  author: string | null;
  created_at: string;
}

export interface JsonSchema {
  type?: string | string[];
  format?: string;
  title?: string;
  description?: string;
  enum?: unknown[];
  default?: unknown;
  example?: unknown;
  items?: JsonSchema;
  properties?: Record<string, JsonSchema>;
  required?: string[];
  oneOf?: JsonSchema[];
  anyOf?: JsonSchema[];
  nullable?: boolean;
  minimum?: number;
  maximum?: number;
  [key: string]: unknown;
}

export interface ApiParam {
  name: string;
  in: ParamIn;
  required: boolean;
  description: string;
  schema: JsonSchema;
}

export interface ApiRequestBody {
  contentType: string;
  required: boolean;
  description: string;
  schema: JsonSchema;
  example?: unknown;
}

export interface ApiResponse {
  status: string;
  description: string;
  contentType: string;
  example: string;
  schema?: JsonSchema | null;
}

export interface ApiCodeSample {
  lang: string;
  label: string;
  code: string;
}

export interface ApiSpec {
  parameters: ApiParam[];
  requestBody: ApiRequestBody | null;
  responses: ApiResponse[];
  codeSamples: ApiCodeSample[];
  deprecated: boolean;
}

export interface TreePage {
  id: number;
  category_id: number;
  parent_id: number | null;
  section: Section;
  kind: 'doc' | 'endpoint';
  title: string;
  slug: string;
  hidden: boolean;
  order: number;
  method: HttpMethod;
  path: string;
  children: TreePage[];
}

/** Pasta da barra lateral. A API manda as pastas em ordem de leitura (cada uma seguida das subpastas). */
export interface TreeCategory {
  id: number;
  title: string;
  slug: string;
  section: Section;
  order: number;
  /** Pasta onde esta fica (null = na raiz da seção). */
  parent_id: number | null;
  /** 0 na raiz, 1 numa subpasta, 2 numa subpasta de subpasta… */
  depth: number;
  /** Oculta para quem não está logado, com tudo o que há dentro (a de uma pasta acima vale para esta também). */
  hidden: boolean;
  pages: TreePage[];
}

export interface ProjectTree {
  version_id: number;
  guides: TreeCategory[];
  reference: TreeCategory[];
}

export interface Page {
  id: number;
  category_id: number;
  parent_id: number | null;
  section: Section;
  kind: 'doc' | 'endpoint';
  title: string;
  slug: string;
  hidden: boolean;
  order: number;
  method: HttpMethod;
  path: string;
  excerpt: string;
  content: string;
  api: ApiSpec;
  views: number;
  version_id: number;
  updated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface PublicProject extends PortalSettings {
  id: number;
  name: string;
  slug: string;
  description: string;
  logo_url: string;
  primary_color: string;
  base_url: string;
  auth_type: AuthType;
  auth_name: string;
  auth_in: 'header' | 'query';
  languages: string[];
  servers: ServerEnv[];
  has_changelog: boolean;
  is_owner: boolean;
  can_edit: boolean;
}

export interface PublicNav {
  project: PublicProject;
  versions: PublicVersion[];
  version: PublicVersion;
  guides: TreeCategory[];
  reference: TreeCategory[];
}

export interface NavLink {
  section: Section;
  slug: string;
  title: string;
  kind: 'doc' | 'endpoint';
  method: HttpMethod;
}

export interface PublicPage {
  id: number;
  section: Section;
  kind: 'doc' | 'endpoint';
  title: string;
  slug: string;
  excerpt: string;
  content: string;
  method: HttpMethod;
  path: string;
  api: ApiSpec;
  category: string;
  updated_at: string;
  prev: NavLink | null;
  next: NavLink | null;
}

export interface SearchHit {
  section: Section;
  slug: string;
  title: string;
  kind: 'doc' | 'endpoint';
  method: HttpMethod;
  path: string;
  category: string;
  snippet: string;
}

export interface ChangelogEntry {
  id: number;
  title: string;
  type: ChangelogType;
  content: string;
  hidden: boolean;
  created_at: string;
  updated_at: string;
}

export interface TryItRequest {
  method: HttpMethod;
  url: string;
  headers: Record<string, string>;
  query: Record<string, string>;
  body: string | null;
}

export interface TryItResult {
  status: number;
  status_text: string;
  headers: Record<string, string>;
  body: string;
  elapsed_ms: number;
  size: number;
  truncated: boolean;
}

export interface DiffChange {
  method: HttpMethod;
  path: string;
  title: string;
  breaking: boolean;
  details: string[];
}

export interface SpecDiff {
  added: DiffChange[];
  removed: DiffChange[];
  changed: DiffChange[];
}

export interface ImportResult {
  categories: number;
  endpoints: number;
  updated: number;
  hidden: number;
  title: string;
  warnings: string[];
  diff: SpecDiff | null;
  changelog_entry_id: number | null;
  source: 'openapi' | 'swagger' | 'postman';
  excluded: DiffChange[];
  new_hidden: number;
  new_hidden_ids: number[];
  dry_run: boolean;
}

export interface QualityIssue {
  page_id: number;
  page_title: string;
  section: Section;
  kind: 'doc' | 'endpoint';
  method: HttpMethod;
  severity: 'error' | 'warning' | 'info';
  code: string;
  message: string;
}

export interface QualityReport {
  score: number;
  pages: number;
  errors: number;
  warnings: number;
  infos: number;
  issues: QualityIssue[];
}

export interface SearchStat {
  query: string;
  count: number;
  results: number;
}

export interface AskSource {
  title: string;
  url: string;
  section: Section;
  kind: 'doc' | 'endpoint';
  method: HttpMethod;
}

export interface ProjectStats {
  guides: number;
  endpoints: number;
  hidden: number;
  changelog: number;
  views: number;
  helpful_yes: number;
  helpful_no: number;
  top_pages: { id: number; title: string; section: Section; kind: 'doc' | 'endpoint'; method: HttpMethod; views: number }[];
  recent_feedback: { id: number; page_id: number; page_title: string; helpful: boolean; comment: string; created_at: string }[];
  top_searches: SearchStat[];
  failed_searches: SearchStat[];
  ai_questions: number;
}

export const ROLE_LABELS: Record<Role, string> = { owner: 'Dono', admin: 'Administrador', editor: 'Editor', viewer: 'Leitor' };
const ROLE_RANK: Record<Role, number> = { viewer: 0, editor: 1, admin: 2, owner: 3 };
export function canRole(role: Role | undefined | null, min: Role): boolean {
  return !!role && ROLE_RANK[role] >= ROLE_RANK[min];
}

export const CHANGELOG_TYPES: Record<ChangelogType, { label: string; tone: string }> = {
  added: { label: 'Novo', tone: 'ok' },
  improved: { label: 'Melhoria', tone: 'info' },
  fixed: { label: 'Correção', tone: 'accent' },
  deprecated: { label: 'Descontinuado', tone: 'warn' },
  removed: { label: 'Removido', tone: 'danger' },
};
