import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "Privacy Policy — Palate by Nayak Labs",
  description:
    "How Palate by Nayak Labs collects, uses and protects your information.",
};

const sections: { heading: string; body: string[] }[] = [
  {
    heading: "What Palate is",
    body: [
      "Palate is a conversational QR restaurant menu product by Nayak Labs. Restaurants upload their menu and get a QR code for their tables; guests scan it, browse the menu, and talk to Palate in natural language to find dishes they will enjoy. This policy explains, in plain language, what information we collect, why, and the choices you have.",
    ],
  },
  {
    heading: "Information we collect",
    body: [
      "Account information. When a restaurant owner creates an account, we collect their name and email address. If they sign in with Google, we receive the basic profile information Google shares with us — name, email address and profile picture — and nothing more. We never receive or store your Google password.",
      "Restaurant and menu data. Owners upload restaurant details and menus as photos, PDFs, CSV or Excel files. We store these files and the menu data extracted from them so the restaurant's QR menu can be served to guests.",
      "Guest activity. When a guest scans a QR code and browses a menu, we process the pages they view and the messages they send to Ask Palate, our conversational assistant, so it can recommend dishes. If a guest uses voice input, the audio is transcribed to text to answer their request. Guests do not need an account to browse a menu or talk to Palate.",
      "Basic analytics. We collect privacy-conscious usage counts, such as QR scans and menu views, so restaurants can understand how their menu is being used and we can keep the service running well.",
    ],
  },
  {
    heading: "How we use information",
    body: [
      "We use this information only to operate Palate: creating and securing owner accounts, reading uploaded menus with AI so they become structured digital menus, answering guest questions and recommending dishes from the restaurant's real menu, and showing owners basic analytics about their menu.",
      "We do not sell personal data. We do not use your information for advertising, and we do not share it with anyone except the service providers listed below, who process it only to run Palate.",
    ],
  },
  {
    heading: "Service providers we use",
    body: [
      "Supabase — account authentication, database and file storage (hosted in Mumbai, India).",
      "Render — hosting for Palate's backend service.",
      "Cloudflare — hosting and delivery of the Palate website and guest menu pages.",
      "Google Gemini — AI models that read uploaded menus, power Ask Palate conversations, and create menu embeddings for recommendations.",
      "Groq — AI models used as a fallback for Ask Palate conversations and to transcribe voice input to text.",
      "Each provider processes data under its own privacy terms and only on our instructions to provide these services.",
    ],
  },
  {
    heading: "Cookies and local storage",
    body: [
      "Palate uses cookies and browser local storage only for essentials: keeping owners signed in, remembering preferences such as the selected restaurant, and keeping a guest's menu session working. We do not use advertising or cross-site tracking cookies.",
    ],
  },
  {
    heading: "How long we keep information",
    body: [
      "Account, restaurant and menu data is kept while the owner's account is active, so their QR menu keeps working. Guest conversation messages are kept only as long as needed to run and improve the service. If you ask us to delete your data, we will delete it, except where we must keep a limited record to comply with law.",
    ],
  },
  {
    heading: "Your choices and rights",
    body: [
      "You can ask us at any time to access the personal information we hold about you, correct it, or delete it. Restaurant owners can also update or remove their restaurant and menu data from their account. To make a request, email us at nayaklabs.ai@gmail.com and we will respond within a reasonable time.",
    ],
  },
  {
    heading: "Children",
    body: [
      "Palate is a tool for restaurants and their guests and is not directed at children. We do not knowingly collect personal information from children.",
    ],
  },
  {
    heading: "Changes to this policy",
    body: [
      "If we change how Palate handles information, we will update this page and revise the effective date below. Material changes will be communicated to account holders where practical.",
    ],
  },
  {
    heading: "Contact us",
    body: [
      "Questions about this policy or your information? Email Nayak Labs at nayaklabs.ai@gmail.com.",
    ],
  },
];

export default function PrivacyPage() {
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
          Privacy Policy
        </p>
        <h1 className="mt-4 font-display text-4xl font-semibold leading-[1.05] sm:text-5xl">
          Your information, handled with care.
        </h1>
        <p className="mt-4 text-sm font-medium text-text-muted">
          Effective 25 December 2026 · Palate by Nayak Labs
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
          <div className="flex items-center gap-6">
            <Link href="/help" className="font-medium hover:text-paprika">
              Help
            </Link>
            <p>@nayaklabs.si</p>
          </div>
        </div>
      </footer>
    </main>
  );
}
