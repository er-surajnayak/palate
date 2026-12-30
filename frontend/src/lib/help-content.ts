export interface HelpRelatedLink {
  label: string;
  /** App route (e.g. '/dashboard/menu') or internal article reference when articleId is set. */
  href?: string;
  /** Target article ID for in-place deep-linking within the Help Center. */
  articleId?: string;
  external?: boolean;
}

export interface HelpArticle {
  id: string;
  categoryId: HelpCategoryId;
  title: string;
  summary: string;
  steps: string[];
  relatedLinks: HelpRelatedLink[];
}

export type HelpCategoryId =
  | 'getting-started'
  | 'menu-studio-imports'
  | 'ask-palate-ai-credits'
  | 'tables-qr-guest-ordering'
  | 'billing-subscription'
  | 'account-access'
  | 'troubleshooting';

export interface HelpCategory {
  id: HelpCategoryId;
  title: string;
  description: string;
}

export const HELP_CATEGORIES: HelpCategory[] = [
  {
    id: 'getting-started',
    title: 'Getting started',
    description: 'Set up your restaurant workspace, publish your first menu, and go live.',
  },
  {
    id: 'menu-studio-imports',
    title: 'Menu Studio & imports',
    description: 'Upload menu photos, PDFs, or spreadsheets and refine items in Menu Studio.',
  },
  {
    id: 'ask-palate-ai-credits',
    title: 'Ask Palate & AI credits',
    description: 'How conversational dining recommendations and AI credit usage work.',
  },
  {
    id: 'tables-qr-guest-ordering',
    title: 'Tables/QR & guest ordering help',
    description: 'Generate table QR codes, manage guest ordering, and route orders to the kitchen.',
  },
  {
    id: 'billing-subscription',
    title: 'Billing & subscription',
    description: 'Paid plans, trial access, invoices, and plan upgrades.',
  },
  {
    id: 'account-access',
    title: 'Account & access',
    description: 'Owner sign-in, Kitchen Manager accounts, team roles, and password recovery.',
  },
  {
    id: 'troubleshooting',
    title: 'Troubleshooting',
    description: 'Resolve common import, QR scan, kitchen display, and sign-in issues.',
  },
];

