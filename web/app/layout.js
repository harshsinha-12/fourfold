import { IBM_Plex_Mono, Inter, Newsreader } from "next/font/google";
import Header from "../components/Header";
import "./globals.css";

const serif = Newsreader({ subsets: ["latin"], variable: "--font-serif", axes: ["opsz"] });
const mono = IBM_Plex_Mono({ subsets: ["latin"], variable: "--font-mono", weight: ["400", "500"] });
const sans = Inter({ subsets: ["latin"], variable: "--font-sans" });

// Icons and the preview image are the files beside this one; Next adds their tags to every page.
export const metadata = {
  metadataBase: new URL("https://fourfold-web.vercel.app"),
  title: "Fourfold: skill, or luck?",
  description: "Rules, AI, the index and luck trade Indian stocks with paper money. Which one is skill?",
  alternates: { canonical: "./" },
  openGraph: { type: "website", siteName: "Fourfold", url: "./" },
  twitter: { card: "summary_large_image" },
};

export default function Layout({ children }) {
  return (
    <html lang="en" className={`${serif.variable} ${mono.variable} ${sans.variable}`} data-scroll-behavior="smooth">
      <body>
        <Header />
        {children}
        <footer><small>fourfold · paper money · not investment advice</small></footer>
      </body>
    </html>
  );
}
