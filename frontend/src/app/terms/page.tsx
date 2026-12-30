import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Terms of Service — Palate by Nayak Labs",
  description: "The terms that apply when you use Palate by Nayak Labs.",
};

const sections: { heading: string; body: string[] }[] = [
  {
    heading: "What Palate is",
    body: [
      "Palate is a conversational QR restaurant menu product by Nayak Labs. Restaurants upload their menu and get a QR code for their tables; guests scan it, browse the menu, talk to Palate in natural language to find dishes, and place orders with the restaurant. These terms apply to restaurant owners, their staff, and guests who use Palate.",
    ],
  },
  {
    heading: "Your account",
    body: [
      "Restaurant owners are responsible for their account, for keeping their sign-in details secure, and for the staff accounts they create, including Kitchen Manager accounts. Tell us promptly if you believe your account has been used without your permission.",
      "You must provide accurate restaurant information and keep it up to date.",
    ],
  },
  {
    heading: "Your menu and content",
    body: [
      "You own your restaurant's menu, photos and other content you upload. You give Nayak Labs permission to store, process and display that content only as needed to operate Palate for you — including reading uploaded menus with AI to build your digital menu and answering guest questions from it.",
      "You are responsible for the accuracy of your menu, including dish names, prices, ingredients, allergen and dietary information. Palate's AI answers are based on the menu you publish; always review extracted menu data before publishing it to guests.",
    ],
  },
  {
    heading: "Orders and payments",
    body: [
      "Orders placed through Palate are between the guest and the restaurant. The restaurant is responsible for preparing orders, for the prices it charges, and for collecting payment. Palate does not process online payments; guests pay the restaurant directly, for example at the table or counter, unless the restaurant tells them otherwise.",
      "Bills, receipts and kitchen order tickets generated in Palate are records to help the restaurant run its service. The restaurant remains responsible for its own taxes, invoicing and legal compliance.",
    ],
  },
  {
    heading: "Subscriptions",
    body: [
      "Palate is offered on subscription plans for restaurants. Plan features, limits and pricing are shown in the product or agreed with Nayak Labs directly; where a free trial is offered, its length and level are shown when you start it.",
      "If a trial or subscription ends, Palate may limit your account to viewing and exporting your data until the subscription is renewed. We will not delete your restaurant data merely because a trial or subscription has ended.",
    ],
  },
  {
    heading: "Acceptable use",
    body: [
      "Do not misuse Palate: no attempting to access another restaurant's data, no disrupting the service, no uploading unlawful content, and no using Palate's AI to generate misleading menu, price or allergen information. We may suspend accounts that put other restaurants, guests or the service at risk.",
    ],
  },
  {
    heading: "AI features",
    body: [
      "Ask Palate and other AI features can make mistakes. Recommendations are suggestions based on the published menu, not medical, dietary or allergen advice. Guests with allergies or dietary requirements should confirm with restaurant staff before ordering.",
    ],
  },
  {
    heading: "Availability",
    body: [
      "We work to keep Palate available and reliable, but the service is provided as available and may occasionally be interrupted for maintenance or by issues with our service providers. Restaurants should keep a fallback way to serve guests if Palate is unavailable.",
    ],
  },
  {
    heading: "Liability",
    body: [
      "To the extent permitted by law, Nayak Labs is not liable for losses arising from inaccurate menu information published by a restaurant, orders or payments between guests and restaurants, or interruptions to the service. Nothing in these terms limits liability that cannot be limited by law.",
    ],
  },
  {
    heading: "Changes to these terms",
    body: [
      "If we change these terms, we will update this page and revise the effective date below. Material changes will be communicated to account holders where practical. Continuing to use Palate after a change means you accept the updated terms.",
    ],
  },
  {
    heading: "Contact us",
    body: [
      "Questions about these terms? Email Nayak Labs at nayaklabs.ai@gmail.com.",
    ],
  },
];

export default function TermsPage() {
  return (
    <main className="min-h-screen bg-porcelain font-sans text-espresso">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-5 py-5 sm:px-8">
        <Link href="/" className="leading-none">
          <span className="font-display text-3xl font-semibold">palate.</span>
          <span className="mt-1 block text-[10px] font-bold tracking-[0.22em] text-text-muted">
            A NAYAKLABS PRODUCT
          </span>
        </Link>
        <Link
          href="/login"
          className="text-sm font-semibold text-paprika hover:text-paprika-dark"
        >
          Sign in
        </Link>
      </header>

      <article className="mx-auto max-w-3xl px-5 pb-20 pt-8 sm:px-8 sm:pt-12">
        <p className="text-xs font-bold uppercase tracking-[0.22em] text-paprika">
          Terms of Service
        </p>
        <h1 className="mt-4 font-display text-4xl font-semibold leading-[1.05] sm:text-5xl">
          Clear terms, no surprises.
        </h1>
        <p className="mt-4 text-sm font-medium text-text-muted">
          Effective 29 December 2026 · Palate by Nayak Labs
        </p>

        <div className="mt-12 space-y-10">
          {sections.map((section) => (
            <section key={section.heading}>
              <h2 className="font-display text-2xl font-semibold">
                {section.heading}
              </h2>
              {section.body.map((paragraph) => (
                <p
                  key={paragraph.slice(0, 48)}
                  className="mt-3 leading-8 text-text-muted"
                >
                  {paragraph}
                </p>
              ))}
            </section>
          ))}
        </div>
      </article>

      <footer className="border-t border-border py-8">
        <div className="mx-auto flex max-w-3xl flex-wrap items-center justify-between gap-4 px-5 text-sm text-text-muted sm:px-8">
          <p>
            <span className="font-display text-xl font-semibold text-espresso">
              palate.
            </span>{" "}
            A NayakLabs product
          </p>
          <p>@nayaklabs.si</p>
        </div>
      </footer>
    </main>
  );
}
