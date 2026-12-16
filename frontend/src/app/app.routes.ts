import { Routes } from '@angular/router';
import { authGuard, guestGuard } from './core/auth.service';

const docsChildren: Routes = [
  { path: '', loadComponent: () => import('./features/docs/docs-home').then((m) => m.DocsHome) },
  { path: 'changelog', loadComponent: () => import('./features/docs/changelog-page').then((m) => m.ChangelogPage) },
  { path: ':section/:pageSlug', loadComponent: () => import('./features/docs/docs-page').then((m) => m.DocsPage) },
];

export const routes: Routes = [
  // Visitante vê as documentações públicas (sem login); quem está logado vai para o painel.
  { path: '', pathMatch: 'full', canActivate: [guestGuard], loadComponent: () => import('./features/docs/portal-home').then((m) => m.PortalHome) },
  { path: 'login', canActivate: [guestGuard], loadComponent: () => import('./features/auth/auth-page').then((m) => m.AuthPage) },
  { path: 'dashboard', canActivate: [authGuard], loadComponent: () => import('./features/dashboard/projects-page').then((m) => m.ProjectsPage) },
  {
    path: 'dashboard/:projectId',
    canActivate: [authGuard],
    loadComponent: () => import('./features/admin/admin-shell').then((m) => m.AdminShell),
    children: [
      { path: '', loadComponent: () => import('./features/admin/overview-page').then((m) => m.OverviewPage) },
      { path: 'pages/:pageId', loadComponent: () => import('./features/admin/page-editor').then((m) => m.PageEditor) },
      { path: 'changelog', loadComponent: () => import('./features/admin/changelog-admin').then((m) => m.ChangelogAdmin) },
      { path: 'import', loadComponent: () => import('./features/admin/import-page').then((m) => m.ImportPage) },
      { path: 'settings', loadComponent: () => import('./features/admin/settings-page').then((m) => m.SettingsPage) },
    ],
  },
  { path: 'account', canActivate: [authGuard], loadComponent: () => import('./features/dashboard/account-page').then((m) => m.AccountPage) },
  // A mesma documentação, na versão padrão ou em uma versão específica (/v/2.0/...).
  { path: 'docs/:slug/v/:version', loadComponent: () => import('./features/docs/docs-shell').then((m) => m.DocsShell), children: docsChildren },
  { path: 'docs/:slug', loadComponent: () => import('./features/docs/docs-shell').then((m) => m.DocsShell), children: docsChildren },
  { path: '**', loadComponent: () => import('./features/not-found').then((m) => m.NotFound) },
];
