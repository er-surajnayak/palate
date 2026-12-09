'use client';

import React from 'react';
import {
  AlertTriangle,
  Check,
  ChevronRight,
  Plus,
  Scale,
  ShoppingBag,
  Users,
  Utensils,
  Wallet,
  X,
} from 'lucide-react';
import type {
  BudgetSummaryCardData,
  DiningPreferences,
  DishComparisonCardData,
  MealCombinationCardData,
  RecommendationCardData,
} from '@/lib/customer/ask-palate-api';
import { formatMinorUnits } from '@/lib/customer/pricing';
import { DietaryPill } from './DishDetailSheet';
import { Badge, Button } from './ui';

export function RecommendationCardItem({
  card,
  onOpenDish,
  onAddRecommendation,
  added,
}: {
  card: RecommendationCardData;
  onOpenDish: (itemId: string) => void;
  onAddRecommendation: (card: RecommendationCardData) => void;
  added?: boolean;
}) {
  const options = [
    card.variant_label,
    ...(card.addon_labels ?? []),
    ...(card.combo_labels ?? []),
  ].filter(Boolean);

  return (
    <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-3.5 space-y-2.5 shadow-xs">
      <div className="flex items-start justify-between gap-2.5">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <DietaryPill dietaryType={card.dietary_type} />
            {card.assigned_diner && (
              <Badge className="bg-[var(--palate-accent)]/12 text-[var(--palate-accent)]">
                <Users className="h-3 w-3" /> {card.assigned_diner}
              </Badge>
            )}
            {card.availability === 'unknown' && (
              <Badge className="bg-[var(--palate-surface-muted)] text-[var(--palate-ink-muted)]">
                Confirm availability
              </Badge>
            )}
            {card.availability === 'unavailable' && (
              <Badge className="bg-red-500/15 text-[var(--palate-nonveg)]">Unavailable</Badge>
            )}
          </div>
          <h4 className="text-sm font-semibold text-[var(--palate-ink)] leading-snug">
            {(card.quantity ?? 1) > 1 ? `${card.quantity}× ` : ''}
            {card.name}
          </h4>
          <p className="text-[11px] text-[var(--palate-ink-muted)]">
            {card.category}
            {card.subcategory ? ` · ${card.subcategory}` : ''}
          </p>
        </div>
        <span className="shrink-0 text-sm font-bold text-[var(--palate-ink)]">
          {card.price_display}
        </span>
      </div>

      {options.length > 0 && (
        <p className="text-xs text-[var(--palate-ink-muted)] rounded-lg bg-[var(--palate-surface-muted)] px-2.5 py-1.5">
          Selected: {options.join(' · ')}
        </p>
      )}

      {card.explanation && (
        <p className="text-xs leading-relaxed text-[var(--palate-ink-muted)]">{card.explanation}</p>
      )}

      {card.allergen_status === 'stated' && (card.declared_allergens?.length ?? 0) > 0 && (
        <p className="text-[11px] text-amber-700 dark:text-amber-300 flex items-center gap-1">
          <AlertTriangle className="h-3 w-3 shrink-0" />
          Contains: {card.declared_allergens!.join(', ')}
        </p>
      )}
      {card.allergen_status === 'unknown' && (
        <p className="text-[11px] text-[var(--palate-ink-muted)] flex items-center gap-1">
          <AlertTriangle className="h-3 w-3 shrink-0 text-amber-500" />
          Allergen info unknown — confirm with staff
        </p>
      )}

      <div className="flex items-center gap-2 pt-1">
        <button
          type="button"
          onClick={() => onOpenDish(card.item_id)}
          className="inline-flex min-h-[36px] items-center gap-1 rounded-xl border border-[var(--palate-border)] px-3 text-xs font-medium text-[var(--palate-ink)] transition hover:border-[var(--palate-accent)]"
        >
          Details <ChevronRight className="h-3.5 w-3.5" />
        </button>
        <Button
          type="button"
          size="sm"
          variant={added ? 'outline' : 'primary'}
          disabled={card.availability === 'unavailable'}
          onClick={() => onAddRecommendation(card)}
          className="min-h-[36px] flex-1"
        >
          {added ? (
            <>
              <Check className="h-3.5 w-3.5" /> Added to Shortlist
            </>
          ) : (
            <>
              <Plus className="h-3.5 w-3.5" /> Add to Shortlist
            </>
          )}
        </Button>
      </div>
    </div>
  );
}