export const HELP_ARTICLES: HelpArticle[] = [
  // 1. Getting started
  {
    id: 'create-restaurant-workspace',
    categoryId: 'getting-started',
    title: 'Create your restaurant workspace',
    summary:
      'Set up your restaurant profile, currency, and timezone so your digital menu and QR codes are ready for guests.',
    steps: [
      'Sign in as a restaurant owner and open Palate Manager.',
      'Select Create restaurant from the onboarding checklist or the Restaurants switcher in the sidebar.',
      'Enter your restaurant name, city or locality, currency, and timezone.',
      'Save your profile to unlock menu imports, table QR generation, and live ordering.',
    ],
    relatedLinks: [
      { label: 'Restaurant settings', href: '/dashboard/settings' },
      { label: 'Restaurants switcher', href: '/dashboard/restaurants' },
      { label: 'Import your first menu', articleId: 'upload-and-import-menu' },
    ],
  },
  {
    id: 'go-live-checklist',
    categoryId: 'getting-started',
    title: 'Go-live checklist for your dining room',
    summary:
      'Verify the essential steps before placing printed QR codes on guest tables.',
    steps: [
      'Confirm your restaurant details and opening currency in Settings.',
      'Import or add your menu items and publish your draft menu revision.',
      'Create your tables in Tables & QR and download or print the generated QR codes.',
      'Scan one table QR code with your phone to test browsing, Ask Palate, and placing a test order.',
    ],
    relatedLinks: [
      { label: 'Dashboard overview', href: '/dashboard' },
      { label: 'Tables & QR setup', articleId: 'create-tables-and-qr-codes' },
      { label: 'Publish menu changes', articleId: 'edit-and-publish-menu' },
    ],
  },

  // 2. Menu Studio & imports
  {
    id: 'upload-and-import-menu',
    categoryId: 'menu-studio-imports',
    title: 'Upload and import a menu (photo, PDF, CSV, or Excel)',
    summary:
      'Turn an existing menu file into a structured digital menu using Palate AI ingestion.',
    steps: [
      'Open Menu management in Palate Manager and go to Import.',
      'Upload a clear photo, PDF, CSV, or Excel spreadsheet of your menu.',
      'Wait for extraction to finish, then open the Review queue to check item names, prices, categories, and dietary tags.',
      'Approve the extracted items to move them into your menu draft.',
    ],
    relatedLinks: [
      { label: 'Open Menu import', href: '/dashboard/import' },
      { label: 'Review extracted items', href: '/dashboard/review' },
      { label: 'Fix blurry or partial imports', articleId: 'fix-menu-import-issues' },
    ],
  },
  {
    id: 'edit-and-publish-menu',
    categoryId: 'menu-studio-imports',
    title: 'Edit dishes in Menu Studio and publish updates',
    summary:
      'Refine descriptions, variants, availability, and voice-dictated edits before publishing to live guest QR menus.',
    steps: [
      'Open Menu Studio or Menu management from the dashboard sidebar.',
      'Select any dish to update its price, description, dietary tags, variants, or add-ons.',
      'Use voice dictation if you prefer speaking updates hands-free.',
      'Click Publish when your draft looks right so guests immediately see the updated menu.',
    ],
    relatedLinks: [
      { label: 'Open Menu Studio', href: '/dashboard/studio' },
      { label: 'View menu revisions', href: '/dashboard/revisions' },
      { label: 'Manage menu items', href: '/dashboard/menu' },
    ],
  },

  // 3. Ask Palate & AI credits
  {
    id: 'how-ask-palate-works',
    categoryId: 'ask-palate-ai-credits',
    title: 'How Ask Palate recommends dishes to guests',
    summary:
      'Guests can ask for dishes in natural language—by spice level, dietary preference, or budget—and Palate answers from your live menu.',
    steps: [
      'Ensure your menu is published with accurate descriptions, prices, and dietary tags.',
      'When a guest scans a table QR code, they can open Ask Palate and type or speak what they are craving.',
      'Ask Palate matches their request against your real menu items and suggests dishes they can add directly to their order.',
      'Review popular guest questions in Analytics under the Ask Palate tab to spot menu gaps.',
    ],
    relatedLinks: [
      { label: 'View Ask Palate analytics', href: '/dashboard/analytics' },
      { label: 'When AI credits reach their limit', articleId: 'ai-credits-limit-reached' },
    ],
  },
  {
    id: 'ai-credits-limit-reached',
    categoryId: 'ask-palate-ai-credits',
    title: 'What happens when AI credits reach their limit',
    summary:
      'Understand how AI credits are metered across AI features, what guests see if a limit is reached, and what you can do next.',
    steps: [
      'AI credits are used for AI-powered features such as Ask Palate guest conversations and AI Menu Studio actions. Exact credit allocations per plan are TBD.',
      'If your restaurant reaches its AI credit limit, guests using Ask Palate see a friendly notice letting them know the AI assistant is temporarily busy or quota-limited, and they can continue browsing and ordering from your menu directly.',
      'Internal billing status and quota details are never shown to guests.',
      'As an owner or manager, open Billing in Palate Manager to check your current plan status, upgrade to a higher paid tier, or wait for your next billing cycle.',
      'If you need immediate assistance with credit capacity, contact Nayak Labs support at nayaklabs.ai@gmail.com.',
    ],
    relatedLinks: [
      { label: 'Open Billing', href: '/dashboard/billing' },
      { label: 'Explore paid subscription plans', articleId: 'paid-plans-and-trials' },
    ],
  },

  // 4. Tables/QR & guest ordering help
  {
    id: 'create-tables-and-qr-codes',
    categoryId: 'tables-qr-guest-ordering',
    title: 'Create tables and print QR codes',
    summary:
      'Set up table numbers or labels and download print-ready QR codes for your dining room.',
    steps: [
      'Go to Tables & QR in Palate Manager.',
      'Add each table with a clear label (for example, Table 1, Patio 2, or Counter).',
      'Open the QR view for a table or batch-export QR codes for printing.',
      'Place the printed QR tent or sticker on the matching table so incoming orders display the right table name.',
    ],
    relatedLinks: [
      { label: 'Manage Tables & QR', href: '/dashboard/tables' },
      { label: 'Download QR codes', href: '/dashboard/qr' },
      { label: 'QR code not scanning', articleId: 'qr-scan-troubleshooting' },
    ],
  },
  {
    id: 'guest-ordering-and-kitchen-flow',
    categoryId: 'tables-qr-guest-ordering',
    title: 'How guest ordering and Kitchen Display work together',
    summary:
      'Follow an order from the guest table scan to Kitchen Display preparation and final billing.',
    steps: [
      'A guest scans the table QR code—no app install or guest sign-in is required.',
      'They browse the menu or use Ask Palate, add items to their order, and submit.',
      'New orders appear in Live orders in Palate Manager and on the Kitchen Display for Kitchen Managers.',
      'Once prepared and closed, bills and guest receipts can be generated from Live orders.',
    ],
    relatedLinks: [
      { label: 'View Live orders', href: '/dashboard/orders' },
      { label: 'Kitchen Manager access', articleId: 'kitchen-manager-login' },
    ],
  },

  // 5. Billing & subscription
  {
    id: 'paid-plans-and-trials',
    categoryId: 'billing-subscription',
    title: 'Subscription plans, trials, and pricing status',
    summary:
      'Learn about Palate’s paid tiers, trial period for new owners, and where to manage your subscription.',
    steps: [
      'Palate offers three paid subscription tiers: Starter, Professional, and Enterprise. There is no free tier.',
      'New restaurant owner accounts start with a time-limited trial so you can set up your menu, tables, and Ask Palate.',
      'Plan pricing and AI credit allocations are currently TBD and will be published in Billing once finalized.',
      'Visit Billing in Palate Manager at any time to review your current subscription state or request a plan change.',
    ],
    relatedLinks: [
      { label: 'Open Billing', href: '/dashboard/billing' },
      { label: 'When AI credits reach their limit', articleId: 'ai-credits-limit-reached' },
    ],
  },
  {
    id: 'manage-invoices-and-upgrades',
    categoryId: 'billing-subscription',
    title: 'Upgrading your plan or requesting support',
    summary:
      'How to move between Starter, Professional, and Enterprise tiers or resolve past-due subscription states.',
    steps: [
      'Open Billing in Palate Manager as the restaurant owner.',
      'Review your active tier, included features, and restaurant quota.',
      'Select an upgrade option or contact nayaklabs.ai@gmail.com for Enterprise quotes and operator-assisted activation.',
      'If your trial has expired or a payment is past due, renew in Billing to restore full dashboard and AI access.',
    ],
    relatedLinks: [
      { label: 'Go to Billing', href: '/dashboard/billing' },
      { label: 'Privacy Policy', href: '/privacy' },
    ],
  },

  // 6. Account & access
  {
    id: 'owner-sign-in-and-recovery',
    categoryId: 'account-access',
    title: 'Owner sign-in, Google login, and password recovery',
    summary:
      'Access your Palate Manager account using email/password or Google sign-in, and recover forgotten passwords.',
    steps: [
      'Go to the Sign in page and choose Email or Continue with Google.',
      'If you forgot your password, switch to the Recover tab and enter your account email.',
      'Open the recovery link sent to your inbox to set a new password on the reset-password page.',
      'Contact nayaklabs.ai@gmail.com if you no longer have access to your registered email.',
    ],
    relatedLinks: [
      { label: 'Sign in', href: '/login' },
      { label: 'Privacy Policy', href: '/privacy' },
    ],
  },
  {
    id: 'kitchen-manager-login',
    categoryId: 'account-access',
    title: 'Kitchen Manager accounts and role permissions',
    summary:
      'Understand how Kitchen Manager logins differ from Owner and Manager accounts.',
    steps: [
      'Owners and Managers can add Kitchen Managers from the Staff page in Palate Manager.',
      'Kitchen Managers sign in through the dedicated Kitchen Manager sign-in page and are routed directly to the Kitchen Display.',
      'For security and focus, Kitchen Manager accounts cannot access Billing, Analytics, or Restaurant Settings.',
      'Review team roles anytime in Staff or Settings.',
    ],
    relatedLinks: [
      { label: 'Manage Staff', href: '/dashboard/staff' },
      { label: 'Kitchen Manager sign in', href: '/chef/login' },
      { label: 'Restaurant settings', href: '/dashboard/settings' },
    ],
  },

  // 7. Troubleshooting
  {
    id: 'fix-menu-import-issues',
    categoryId: 'troubleshooting',
    title: 'Fix missing items or formatting issues after menu import',
    summary:
      'What to do if an uploaded photo, PDF, or spreadsheet misses dishes or misreads prices.',
    steps: [
      'Check that uploaded menu photos are well-lit, uncropped, and free of glare.',
      'For multi-column PDFs or complex layouts, try exporting to CSV or Excel for the cleanest extraction.',
      'Use the Review queue to edit or approve individual items before publishing.',
      'You can always add or adjust items manually in Menu Studio after import.',
    ],
    relatedLinks: [
      { label: 'Open Menu import', href: '/dashboard/import' },
      { label: 'Open Review queue', href: '/dashboard/review' },
      { label: 'Edit in Menu Studio', articleId: 'edit-and-publish-menu' },
    ],
  },
  {
    id: 'qr-scan-troubleshooting',
    categoryId: 'troubleshooting',
    title: 'Guest QR code opens the wrong menu or fails to load',
    summary:
      'Quick checks when a table QR code does not open the expected live menu.',
    steps: [
      'Verify in Menu management that your menu has a published revision (draft-only changes are not visible to guests).',
      'Check in Tables & QR that the printed QR matches the active restaurant and table label.',
      'Test the QR link on mobile data or guest Wi-Fi to rule out local network blocks.',
      'Re-download the QR code from Tables & QR if the print is smudged or low-contrast.',
    ],
    relatedLinks: [
      { label: 'Check Tables & QR', href: '/dashboard/tables' },
      { label: 'Publish menu changes', articleId: 'edit-and-publish-menu' },
    ],
  },
];

export function getCategoryById(id: string | null | undefined): HelpCategory | undefined {
  if (!id) return undefined;
  return HELP_CATEGORIES.find((cat) => cat.id === id);
}

export function getArticleById(id: string | null | undefined): HelpArticle | undefined {
  if (!id) return undefined;
  return HELP_ARTICLES.find((article) => article.id === id);
}

export function filterHelpArticles(
  query: string,
  categoryId: HelpCategoryId | 'all',
): HelpArticle[] {
  const normalized = query.trim().toLowerCase();
  return HELP_ARTICLES.filter((article) => {
    if (categoryId !== 'all' && article.categoryId !== categoryId) {
      return false;
    }
    if (!normalized) return true;
    const categoryTitle = getCategoryById(article.categoryId)?.title.toLowerCase() ?? '';
    return (
      article.title.toLowerCase().includes(normalized) ||
      article.summary.toLowerCase().includes(normalized) ||
      categoryTitle.includes(normalized) ||
      article.steps.some((step) => step.toLowerCase().includes(normalized))
    );
  });
}
