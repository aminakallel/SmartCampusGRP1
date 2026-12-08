"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { LogoMark } from "@/components/site/Header";
import { buttonStyles } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { cn } from "@/lib/cn";
import { useConversations } from "@/components/providers/conversation-provider";
import { NAV_ITEMS } from "@/lib/navigation";
import { useTheme } from "@/components/providers/theme-provider";
import { ROUTES } from "@/lib/routes";
import { PreinscriptionButton } from "@/components/auth/preinscription-button";
import { CreateAccountLink } from "@/components/auth/create-account-link";
import { logout, ROLE_LABELS, useSession } from "@/lib/admin/auth";

const NAV_ICONS: IconName[] = [
  "home",
  "message",
  "graduation-cap",
  "book-open",
  "clipboard-check",
  "info",
];

function ThemeButton() {
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === "dark";

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={isDark ? "Activer le thème clair" : "Activer le thème sombre"}
      className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-surface-muted hover:text-ink"
    >
      <Icon name={isDark ? "sun" : "moon"} size={18} />
    </button>
  );
}

export default function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const user = useSession();
  const {
    conversations,
    activeConversationId,
    createConversation,
    selectConversation,
    renameConversation,
    deleteConversation,
    isHydrated,
    storageError,
  } = useConversations();
  const historyConversations = conversations.filter(
    (conversation) => conversation.messages.length > 0,
  );
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [editingConversation, setEditingConversation] = useState<{
    id: string;
    title: string;
  } | null>(null);
  const [conversationToDelete, setConversationToDelete] = useState<{
    id: string;
    title: string;
  } | null>(null);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMobileOpen(false);
        setEditingConversation(null);
        setConversationToDelete(null);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  if (
    pathname.startsWith("/dashboard") ||
    pathname.startsWith("/connexion") ||
    pathname.startsWith("/inscription") ||
    pathname.startsWith("/mot-de-passe-oublie") ||
    pathname.startsWith("/reinitialiser-mot-de-passe") ||
    pathname.startsWith("/admin")
  ) {
    return <div id="contenu">{children}</div>;
  }

  function startConversation() {
    createConversation();
    router.push(ROUTES.chat);
    setMobileOpen(false);
  }

  function openConversation(id: string) {
    selectConversation(id);
    router.push(ROUTES.chat);
    setMobileOpen(false);
  }

  function toggleCollapsed() {
    setCollapsed((current) => !current);
  }

  function editConversation(id: string, title: string) {
    setEditingConversation({ id, title });
  }

  function removeConversation(id: string, title: string) {
    setConversationToDelete({ id, title });
  }

  return (
    <>
      <div className="flex h-dvh min-h-0 w-full overflow-hidden bg-paper">
      {mobileOpen ? (
        <button
          type="button"
          aria-label="Fermer le menu"
          onClick={() => setMobileOpen(false)}
          className="fixed inset-0 z-40 bg-ink/40 md:hidden"
        />
      ) : null}

      <aside
        aria-label="Navigation principale"
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex h-dvh w-72 flex-col border-r border-line bg-surface transition-[transform,width] duration-150 md:static md:z-auto md:translate-x-0",
          collapsed ? "md:w-20" : "md:w-72",
          mobileOpen ? "translate-x-0" : "-translate-x-full md:translate-x-0",
        )}
      >
        <div
          className={cn(
            "flex h-16 shrink-0 items-center justify-between border-b border-line px-4",
            collapsed && "md:justify-center md:px-2",
          )}
        >
          <Link
            href={ROUTES.home}
            className={cn(
              "flex min-w-0 items-center gap-2.5 text-sm font-semibold text-ink",
              collapsed && "md:justify-center",
            )}
            aria-label="SmartCampus AI, accueil"
          >
            <LogoMark />
            <span className={cn("truncate", collapsed && "md:hidden")}>
              SmartCampus AI
            </span>
          </Link>
          <button
            type="button"
            onClick={toggleCollapsed}
            aria-label={collapsed ? "Développer la barre latérale" : "Réduire la barre latérale"}
            title={collapsed ? "Développer la barre latérale" : "Réduire la barre latérale"}
            className="hidden h-10 w-10 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-surface-muted hover:text-ink md:inline-flex"
          >
            <Icon name="panel-left" size={18} />
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Fermer le menu"
            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-surface-muted md:hidden"
          >
            <Icon name="x" size={18} />
          </button>
        </div>

        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          <div className="px-3 pb-3 pt-4">
            <button
              type="button"
              onClick={startConversation}
              disabled={!isHydrated}
              title="Nouvelle conversation"
              className={cn(
                "flex h-11 w-full items-center gap-3 rounded-lg border border-line px-3 text-left text-sm font-medium text-ink transition-colors hover:bg-paper",
                collapsed && "md:justify-center md:px-0",
              )}
            >
              <Icon name="plus" size={18} className="shrink-0" />
              <span className={cn(collapsed && "md:hidden")}>
                Nouvelle conversation
              </span>
            </button>
          </div>

          <nav aria-label="Pages" className="space-y-1 px-3 pb-4">
            {NAV_ITEMS.map((item, index) => {
              const isActive =
                pathname === item.href ||
                (item.href !== "/" && pathname.startsWith(`${item.href}/`));
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={isActive ? "page" : undefined}
                  title={collapsed ? item.label : undefined}
                  onClick={(event) => {
                    if (item.href === ROUTES.chat) {
                      event.preventDefault();
                      startConversation();
                      return;
                    }
                    setMobileOpen(false);
                  }}
                  className={cn(
                    "flex h-11 items-center gap-3 rounded-lg px-3 text-sm transition-colors",
                    isActive
                      ? "bg-iit/10 font-semibold text-iit"
                      : "text-muted hover:bg-surface-muted hover:text-ink",
                    collapsed && "md:justify-center md:px-0",
                  )}
                >
                  <Icon name={NAV_ICONS[index]} size={18} className="shrink-0" />
                  <span className={cn(collapsed && "md:hidden")}>
                    {item.label}
                  </span>
                </Link>
              );
            })}
          </nav>

          {user && isHydrated ? (
            <section
              aria-label="Historique des conversations"
              className={cn(
                "min-h-0 flex-1 border-t border-line px-3 py-4",
                collapsed && "md:hidden",
              )}
            >
              <h2 className="px-2 text-xs font-semibold text-muted">
                Historique
              </h2>
              {isHydrated && storageError ? (
                <p
                  role="alert"
                  className="mt-2 rounded-lg border border-warning/40 bg-warning/10 px-2 py-2 text-xs leading-5 text-ink"
                >
                  {storageError}
                </p>
              ) : null}
              <div className="mt-2 space-y-1">
                {historyConversations.length === 0 ? (
                  <p className="px-2 py-2 text-xs leading-relaxed text-muted">
                    Vos conversations apparaîtront ici.
                  </p>
                ) : (
                  historyConversations.map((conversation) => (
                    <div
                      key={conversation.id}
                      className={cn(
                        "group flex items-center gap-1 rounded-lg px-1",
                        activeConversationId === conversation.id
                          ? "bg-surface-muted"
                          : "hover:bg-surface-muted",
                      )}
                    >
                      <button
                        type="button"
                        onClick={() => openConversation(conversation.id)}
                        title={conversation.title}
                        aria-current={
                          activeConversationId === conversation.id
                            ? "page"
                            : undefined
                        }
                        className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-md px-2 text-left text-sm text-ink"
                      >
                        <Icon
                          name="message"
                          size={15}
                          className="shrink-0 text-muted"
                        />
                        <span className="truncate">{conversation.title}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          editConversation(conversation.id, conversation.title)
                        }
                        aria-label={`Renommer ${conversation.title}`}
                        title="Renommer"
                        className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-muted opacity-100 hover:bg-paper hover:text-ink focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                      >
                        <Icon name="edit" size={14} />
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          removeConversation(conversation.id, conversation.title)
                        }
                        aria-label={`Supprimer ${conversation.title}`}
                        title="Supprimer"
                        className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-muted opacity-100 hover:bg-paper hover:text-danger focus-visible:opacity-100 md:opacity-0 md:group-hover:opacity-100"
                      >
                        <Icon name="trash" size={14} />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </section>
          ) : null}
        </div>

        <div
          className={cn(
            "flex shrink-0 flex-col gap-2 border-t border-line px-3 py-2",
            collapsed && "md:min-h-14 md:justify-center md:px-1",
          )}
        >
          {collapsed ? (
            <div className="hidden items-center gap-1 md:flex">
              {user ? (
                <span
                  title={user.nom}
                  aria-label={`Connecté : ${user.nom}`}
                  className="inline-flex h-10 w-10 items-center justify-center rounded-lg bg-surface-muted text-xs font-semibold text-ink"
                >
                  {user.nom
                    .split(/\s+/)
                    .map((part) => part[0])
                    .join("")
                    .slice(0, 2)
                    .toUpperCase()}
                </span>
              ) : null}
              <PreinscriptionButton iconOnly />
              <ThemeButton />
            </div>
          ) : (
            <>
              <div className="flex min-h-10 items-center justify-between gap-2">
                <div className="min-w-0">
                  {user ? (
                    <>
                      <p className="truncate text-xs font-medium text-ink">
                        {user.nom}
                      </p>
                      <p className="truncate text-[11px] text-muted">
                        {ROLE_LABELS[user.role]}
                      </p>
                    </>
                  ) : (
                    <>
                      <p className="truncate text-xs font-medium text-ink">
                        Mode autonome
                      </p>
                      <p className="truncate text-[11px] text-muted">
                        Données locales, non synchronisées
                      </p>
                    </>
                  )}
                </div>
                <ThemeButton />
              </div>
              {user ? (
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href={ROUTES.changePassword}
                    onClick={() => setMobileOpen(false)}
                    className={buttonStyles("secondary", "sm")}
                  >
                    Changer le mot de passe
                  </Link>
                  {user.role === "admin" ? (
                    <Link
                      href={ROUTES.dashboard}
                      onClick={() => setMobileOpen(false)}
                      className={buttonStyles("secondary", "sm")}
                    >
                      Tableau de bord Admin
                    </Link>
                  ) : null}
                  <button
                    type="button"
                    onClick={logout}
                    className={buttonStyles("ghost", "sm", "self-start")}
                  >
                    Se déconnecter
                  </button>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  <CreateAccountLink
                    size="sm"
                    onClick={() => setMobileOpen(false)}
                  />
                  <Link
                    href={ROUTES.connexion}
                    onClick={() => setMobileOpen(false)}
                    className={buttonStyles("ghost", "sm")}
                  >
                    Se connecter
                  </Link>
                </div>
              )}
              <PreinscriptionButton />
            </>
          )}
        </div>
      </aside>

      <div className="flex h-dvh min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-surface px-3 md:hidden">
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Ouvrir le menu"
            aria-expanded={mobileOpen}
            className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-ink hover:bg-surface-muted"
          >
            <Icon name="menu" size={20} />
          </button>
          <Link
            href={ROUTES.home}
            className="flex items-center gap-2 text-sm font-semibold text-ink"
          >
            <LogoMark />
            SmartCampus AI
          </Link>
          {user ? (
            <span className="ml-auto max-w-[8rem] truncate text-xs font-medium text-ink">
              {user.nom}
            </span>
          ) : null}
          <PreinscriptionButton iconOnly className={user ? undefined : "ml-auto"} />
          <button
            type="button"
            onClick={startConversation}
            aria-label="Nouvelle conversation"
            className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-ink hover:bg-surface-muted"
          >
            <Icon name="plus" size={19} />
          </button>
        </header>
        <main
          id="contenu"
          className={cn(
            "min-h-0 flex-1",
            pathname === ROUTES.chat ? "overflow-hidden" : "overflow-y-auto",
          )}
        >
          {children}
        </main>
      </div>
      </div>
      {editingConversation ? (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-ink/40 p-4">
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="rename-conversation-title"
            onSubmit={(event) => {
              event.preventDefault();
              renameConversation(
                editingConversation.id,
                editingConversation.title,
              );
              setEditingConversation(null);
            }}
            className="w-full max-w-md rounded-xl border border-line bg-surface p-6 shadow-float"
          >
            <h2
              id="rename-conversation-title"
              className="text-lg font-semibold text-ink"
            >
              Renommer la conversation
            </h2>
            <p className="mt-2 text-sm leading-6 text-muted">
              Le nom est enregistré dans l’historique local de cet appareil.
            </p>
            <label
              htmlFor="conversation-name"
              className="mt-5 block text-sm font-medium text-ink"
            >
              Nom de la conversation
            </label>
            <input
              id="conversation-name"
              autoFocus
              required
              maxLength={80}
              value={editingConversation.title}
              onChange={(event) =>
                setEditingConversation((current) =>
                  current ? { ...current, title: event.target.value } : current,
                )
              }
              className="mt-2 h-11 w-full rounded-lg border border-line bg-surface px-3 text-sm text-ink"
            />
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                onClick={() => setEditingConversation(null)}
                className={buttonStyles("secondary", "sm")}
              >
                Annuler
              </button>
              <button type="submit" className={buttonStyles("primary", "sm")}>
                Enregistrer
              </button>
            </div>
          </form>
        </div>
      ) : null}
      {conversationToDelete ? (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-ink/40 p-4">
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="delete-conversation-title"
            aria-describedby="delete-conversation-description"
            className="w-full max-w-md rounded-xl border border-line bg-surface p-6 shadow-float"
          >
            <h2
              id="delete-conversation-title"
              className="text-lg font-semibold text-ink"
            >
              Supprimer cette conversation ?
            </h2>
            <p
              id="delete-conversation-description"
              className="mt-2 text-sm leading-6 text-muted"
            >
              « {conversationToDelete.title} » sera supprimée de l’historique
              local. Cette action est définitive.
            </p>
            <div className="mt-6 flex justify-end gap-3">
              <button
                type="button"
                onClick={() => setConversationToDelete(null)}
                className={buttonStyles("secondary", "sm")}
              >
                Annuler
              </button>
              <button
                type="button"
                onClick={() => {
                  deleteConversation(conversationToDelete.id);
                  setConversationToDelete(null);
                }}
                className="inline-flex h-11 items-center justify-center rounded-lg bg-danger px-4 text-sm font-semibold text-white transition-colors hover:brightness-110"
              >
                Supprimer
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </>
  );
}
