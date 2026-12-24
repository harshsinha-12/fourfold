import { Suspense } from "react";
import Portfolios from "../../components/Portfolios";

export const metadata = { title: "Fourfold: portfolios", description: "What each strategy owns, side by side." };

export default function Page() {
  return (
    <main className="board">
      <Suspense><Portfolios /></Suspense>
    </main>
  );
}
