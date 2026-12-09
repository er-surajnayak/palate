import { expect, test } from '@playwright/test';

const SYNTHETIC_MENU_RESPONSE = {
  restaurant: {
    id: '00000000-0000-0000-0000-000000000001',
    name: 'Spice Garden Bistro',
    slug: 'spice-garden-test',
    currency: 'INR',
    timezone: 'Asia/Kolkata',
    branding: {},
  },
  menu_id: '00000000-0000-0000-0000-000000000002',
  menu_name: 'All Day Menu',
  revision_id: '00000000-0000-0000-0000-000000000003',
  revision_number: 2,
  published_at: '2026-12-09T07:00:00Z',
  currency: 'INR',
  tax_status: 'unknown',
  categories: [
    {
      category_id: 'cat_mains',
      name: 'Mains',
      items: [
        {
          item_id: 'item_paneer',
          name: 'Spicy Paneer Tikka',
          description: 'Charred cottage cheese with chili marinade',
          base_price: '220',
          currency: 'INR',
          dietary_type: 'veg',
          availability: 'available',
          is_combo: false,
          ingredients: ['paneer', 'chili'],
          allergen_info: { status: 'stated', declared_allergens: ['dairy'] },
          price_variants: [],
          addon_groups: [],
          combo_components: [],
        },
        {
          item_id: 'item_salad',
          name: 'Light Garden Salad',
          description: 'Fresh greens with lemon dressing',
          base_price: '160',
          currency: 'INR',
          dietary_type: 'veg',
          availability: 'available',
          is_combo: false,
          ingredients: ['lettuce', 'lemon'],
          allergen_info: { status: 'unknown', declared_allergens: [] },
          price_variants: [],
          addon_groups: [],
          combo_components: [],
        },
      ],
      subcategories: [],
    },
    {
      category_id: 'cat_drinks',
      name: 'Beverages',
      items: [
        {
          item_id: 'item_mojito',
          name: 'Mint Mojito',
          description: 'Mint and lime cooler',
          base_price: '110',
          currency: 'INR',
          dietary_type: 'veg',
          availability: 'available',
          is_combo: false,
          ingredients: ['mint', 'lime'],
          allergen_info: { status: 'none_declared', declared_allergens: [] },
          price_variants: [],
          addon_groups: [],
          combo_components: [],
        },
      ],
      subcategories: [],
    },
  ],
};

