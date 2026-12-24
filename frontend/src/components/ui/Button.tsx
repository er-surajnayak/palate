import Link from "next/link";
import type { ReactNode } from "react";

type Props = {
  href: string;
  children: ReactNode;
  variant?: "primary" | "secondary" | "dark";
  className?: string;
};

const styles = {
  primary:
    "bg-paprika text-white hover:bg-paprika-dark focus-visible:outline-espresso",
  secondary:
    "border border-espresso/30 text-espresso hover:bg-oat focus-visible:outline-espresso",
  dark: "bg-espresso text-porcelain hover:bg-espresso/90 focus-visible:outline-marigold",
};

export function Button({ href, children, variant = "primary", className = "" }: Props) {
  return (
    <Link
      href={href}
      className={`inline-flex min-h-11 items-center justify-center rounded-full px-6 py-3 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 ${styles[variant]} ${className}`}
    >
      {children}
    </Link>
  );
}