export function DishComparisonCardView({
  comparison,
  onOpenDish,
  onAddRecommendation,
}: {
  comparison: DishComparisonCardData;
  onOpenDish: (itemId: string) => void;
  onAddRecommendation: (card: RecommendationCardData) => void;
}) {
  const items = comparison.items ?? [];
  if (items.length === 0) return null;

  return (
    <div className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-3.5 space-y-3">
      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
        <Scale className="h-3.5 w-3.5 text-[var(--palate-accent)]" />
        {comparison.title}
      </div>
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {items.map((item) => (
          <div
            key={`${item.item_id}:${item.variant_id ?? 'base'}`}
            className="rounded-xl border border-[var(--palate-border)] bg-[var(--palate-bg)] p-3 flex flex-col justify-between gap-2"
          >
            <div className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <DietaryPill dietaryType={item.dietary_type} />
                <span className="text-xs font-bold text-[var(--palate-ink)]">
                  {item.price_display}
                </span>
              </div>
              <p className="text-sm font-semibold text-[var(--palate-ink)]">{item.name}</p>
              <p className="text-[11px] text-[var(--palate-ink-muted)]">{item.category}</p>
              {item.explanation && (
                <p className="text-xs text-[var(--palate-ink-muted)]">{item.explanation}</p>
              )}
            </div>
            <div className="flex items-center gap-1.5 pt-1">
              <button
                type="button"
                onClick={() => onOpenDish(item.item_id)}
                className="flex-1 min-h-[34px] rounded-lg border border-[var(--palate-border)] py-1.5 text-xs font-medium text-[var(--palate-ink)] hover:border-[var(--palate-accent)]"
              >
                Inspect
              </button>
              <button
                type="button"
                disabled={item.availability === 'unavailable'}
                onClick={() => onAddRecommendation(item)}
                className="flex-1 min-h-[34px] rounded-lg bg-[var(--palate-accent)] py-1.5 text-xs font-semibold text-[var(--palate-accent-ink)] disabled:opacity-45"
              >
                + Shortlist
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function MealCombinationCardView({
  meal,
  onAddMeal,
  onOpenDish,
}: {
  meal: MealCombinationCardData;
  onAddMeal: (items: RecommendationCardData[]) => void;
  onOpenDish: (itemId: string) => void;
}) {
  const items = meal.items ?? [];
  if (items.length === 0) return null;

  return (
    <div className="rounded-2xl border border-[var(--palate-accent)]/35 bg-[var(--palate-surface)] p-3.5 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--palate-accent)]">
          <Utensils className="h-3.5 w-3.5" />
          {meal.title}
        </span>
        <span className="text-sm font-bold text-[var(--palate-ink)]">
          Est. {meal.total_display}
        </span>
      </div>

      {meal.is_partial_match && meal.partial_match_note && (
        <div className="rounded-xl bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
          {meal.partial_match_note}
        </div>
      )}

      <div className="divide-y divide-[var(--palate-border)] rounded-xl border border-[var(--palate-border)] bg-[var(--palate-bg)]">
        {items.map((it, idx) => (
          <button
            key={`${it.item_id}:${idx}`}
            type="button"
            onClick={() => onOpenDish(it.item_id)}
            className="flex w-full min-h-[40px] items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-[var(--palate-surface-muted)]/60"
          >
            <span className="min-w-0 flex-1 truncate">
              <span className="font-medium text-[var(--palate-ink)]">
                {(it.quantity ?? 1) > 1 ? `${it.quantity}× ` : ''}
                {it.name}
              </span>
              {it.assigned_diner && (
                <span className="ml-1.5 text-[11px] text-[var(--palate-accent)]">
                  ({it.assigned_diner})
                </span>
              )}
            </span>
            <span className="shrink-0 font-semibold text-[var(--palate-ink)]">
              {it.price_display}
            </span>
          </button>
        ))}
      </div>

      <Button
        type="button"
        size="sm"
        className="w-full min-h-[40px]"
        onClick={() => onAddMeal(items)}
      >
        <ShoppingBag className="h-3.5 w-3.5" /> Add Entire Meal to Shortlist
      </Button>
    </div>
  );
}

export function BudgetSummaryCardView({ summary }: { summary: BudgetSummaryCardData }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--palate-border)] bg-[var(--palate-surface-muted)] px-3 py-2 text-xs">
      <div className="flex items-center gap-2 text-[var(--palate-ink)]">
        <Wallet className="h-3.5 w-3.5 text-[var(--palate-accent)]" />
        <span>
          Est. total: <strong>{summary.estimated_total_display}</strong>
          {summary.budget_display ? ` / Budget ${summary.budget_display}` : ''}
        </span>
      </div>
      {summary.within_budget === true && (
        <Badge className="bg-[var(--palate-veg)]/15 text-[var(--palate-veg)]">Within budget</Badge>
      )}
      {summary.within_budget === false && (
        <Badge className="bg-red-500/15 text-[var(--palate-nonveg)]">Over budget</Badge>
      )}
    </div>
  );
}

export function ActivePreferencesBar({
  preferences,
  currency,
  disabled,
  onQuickPrompt,
  onResetSession,
}: {
  preferences: DiningPreferences | null;
  currency: string;
  disabled?: boolean;
  onQuickPrompt: (prompt: string) => void;
  onResetSession: () => void;
}) {
  if (!preferences) return null;

  const chips: Array<{ label: string; clearPrompt?: string }> = [];
  const groupSize = preferences.group_size ?? 1;
  if (groupSize > 1) {
    const vegCount = (preferences.diners ?? []).filter((d) =>
      (d.dietary_types ?? []).includes('veg')
    ).length;
    chips.push({
      label:
        vegCount > 0
          ? `${groupSize} diners · ${vegCount} veg`
          : `${groupSize} diners`,
      clearPrompt: 'Just for 1 person instead',
    });
  } else if ((preferences.diners ?? []).length > 0 && (preferences.diners![0].dietary_types?.length ?? 0) > 0) {
    chips.push({
      label: preferences.diners![0].dietary_types!.join(', '),
    });
  }

  if (preferences.budget_minor != null) {
    chips.push({
      label: `Budget ${formatMinorUnits(preferences.budget_minor, currency)} (${preferences.budget_scope === 'per_person' ? 'per person' : 'total'})`,
      clearPrompt: 'Remove the budget limit and show all matching options',
    });
  }
  for (const t of preferences.taste_preferences ?? []) {
    chips.push({
      label: `Taste: ${t}`,
      clearPrompt: `No need for ${t} preference anymore`,
    });
  }
  for (const m of preferences.meal_composition ?? []) {
    chips.push({
      label: `Include: ${m}`,
      clearPrompt: `Skip ${m} requirement`,
    });
  }
  for (const ex of preferences.exclusions ?? []) {
    chips.push({ label: `No ${ex}` });
  }
  for (const al of preferences.allergens_to_avoid ?? []) {
    chips.push({ label: `Avoid ${al}` });
  }

  if (chips.length === 0) return null;

  return (
    <div className="mb-2 flex flex-wrap items-center gap-1.5 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3 py-2">
      <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)] mr-1">
        Active:
      </span>
      {chips.map((chip) => (
        <span
          key={chip.label}
          className="inline-flex items-center gap-1 rounded-full bg-[var(--palate-surface-muted)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--palate-ink)]"
        >
          {chip.label}
          {chip.clearPrompt && !disabled && (
            <button
              type="button"
              aria-label={`Change ${chip.label}`}
              onClick={() => onQuickPrompt(chip.clearPrompt!)}
              className="rounded-full p-0.5 hover:bg-[var(--palate-border)]"
            >
              <X className="h-2.5 w-2.5" />
            </button>
          )}
        </span>
      ))}
      <button
        type="button"
        disabled={disabled}
        onClick={onResetSession}
        className="ml-auto text-[11px] font-medium text-[var(--palate-accent)] hover:underline disabled:opacity-45"
      >
        Clear all
      </button>
    </div>
  );
}
