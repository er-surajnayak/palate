/** Typed component contracts for Phase 4 Ask Palate conversational AI integration. */

export interface AskPalateContext {
  restaurantSlug: string;
  restaurantName: string;
  menuId: string;
  currency: string;
  tableNumber?: string | null;
}

export interface AskPalateRecommendationCard {
  itemId: string;
  name: string;
  priceDisplay: string;
  dietaryType: string;
  reason: string;
  allergenWarning?: string;
}

export interface AskPalateComparisonCard {
  title: string;
  items: Array<{
    itemId: string;
    name: string;
    priceDisplay: string;
    dietaryType: string;
    highlights: string[];
  }>;
}

export interface AskPalateMealComboCard {
  title: string;
  items: Array<{ itemId: string; name: string; priceDisplay: string }>;
  totalDisplay: string;
  serves?: string;
}

export interface AskPalateBudgetSummary {
  budgetDisplay: string;
  estimatedTotalDisplay: string;
  withinBudget: boolean;
}

export interface AskPalateMessage {
  id: string;
  role: 'user' | 'assistant' | 'system_notice';
  text: string;
  createdAt: string;
  recommendations?: AskPalateRecommendationCard[];
  comparison?: AskPalateComparisonCard;
  mealCombo?: AskPalateMealComboCard;
  budgetSummary?: AskPalateBudgetSummary;
  clarificationOptions?: string[];
  isError?: boolean;
}
