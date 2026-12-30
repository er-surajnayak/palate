import Image from "next/image";
import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { AddRestaurantButton, HeaderAuthActions } from "@/components/HomeAuthCtas";

const steps = [
  {
    title: "Upload your menu",
    body: "Photo, PDF, CSV or Excel — Palate reads it and builds your digital menu.",
  },
  {
    title: "Get your QR",
    body: "Print table QR tents and place them where your guests sit.",
  },
  {
    title: "Guests just talk",
    body: "They say what they want in natural language, and Palate takes the order.",
  },
];

const interfaces = [
  {
    name: "Palate Dining",
    who: "For guests",
    body: "Scan, browse, ask and order from the phone — no app install, no sign-in.",
    image: "/images/biryani.jpg",
    alt: "Biryani served in a bowl",
  },
  {
    name: "Palate Manager",
    who: "For owners",
    body: "Menus, tables, QR codes and your restaurant workspace in one calm dashboard.",
    image: "/images/interior1.jpg",
    alt: "Warm restaurant interior",
  },
  {
    name: "Palate Kitchen",
    who: "For chefs",
    body: "Orders reach the kitchen clearly, so the team can focus on the food.",
    image: "/images/chef1.jpg",
    alt: "Chef preparing food in a kitchen",
  },
];

export default function HomePage() {
  return (
    <main className="bg-porcelain font-sans text-espresso">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
        <Link href="/" className="leading-none">
          <span className="font-display text-3xl font-semibold">palate.</span>
          <span className="mt-1 block text-[10px] font-bold tracking-[0.22em] text-text-muted">
            A NAYAKLABS PRODUCT
          </span>
        </Link>
        <nav className="hidden items-center gap-8 text-sm font-medium md:flex" aria-label="Primary">
          <a href="#how" className="hover:text-paprika">How it works</a>
          <a href="#interfaces" className="hover:text-paprika">Interfaces</a>
          <a href="#about" className="hover:text-paprika">About Nayak Labs</a>
        </nav>
        <div className="flex items-center gap-3">
          <HeaderAuthActions />
        </div>
      </header>

      <section className="mx-auto grid max-w-6xl items-center gap-10 px-5 pb-16 pt-8 sm:px-8 lg:grid-cols-2 lg:pb-24 lg:pt-14">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.22em] text-paprika">
            Conversational QR ordering
          </p>
          <h1 className="mt-4 font-display text-5xl font-semibold leading-[1.02] sm:text-6xl lg:text-7xl">
            Your guests just talk. Palate takes the order.
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-8 text-text-muted">
            Guests scan the table QR and say what they want, the way they talk to
            an LLM. Palate understands, recommends from your real menu and
            places the order.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <AddRestaurantButton />
            <Button href="#how" variant="secondary">See how it works</Button>
          </div>
        </div>

        <div className="relative">
          <div className="overflow-hidden rounded-[2rem] border border-border shadow-xl">
            <Image
              src="/images/paneer.jpg"
              alt="Paneer dish served at a restaurant table"
              width={1200}
              height={900}
              priority
              className="aspect-[4/3] w-full object-cover"
            />
          </div>
          <div className="absolute -bottom-6 left-4 right-4 rounded-3xl border border-border bg-surface p-5 shadow-lg sm:left-8 sm:right-auto sm:w-96">
            <p className="text-xs font-bold uppercase tracking-[0.18em] text-text-muted">
              Ask Palate
            </p>
            <p className="mt-2 font-medium">“Something spicy and veg, under ₹300.”</p>
            <p className="mt-3 inline-flex rounded-full bg-marigold px-3 py-1 text-xs font-bold text-espresso">
              Paneer tikka · ₹280 · Add to order
            </p>
          </div>
        </div>
      </section>

      <section id="how" className="bg-surface py-16 lg:py-24">
        <div className="mx-auto max-w-6xl px-5 sm:px-8">
          <h2 className="font-display text-4xl font-semibold sm:text-5xl">How it works</h2>
          <div className="mt-10 grid gap-5 md:grid-cols-3">
            {steps.map((step, index) => (
              <article key={step.title} className="rounded-card border border-border bg-porcelain p-6">
                <p className="font-display text-4xl text-paprika">{index + 1}</p>
                <h3 className="mt-4 text-xl font-bold">{step.title}</h3>
                <p className="mt-2 leading-7 text-text-muted">{step.body}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section id="interfaces" className="mx-auto max-w-6xl px-5 py-16 sm:px-8 lg:py-24">
        <h2 className="font-display text-4xl font-semibold sm:text-5xl">
          One product, three interfaces
        </h2>
        <div className="mt-10 grid gap-5 md:grid-cols-3">
          {interfaces.map((item) => (
            <article key={item.name} className="overflow-hidden rounded-card border border-border bg-surface">
              <Image src={item.image} alt={item.alt} width={800} height={560} loading="eager" className="aspect-[10/7] w-full object-cover" />
              <div className="p-6">
                <p className="text-xs font-bold uppercase tracking-[0.18em] text-paprika">{item.who}</p>
                <h3 className="mt-2 font-display text-2xl font-semibold">{item.name}</h3>
                <p className="mt-2 leading-7 text-text-muted">{item.body}</p>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section id="about" className="bg-espresso py-16 text-porcelain lg:py-24">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-5 sm:px-8 lg:grid-cols-2">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.22em] text-marigold">
              About Nayak Labs
            </p>
            <h2 className="mt-4 font-display text-4xl font-semibold sm:text-5xl">
              We build software people actually use.
            </h2>
            <p className="mt-5 max-w-xl leading-8 text-porcelain/75">
              Palate is a product by Nayak Labs, a Bengaluru software studio
              building AI-powered products for real businesses.
            </p>
            <p className="mt-4 text-sm font-semibold">@nayaklabs.si</p>
          </div>
          <Image
            src="/images/thali.jpg"
            alt="Indian thali with assorted dishes"
            width={1000}
            height={760}
            loading="eager" className="aspect-[4/3] w-full rounded-[2rem] object-cover"
          />
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 py-16 text-center sm:px-8 lg:py-24">
        <h2 className="mx-auto max-w-2xl font-display text-4xl font-semibold sm:text-5xl">
          Good food starts with a conversation.
        </h2>
        <div className="mt-8">
          <AddRestaurantButton />
        </div>
      </section>

      <footer className="border-t border-border py-8">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 text-sm text-text-muted sm:px-8">
          <p><span className="font-display text-xl font-semibold text-espresso">palate.</span> A NayakLabs product</p>
          <div className="flex items-center gap-6">
            <Link href="/help" className="font-medium hover:text-paprika">Help</Link>
            <Link href="/privacy" className="font-medium hover:text-paprika">Privacy</Link>
            <p>@nayaklabs.si</p>
          </div>
        </div>
      </footer>
    </main>
  );
}
