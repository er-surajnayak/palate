'use client';

import React, { Suspense, useMemo, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Copy,
  LifeBuoy,
  Mail,
  Search,
  X,
} from 'lucide-react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import {
  filterHelpArticles,
  getArticleById,
  getCategoryById,
  HELP_ARTICLES,
  HELP_CATEGORIES,
  type HelpArticle,
  type HelpCategoryId,
} from '@/lib/help-content';

interface HelpCenterViewProps {
  /** Base route path for deep links ('/help' or '/dashboard/help'). */
  basePath: '/help' | '/dashboard/help';
  /** Surface mode adjusts minor copy/chrome for public vs. manager dashboard. */
  variant: 'public' | 'dashboard';
}

function buildHelpHref(
  basePath: string,
  params: { category?: HelpCategoryId | 'all'; article?: string },
): string {
  const sp = new URLSearchParams();
  if (params.category && params.category !== 'all') {
    sp.set('category', params.category);
  }
  if (params.article) {
    sp.set('article', params.article);
  }
  const qs = sp.toString();
  return qs ? `${basePath}?${qs}` : basePath;
}

function ArticleDetail({
  article,
  basePath,
  onSelectCategory,
  onSelectArticle,
  onClearArticle,
}: {
  article: HelpArticle;
  basePath: '/help' | '/dashboard/help';
  onSelectCategory: (categoryId: HelpCategoryId) => void;
  onSelectArticle: (article: HelpArticle) => void;
  onClearArticle: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const category = getCategoryById(article.categoryId);

  const handleCopyLink = async () => {
    const relative = buildHelpHref(basePath, {
      category: article.categoryId,
      article: article.id,
    });
    const url =
      typeof window !== 'undefined' ? `${window.location.origin}${relative}` : relative;
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard API unavailable in restricted contexts; ignore silently.
    }
  };

  return (
    <article
      aria-labelledby="help-article-title"
      className="rounded-3xl border border-border bg-surface p-6 shadow-xs sm:p-8"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={onClearArticle}
          className="inline-flex min-h-11 items-center gap-2 rounded-xl px-2 text-sm font-semibold text-paprika transition hover:text-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden />
          Back to help center
        </button>

        <div className="flex items-center gap-2">
          {category && (
            <button
              type="button"
              onClick={() => onSelectCategory(category.id)}
              className="min-h-9 rounded-full bg-oat px-3.5 py-1 text-xs font-semibold text-espresso transition hover:bg-oat/80 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
            >
              {category.title}
            </button>
          )}
          <button
            type="button"
            onClick={() => void handleCopyLink()}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-porcelain px-3 py-1 text-xs font-semibold text-espresso transition hover:border-espresso/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-herb" aria-hidden />
                Link copied
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                Copy link
              </>
            )}
          </button>
        </div>
      </div>

      <h2
        id="help-article-title"
        className="mt-5 font-display text-2xl font-semibold leading-tight text-espresso sm:text-3xl"
      >
        {article.title}
      </h2>
      <p className="mt-3 text-base leading-7 text-text-muted">{article.summary}</p>

      <section aria-labelledby="steps-heading" className="mt-8">
        <h3
          id="steps-heading"
          className="text-xs font-bold uppercase tracking-[0.16em] text-paprika"
        >
          Steps
        </h3>
        <ol className="mt-4 space-y-3">
          {article.steps.map((step, index) => (
            <li
              key={step}
              className="flex items-start gap-3.5 rounded-2xl border border-border bg-porcelain p-4"
            >
              <span
                aria-hidden
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-paprika text-xs font-bold text-white"
              >
                {index + 1}
              </span>
              <p className="pt-0.5 text-sm leading-6 text-espresso">{step}</p>
            </li>
          ))}
        </ol>
      </section>

      {article.relatedLinks.length > 0 && (
        <section
          aria-labelledby="related-heading"
          className="mt-8 border-t border-border pt-6"
        >
          <h3
            id="related-heading"
            className="text-xs font-bold uppercase tracking-[0.16em] text-text-muted"
          >
            Related links
          </h3>
          <ul className="mt-3 flex flex-wrap gap-2.5">
            {article.relatedLinks.map((rel) => {
              if (rel.articleId) {
                const target = getArticleById(rel.articleId);
                if (!target) return null;
                return (
                  <li key={rel.label}>
                    <button
                      type="button"
                      onClick={() => onSelectArticle(target)}
                      className="inline-flex min-h-11 items-center gap-1.5 rounded-xl border border-border bg-porcelain px-4 py-2 text-sm font-semibold text-espresso transition hover:border-paprika/40 hover:text-paprika focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
                    >
                      <span>{rel.label}</span>
                      <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                    </button>
                  </li>
                );
              }
              if (!rel.href) return null;
              return (
                <li key={rel.label}>
                  <Link
                    href={rel.href}
                    className="inline-flex min-h-11 items-center gap-1.5 rounded-xl border border-border bg-porcelain px-4 py-2 text-sm font-semibold text-paprika transition hover:border-paprika/40 hover:text-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
                  >
                    <span>{rel.label}</span>
                    <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </article>
  );
}

function HelpCenterInner({ basePath, variant }: HelpCenterViewProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [query, setQuery] = useState('');

  const rawCategory = searchParams.get('category');
  const rawArticle = searchParams.get('article');

  const activeArticle = useMemo(() => getArticleById(rawArticle), [rawArticle]);
  const activeCategory: HelpCategoryId | 'all' = useMemo(() => {
    if (activeArticle) return activeArticle.categoryId;
    const matched = getCategoryById(rawCategory);
    return matched ? matched.id : 'all';
  }, [activeArticle, rawCategory]);

  const filteredArticles = useMemo(
    () => filterHelpArticles(query, activeCategory),
    [query, activeCategory],
  );

  const navigateHelp = (params: {
    category?: HelpCategoryId | 'all';
    article?: string;
  }) => {
    router.replace(buildHelpHref(basePath, params), { scroll: false });
  };

  const handleSelectCategory = (categoryId: HelpCategoryId | 'all') => {
    navigateHelp({ category: categoryId });
  };

  const handleSelectArticle = (article: HelpArticle) => {
    navigateHelp({ category: article.categoryId, article: article.id });
  };

  const handleClearArticle = () => {
    navigateHelp({ category: activeCategory });
  };

  const activeCategoryMeta =
    activeCategory !== 'all' ? getCategoryById(activeCategory) : undefined;

  return (
    <div className="space-y-8">
      {/* Hero / Header */}
      <section className="rounded-3xl border border-border bg-surface p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <p className="text-xs font-bold uppercase tracking-[0.18em] text-paprika">
              {variant === 'dashboard' ? 'Palate Manager Support' : 'Palate Help Center'}
            </p>
            <h1 className="mt-2 font-display text-3xl font-semibold leading-tight text-espresso sm:text-4xl">
              How can we help?
            </h1>
            <p className="mt-3 text-sm leading-6 text-text-muted sm:text-base">
              Task-based guides for setting up your restaurant, importing menus,
              configuring table QR codes, and understanding Ask Palate &amp; AI credits.
            </p>
          </div>
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-oat text-paprika">
            <LifeBuoy className="h-6 w-6" aria-hidden />
          </div>
        </div>

        {/* Search */}
        <div className="mt-6">
          <label htmlFor="help-search-input" className="sr-only">
            Search help articles
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-4 h-4 w-4 -translate-y-1/2 text-text-muted"
              aria-hidden
            />
            <input
              id="help-search-input"
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                if (activeArticle) {
                  handleClearArticle();
                }
              }}
              placeholder="Search guides, Menu Studio, QR codes, AI credits…"
              className="min-h-12 w-full rounded-2xl border border-border bg-porcelain py-3 pr-11 pl-11 text-sm text-espresso placeholder:text-text-muted focus:border-paprika focus:ring-2 focus:ring-paprika/20 focus:outline-none"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setQuery('')}
                className="absolute top-1/2 right-2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-xl text-text-muted transition hover:bg-oat/60 hover:text-espresso focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
              >
                <X className="h-4 w-4" aria-hidden />
              </button>
            )}
          </div>
        </div>

        {/* Category pills */}
        <nav aria-label="Help categories" className="mt-5">
          <ul className="flex flex-wrap gap-2">
            <li>
              <button
                type="button"
                aria-pressed={activeCategory === 'all' && !activeArticle}
                onClick={() => handleSelectCategory('all')}
                className={`min-h-10 rounded-full px-4 py-1.5 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika ${
                  activeCategory === 'all' && !activeArticle
                    ? 'bg-espresso text-porcelain'
                    : 'border border-border bg-porcelain text-espresso hover:border-espresso/30 hover:bg-oat/40'
                }`}
              >
                All topics ({HELP_ARTICLES.length})
              </button>
            </li>
            {HELP_CATEGORIES.map((category) => {
              const isSelected = activeCategory === category.id;
              return (
                <li key={category.id}>
                  <button
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => handleSelectCategory(category.id)}
                    className={`min-h-10 rounded-full px-4 py-1.5 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika ${
                      isSelected
                        ? 'bg-paprika text-white'
                        : 'border border-border bg-porcelain text-espresso hover:border-espresso/30 hover:bg-oat/40'
                    }`}
                  >
                    {category.title}
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>
      </section>

      {/* Main content: Article detail OR Category/Search results */}
      {activeArticle ? (
        <ArticleDetail
          article={activeArticle}
          basePath={basePath}
          onSelectCategory={(catId) => handleSelectCategory(catId)}
          onSelectArticle={handleSelectArticle}
          onClearArticle={handleClearArticle}
        />
      ) : (
        <div className="space-y-8">
          {/* Category overview cards when viewing All topics without a search query */}
          {activeCategory === 'all' && !query.trim() && (
            <section aria-labelledby="categories-heading">
              <h2
                id="categories-heading"
                className="font-display text-2xl font-semibold text-espresso"
              >
                Browse by topic
              </h2>
              <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {HELP_CATEGORIES.map((category) => {
                  const count = HELP_ARTICLES.filter(
                    (a) => a.categoryId === category.id,
                  ).length;
                  return (
                    <button
                      key={category.id}
                      type="button"
                      onClick={() => handleSelectCategory(category.id)}
                      className="group flex flex-col justify-between rounded-3xl border border-border bg-surface p-5 text-left transition hover:border-paprika/40 hover:shadow-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
                    >
                      <div>
                        <p className="text-xs font-bold uppercase tracking-[0.14em] text-paprika">
                          {count} {count === 1 ? 'article' : 'articles'}
                        </p>
                        <h3 className="mt-2 font-display text-xl font-semibold text-espresso group-hover:text-paprika">
                          {category.title}
                        </h3>
                        <p className="mt-2 text-sm leading-6 text-text-muted">
                          {category.description}
                        </p>
                      </div>
                      <span className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-paprika">
                        Explore topic
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>
          )}

          {/* Articles list */}
          <section aria-labelledby="articles-heading">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h2
                  id="articles-heading"
                  className="font-display text-2xl font-semibold text-espresso"
                >
                  {activeCategoryMeta ? activeCategoryMeta.title : 'All help articles'}
                </h2>
                {activeCategoryMeta && (
                  <p className="mt-1 text-sm text-text-muted">
                    {activeCategoryMeta.description}
                  </p>
                )}
              </div>
              <p className="text-xs font-semibold text-text-muted">
                {filteredArticles.length}{' '}
                {filteredArticles.length === 1 ? 'article' : 'articles'}
              </p>
            </div>

            {filteredArticles.length === 0 ? (
              <div className="mt-4 rounded-3xl border border-border bg-surface p-8 text-center">
                <p className="font-display text-xl font-semibold text-espresso">
                  No matching articles
                </p>
                <p className="mt-2 text-sm text-text-muted">
                  Try another search term or switch back to all topics.
                </p>
                <div className="mt-5 flex flex-wrap justify-center gap-3">
                  {query && (
                    <button
                      type="button"
                      onClick={() => setQuery('')}
                      className="min-h-11 rounded-xl border border-border bg-porcelain px-4 py-2 text-sm font-semibold text-espresso hover:bg-oat/50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
                    >
                      Clear search
                    </button>
                  )}
                  {activeCategory !== 'all' && (
                    <button
                      type="button"
                      onClick={() => handleSelectCategory('all')}
                      className="min-h-11 rounded-xl bg-paprika px-4 py-2 text-sm font-semibold text-white hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
                    >
                      View all topics
                    </button>
                  )}
                </div>
              </div>
            ) : (
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                {filteredArticles.map((article) => {
                  const cat = getCategoryById(article.categoryId);
                  return (
                    <Link
                      key={article.id}
                      href={buildHelpHref(basePath, {
                        category: article.categoryId,
                        article: article.id,
                      })}
                      onClick={(e) => {
                        e.preventDefault();
                        handleSelectArticle(article);
                      }}
                      className="group flex flex-col justify-between rounded-3xl border border-border bg-surface p-5 transition hover:border-paprika/40 hover:shadow-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
                    >
                      <div>
                        {cat && (
                          <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-paprika">
                            {cat.title}
                          </p>
                        )}
                        <h3 className="mt-2 font-display text-lg font-semibold text-espresso group-hover:text-paprika">
                          {article.title}
                        </h3>
                        <p className="mt-2 text-sm leading-6 text-text-muted">
                          {article.summary}
                        </p>
                      </div>
                      <span className="mt-4 inline-flex items-center gap-1.5 text-xs font-semibold text-paprika">
                        Read guide ({article.steps.length} steps)
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden />
                      </span>
                    </Link>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}

      {/* Support contact footer card */}
      <section
        aria-labelledby="contact-support-heading"
        className="flex flex-wrap items-center justify-between gap-4 rounded-3xl border border-border bg-oat/40 p-6"
      >
        <div>
          <h2
            id="contact-support-heading"
            className="font-display text-xl font-semibold text-espresso"
          >
            Still need a hand?
          </h2>
          <p className="mt-1 text-sm text-text-muted">
            Reach the Nayak Labs team for account, billing, or onboarding help.
          </p>
        </div>
        <a
          href="mailto:nayaklabs.ai@gmail.com"
          className="inline-flex min-h-11 items-center gap-2 rounded-xl bg-espresso px-5 py-2.5 text-sm font-semibold text-porcelain transition hover:bg-espresso/90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-paprika"
        >
          <Mail className="h-4 w-4" aria-hidden />
          Email nayaklabs.ai@gmail.com
        </a>
      </section>
    </div>
  );
}

export function HelpCenterView(props: HelpCenterViewProps) {
  return (
    <Suspense
      fallback={
        <div className="rounded-3xl border border-border bg-surface p-8 text-sm text-text-muted">
          Loading help center…
        </div>
      }
    >
      <HelpCenterInner {...props} />
    </Suspense>
  );
}
