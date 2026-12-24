import { Suspense } from "react";
import Standings from "../../components/Standings";

export const metadata = { title: "Fourfold: standings", description: "Where each strategy stands, date by date, on paper." };

export default function Page() {
  return (
    <main className="board">
      <Suspense><Standings /></Suspense>
    </main>
  );
}
