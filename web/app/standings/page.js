import { Suspense } from "react";
import Standings from "../../components/Standings";

export const metadata = { title: "Fourfold: standings" };

export default function Page() {
  return (
    <main>
      <Suspense><Standings /></Suspense>
    </main>
  );
}