test('Ask Palate Phase 4C: lazy session, meal plan shortlist, retry, 410 recovery, and offline', async ({
  page,
  context,
}) => {
  page.on('pageerror', (e) => console.error('PW_PAGEERROR:', e.message));
  page.on('console', (m) => {
    if (m.type() === 'error') console.error('PW_CONSOLE_ERROR:', m.text());
  });
  await page.setViewportSize({ width: 390, height: 844 });

  await page.route('**/api/v1/public/restaurants/spice-garden-test/menu*', async (route) => {
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(SYNTHETIC_MENU_RESPONSE),
    });
  });

  let createCalls = 0;
  let streamCalls = 0;
  const idempotencyKeys: string[] = [];

  await page.route('**/api/v1/public/restaurants/spice-garden-test/conversations', async (route) => {
    if (route.request().method() === 'POST') {
      createCalls += 1;
      await route.fulfill({
        status: 201,
        contentType: 'application/json',
        body: JSON.stringify({
          session_token: `sess-${createCalls}`,
          restaurant_id: SYNTHETIC_MENU_RESPONSE.restaurant.id,
          menu_id: SYNTHETIC_MENU_RESPONSE.menu_id,
          published_revision_number: 2,
          table_number: 'T4',
          status: 'active',
          preferences: {
            group_size: 1,
            diners: [],
            budget_minor: null,
            budget_scope: 'total',
            exclusions: [],
            allergens_to_avoid: [],
            taste_preferences: [],
            preferred_categories: [],
            meal_composition: [],
            require_confirmed_available: false,
          },
          messages: [],
          created_at: new Date().toISOString(),
          expires_at: new Date(Date.now() + 3600_000).toISOString(),
        }),
      });
      return;
    }
    await route.continue();
  });

  await page.route('**/api/v1/public/restaurants/spice-garden-test/conversations/*/messages/stream', async (route) => {
    streamCalls += 1;
    const key = (route.request().postDataJSON() as { client_request_id?: string }).client_request_id ?? '';
    if (key) idempotencyKeys.push(key);

    // First call simulates 503 provider outage so we can verify Retry preserves the request ID
    if (streamCalls === 1) {
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Provider temporarily busy' }),
      });
      return;
    }

    // Second call (Retry) succeeds with MealCombinationCard + BudgetSummary
    const payload = {
      session_token: 'sess-1',
      status: 'ok',
      message: 'Here is a spicy group meal with drinks under ₹800!',
      recommendations: [
        {
          item_id: 'item_paneer',
          name: 'Spicy Paneer Tikka',
          category: 'Mains',
          subcategory: null,
          variant_id: null,
          variant_label: null,
          addon_ids: [],
          addon_labels: [],
          combo_selections: [],
          combo_labels: [],
          quantity: 1,
          unit_price_minor: 22000,
          price_display: '₹220',
          dietary_type: 'veg',
          availability: 'available',
          allergen_info: { status: 'stated', declared_allergens: ['dairy'] },
          assigned_diner: 'Diner 1',
          explanation: 'Charred spicy paneer.',
        },
        {
          item_id: 'item_mojito',
          name: 'Mint Mojito',
          category: 'Beverages',
          subcategory: null,
          variant_id: null,
          variant_label: null,
          addon_ids: [],
          addon_labels: [],
          combo_selections: [],
          combo_labels: [],
          quantity: 1,
          unit_price_minor: 11000,
          price_display: '₹110',
          dietary_type: 'veg',
          availability: 'available',
          allergen_info: { status: 'none_declared', declared_allergens: [] },
          assigned_diner: 'Diner 2',
          explanation: 'Refreshing mint lime cooler.',
        },
      ],
      comparison: null,
      meal_combination: {
        title: 'Suggested Group Meal',
        items: [
          {
            item_id: 'item_paneer',
            name: 'Spicy Paneer Tikka',
            category: 'Mains',
            subcategory: null,
            variant_id: null,
            variant_label: null,
            addon_ids: [],
            addon_labels: [],
            combo_selections: [],
            combo_labels: [],
            quantity: 1,
            unit_price_minor: 22000,
            price_display: '₹220',
            dietary_type: 'veg',
            availability: 'available',
            allergen_status: 'stated',
            declared_allergens: ['dairy'],
            assigned_diner: 'Diner 1',
            explanation: 'Charred spicy paneer.',
          },
          {
            item_id: 'item_mojito',
            name: 'Mint Mojito',
            category: 'Beverages',
            subcategory: null,
            variant_id: null,
            variant_label: null,
            addon_ids: [],
            addon_labels: [],
            combo_selections: [],
            combo_labels: [],
            quantity: 1,
            unit_price_minor: 11000,
            price_display: '₹110',
            dietary_type: 'veg',
            availability: 'available',
            allergen_status: 'none_declared',
            declared_allergens: [],
            assigned_diner: 'Diner 2',
            explanation: 'Refreshing mint lime cooler.',
          },
        ],
        total_minor: 33000,
        total_display: '₹330',
        is_partial_match: false,
        partial_match_note: null,
      },
      budget_summary: {
        budget_minor: 80000,
        budget_display: '₹800',
        estimated_total_minor: 33000,
        estimated_total_display: '₹330',
        within_budget: true,
      },
      clarification_options: [],
      safety_warnings: [],
      preferences: {
        group_size: 3,
        diners: [{ diner_label: 'Diner 1', dietary_types: ['veg'], allergens_to_avoid: [], exclusions: [] }],
        budget_minor: 80000,
        budget_scope: 'total',
        exclusions: [],
        allergens_to_avoid: [],
        taste_preferences: ['spicy'],
        preferred_categories: [],
        meal_composition: ['drinks'],
        require_confirmed_available: false,
      },
      menu_id: SYNTHETIC_MENU_RESPONSE.menu_id,
      revision_number: 2,
      published_at: SYNTHETIC_MENU_RESPONSE.published_at,
    };

    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      headers: { 'Cache-Control': 'no-store' },
      body: `event: status\ndata: {"stage":"validated"}\n\nevent: validated_response\ndata: ${JSON.stringify(payload)}\n\nevent: done\ndata: {"status":"ok"}\n\n`,
    });
  });

  await page.goto('/m/spice-garden-test?table=T4');
  await expect(page.getByRole('heading', { name: 'Spice Garden Bistro' })).toBeVisible();

  // Session must be lazy: zero session POSTs before user opens Ask Palate & sends a message
  await page.getByRole('button', { name: /Ask Palate/i }).click();
  expect(createCalls).toBe(0);

  // Send message -> hits 503 -> click Retry -> reuses the request ID & succeeds
  await page.getByRole('button', { name: /We are 3 people, 1 vegetarian, budget ₹800/i }).click();
  await expect(page.getByText(/temporarily busy/i)).toBeVisible();
  await page.getByRole('button', { name: 'Retry' }).click();

  await expect(page.getByText('Suggested Group Meal')).toBeVisible();
  await expect(page.getByText('3 diners · 1 veg')).toBeVisible();
  await expect(page.getByText('Budget ₹800 (total)')).toBeVisible();
  expect(idempotencyKeys.length).toBe(2);
  expect(idempotencyKeys[0]).toBe(idempotencyKeys[1]);

  // Add entire meal to shortlist -> floating shortlist bar shows 2 items · ₹330
  await page.getByRole('button', { name: /Add Entire Meal to Shortlist/i }).click();
  await expect(page.getByRole('button', { name: /Shortlist · 2 items/i })).toBeVisible();

  // Open dish detail directly from meal card
  await page.getByRole('button', { name: /Spicy Paneer Tikka/i }).first().click();
  await expect(page.getByText('Charred cottage cheese with chili marinade')).toBeVisible();
  await page.getByLabel('Close').click();

  // Open shortlist & click "Ask Palate about Shortlist"
  await page.getByRole('button', { name: /Shortlist · 2 items/i }).click();
  await page.getByRole('button', { name: /Ask Palate about Shortlist/i }).click();
  await expect(page.getByText(/Tell me about my shortlisted items/i)).toBeVisible();

  // Offline handling
  await context.setOffline(true);
  await expect(page.getByText(/Ask Palate requires an internet connection/i)).toBeVisible();
  await expect(page.getByLabel('Send message')).toBeDisabled();
  await context.setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event('online'))).catch(() => {});

  // 410 expired session recovery + DishComparisonCard + mid-session revision update
  let turnAfterOffline = 0;
  await page.unroute('**/api/v1/public/restaurants/spice-garden-test/conversations/*/messages/stream');
  await page.route('**/api/v1/public/restaurants/spice-garden-test/conversations/*/messages/stream', async (route) => {
    turnAfterOffline += 1;
    if (turnAfterOffline === 1) {
      await route.fulfill({
        status: 410,
        contentType: 'application/json',
        body: JSON.stringify({ detail: 'Session expired' }),
      });
      return;
    }
    const comparePayload = {
      session_token: 'sess-2',
      status: 'ok',
      message: 'Comparing Spicy Paneer Tikka and Light Garden Salad.',
      recommendations: [
        {
          item_id: 'item_paneer',
          name: 'Spicy Paneer Tikka',
          category: 'Mains',
          subcategory: null,
          variant_id: null,
          variant_label: null,
          addon_ids: [],
          addon_labels: [],
          combo_selections: [],
          combo_labels: [],
          quantity: 1,
          unit_price_minor: 22000,
          price_display: '₹220',
          dietary_type: 'veg',
          availability: 'available',
          allergen_status: 'stated',
          declared_allergens: ['dairy'],
          assigned_diner: null,
          explanation: 'Charred spicy paneer.',
        },
        {
          item_id: 'item_salad',
          name: 'Light Garden Salad',
          category: 'Mains',
          subcategory: null,
          variant_id: null,
          variant_label: null,
          addon_ids: [],
          addon_labels: [],
          combo_selections: [],
          combo_labels: [],
          quantity: 1,
          unit_price_minor: 16000,
          price_display: '₹160',
          dietary_type: 'veg',
          availability: 'available',
          allergen_status: 'unknown',
          declared_allergens: [],
          assigned_diner: null,
          explanation: 'Fresh greens with lemon dressing.',
        },
      ],
      comparison: {
        title: 'Dish Comparison',
        items: [
          {
            item_id: 'item_paneer',
            name: 'Spicy Paneer Tikka',
            category: 'Mains',
            subcategory: null,
            variant_id: null,
            variant_label: null,
            addon_ids: [],
            addon_labels: [],
            combo_selections: [],
            combo_labels: [],
            quantity: 1,
            unit_price_minor: 22000,
            price_display: '₹220',
            dietary_type: 'veg',
            availability: 'available',
            allergen_status: 'stated',
            declared_allergens: ['dairy'],
            assigned_diner: null,
            explanation: 'Charred spicy paneer.',
          },
          {
            item_id: 'item_salad',
            name: 'Light Garden Salad',
            category: 'Mains',
            subcategory: null,
            variant_id: null,
            variant_label: null,
            addon_ids: [],
            addon_labels: [],
            combo_selections: [],
            combo_labels: [],
            quantity: 1,
            unit_price_minor: 16000,
            price_display: '₹160',
            dietary_type: 'veg',
            availability: 'available',
            allergen_status: 'unknown',
            declared_allergens: [],
            assigned_diner: null,
            explanation: 'Fresh greens with lemon dressing.',
          },
        ],
      },
      meal_combination: null,
      budget_summary: null,
      clarification_options: [],
      safety_warnings: ['Menu was updated during your session; recommendations reflect the latest revision.'],
      preferences: {
        group_size: 1,
        diners: [],
        budget_minor: null,
        budget_scope: 'total',
        exclusions: [],
        allergens_to_avoid: [],
        taste_preferences: [],
        preferred_categories: [],
        meal_composition: [],
        require_confirmed_available: false,
      },
      menu_id: SYNTHETIC_MENU_RESPONSE.menu_id,
      revision_number: 3,
      published_at: new Date().toISOString(),
    };
    await route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      headers: { 'Cache-Control': 'no-store' },
      body: `event: status\ndata: {"stage":"validated"}\n\nevent: validated_response\ndata: ${JSON.stringify(comparePayload)}\n\nevent: done\ndata: {"status":"ok"}\n\n`,
    });
  });

  // Verify narrow mobile width (360px) keeps shortlist header pill single-line
  await page.setViewportSize({ width: 360, height: 844 });
  const pillBox = await page.getByRole('button', { name: /Shortlist · 2 items/i }).boundingBox();
  expect(pillBox).not.toBeNull();
  expect(pillBox!.height).toBeLessThanOrEqual(40);
  await page.setViewportSize({ width: 390, height: 844 });

  const callsBefore410 = createCalls;
  await page.getByLabel(/Ask Palate about the menu/i).fill('Compare paneer and salad');
  await page.getByLabel('Send message').click();
  await expect(page.getByText('Dish Comparison')).toBeVisible({ timeout: 10_000 });
  expect(createCalls).toBeGreaterThan(callsBefore410);
  await expect(page.getByText(/previous chat session expired/i)).toBeVisible();
  // Stale conversation history and old active preferences from expired session must be cleared
  await expect(page.getByText('Suggested Group Meal')).toBeHidden();
  await expect(page.getByText('Budget ₹800 (total)')).toBeHidden();
  await expect(page.getByText(/Menu was updated during your session/i)).toBeVisible();

  // Verify session token is scoped to slug:menuId in sessionStorage
  const scopedKey = await page.evaluate(() =>
    window.sessionStorage.getItem('palate:chat-session:spice-garden-test:00000000-0000-0000-0000-000000000002')
  );
  expect(scopedKey).toContain(`sess-${createCalls}`);
});
