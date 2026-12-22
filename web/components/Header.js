"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function Header() {
  const here = usePathname();
  return (
    <header>
      <Link className="brand" href="/">fourfold</Link>
      <nav>
        <Link href="/standings" aria-current={here === "/standings" ? "page" : undefined}>standings</Link>
        <Link href="/portfolios" aria-current={here === "/portfolios" ? "page" : undefined}>portfolios</Link>
        <Link href="/#rules">rules</Link>
        <a href="https://github.com/harshsinha-12/fourfold">github</a>
      </nav>
    </header>
  );
}
